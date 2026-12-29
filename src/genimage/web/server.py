"""Local browser editor for scene files.

Starts an HTTP server on ``127.0.0.1`` and opens the interface in the
default browser. Loading, saving and CLI calls use the same logic as the
desktop editor; file dialogs are native Tkinter dialogs.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import queue
import re
import secrets
import subprocess
import threading
import webbrowser
from concurrent.futures import Future
from email.utils import formatdate, parsedate_to_datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import parse_qs, urlparse

from ..editing import FIELDS, cli_command, save_document
from ..errors import KieError
from ..scene.editor import SETTING_KEYS, EditablePrompt, EditableReference, SceneDocument
from ..scene.planner import ALLOWED_REFERENCE_SUFFIXES

STATIC = Path(__file__).with_name("static")
STATIC_FILES = {"app.js": "text/javascript", "app.css": "text/css"}
MAX_JSON = 5 * 1024 * 1024
MAX_UPLOAD = 50 * 1024 * 1024
REFERENCE_FOLDER = "references"
RUN_TITLES = {"check": "Check", "prices": "Price comparison", "generate": "Generate", "txt": "Export TXT"}


class ApiError(Exception):
    def __init__(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(message)
        self.status = status


class Dialogs(Protocol):
    def open_scene(self, initialdir: Path | None) -> str | None: ...
    def save_scene(self, initialdir: Path | None, initialfile: str) -> str | None: ...
    def open_image(self, initialdir: Path | None) -> str | None: ...


class TkDialogs:
    """Runs native file dialogs on the main thread (Tk is not thread-safe)."""

    def __init__(self) -> None:
        self.requests: queue.Queue[tuple[Callable[[], Any], Future]] = queue.Queue()

    def serve_forever(self) -> None:
        while True:
            try:
                function, future = self.requests.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                future.set_result(function())
            except Exception as error:  # hand over to the HTTP thread
                future.set_exception(error)

    def _call(self, show: Callable[[Any, Any], str]) -> str | None:
        def run() -> str | None:
            try:
                import tkinter as tk
                from tkinter import filedialog

                root = tk.Tk()
            except Exception as error:
                raise ApiError(f"File dialog not available ({error}). Please enter the path.") from error
            try:
                root.withdraw()
                root.attributes("-topmost", True)
                root.update()
                return show(filedialog, root) or None
            finally:
                root.destroy()

        future: Future = Future()
        self.requests.put((run, future))
        return future.result()

    def open_scene(self, initialdir: Path | None) -> str | None:
        return self._call(lambda dialog, root: dialog.askopenfilename(
            parent=root, title="Open scene", initialdir=initialdir,
            filetypes=(("Markdown", "*.md"), ("All files", "*.*")),
        ))

    def save_scene(self, initialdir: Path | None, initialfile: str) -> str | None:
        return self._call(lambda dialog, root: dialog.asksaveasfilename(
            parent=root, title="Save scene as", initialdir=initialdir, initialfile=initialfile,
            defaultextension=".md", filetypes=(("Markdown", "*.md"), ("All files", "*.*")),
        ))

    def open_image(self, initialdir: Path | None) -> str | None:
        return self._call(lambda dialog, root: dialog.askopenfilename(
            parent=root, title="Select reference image", initialdir=initialdir,
            filetypes=(("Images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*.*")),
        ))


def _text(item: dict, key: str, default: str = "") -> str:
    value = item.get(key, default)
    if not isinstance(value, str):
        raise ApiError(f"Field '{key}' must be text")
    return value


def _removed(items: list, count: int, kind: str) -> frozenset[int]:
    """Validates the mapping to the original entries and returns the removed indices."""
    originals = [item.get("original") for item in items]
    kept = [o for o in originals if o is not None]
    if any(not isinstance(o, int) or isinstance(o, bool) or not 0 <= o < count for o in kept):
        raise ApiError(f"Invalid mapping for {kind}")
    if kept != sorted(set(kept)):
        raise ApiError(f"Existing {kind} must not be reordered")
    first_new = next((i for i, o in enumerate(originals) if o is None), len(originals))
    if any(o is not None for o in originals[first_new:]):
        raise ApiError(f"New {kind} must be at the end")
    return frozenset(range(count)) - set(kept)


class WebApp:
    """Editor state; independent of HTTP so it can be tested."""

    def __init__(self, dialogs: Dialogs) -> None:
        self.dialogs = dialogs
        self.lock = threading.RLock()
        self.document: SceneDocument | None = None
        self.path: Path | None = None
        self.output: list[str] = []
        self.running = False
        self.exit_code: int | None = None
        self.run_title = ""

    # --- Document ---------------------------------------------------------

    def serialize(self) -> dict | None:
        if self.document is None or self.path is None:
            return None
        document = self.document
        return {
            "path": str(self.path),
            "name": document.name,
            "style": document.style,
            "settings": {key: document.settings.get(key, "") for key in SETTING_KEYS},
            "references": [
                {"tag": r.tag, "path": r.path, "description": r.description, "original": i}
                for i, r in enumerate(document.references)
            ],
            "prompts": [
                {"title": p.title, "text": p.text, "active": p.active, "original": i}
                for i, p in enumerate(document.prompts)
            ],
        }

    def state(self) -> dict:
        return {
            "document": self.serialize(),
            "fields": [{"key": k, "label": label, "values": list(v)} for k, label, v in FIELDS],
            "api_key": bool(os.environ.get("KIE_API_KEY")),
            "run": self.run_status(0),
        }

    def load(self, path: Path) -> dict:
        path = path.expanduser()
        try:
            document = SceneDocument(path.read_text(encoding="utf-8"), path)
        except (OSError, UnicodeError, KieError, ValueError) as error:
            raise ApiError(str(error)) from error
        with self.lock:
            self.document, self.path = document, path.resolve()
        return {"document": self.serialize()}

    def open(self, path: str | None) -> dict:
        if not path:
            path = self.dialogs.open_scene(self.path.parent if self.path else None)
            if not path:
                return {"cancelled": True}
        return self.load(Path(path))

    def reload(self) -> dict:
        if self.path is None:
            raise ApiError("Please open a scene first.")
        if self.running:
            raise ApiError("Please wait until the running command has finished.", HTTPStatus.CONFLICT)
        return self.load(self.path)

    def save(self, payload: dict, save_as: bool = False) -> dict:
        document, path = self.document, self.path
        if document is None or path is None:
            raise ApiError("Please open a scene first.")
        prompts_data = payload.get("prompts")
        references_data = payload.get("references")
        settings_data = payload.get("settings", {})
        if not isinstance(prompts_data, list) or not isinstance(references_data, list) \
                or not isinstance(settings_data, dict) \
                or not all(isinstance(i, dict) for i in prompts_data + references_data):
            raise ApiError("Invalid data")
        removed_prompts = _removed(prompts_data, len(document.prompts), "prompts")
        removed_references = _removed(references_data, len(document.references), "references")
        prompts = [
            EditablePrompt(_text(p, "title"), _text(p, "text"), bool(p.get("active", True)))
            for p in prompts_data
        ]
        references = [
            EditableReference(_text(r, "tag"), _text(r, "path"), _text(r, "description"))
            for r in references_data
        ]
        settings = {**document.settings, **{
            key: _text(settings_data, key) for key in SETTING_KEYS if key in settings_data
        }}
        name, style = _text(payload, "name"), _text(payload, "style")
        destination = path
        if save_as:
            selected = self.dialogs.save_scene(path.parent, path.name)
            if not selected:
                return {"cancelled": True}
            destination = Path(selected).resolve()
        try:
            content = document.render(
                name, style, settings, prompts, destination, removed_prompts,
                references=references, removed_reference_indices=removed_references,
            )
            new_document = SceneDocument(content, destination)
            save_document(destination, content)
        except (OSError, UnicodeError, KieError, ValueError) as error:
            raise ApiError(f"Save failed: {error}") from error
        with self.lock:
            self.document, self.path = new_document, destination
        return {"document": self.serialize()}

    # --- Reference images -----------------------------------------------

    def browse_image(self) -> dict:
        selected = self.dialogs.open_image(self.path.parent if self.path else None)
        if not selected:
            return {"cancelled": True}
        path = Path(selected).resolve()
        if path.suffix.lower() not in ALLOWED_REFERENCE_SUFFIXES:
            raise ApiError("Please select a PNG, JPG, JPEG or WebP file.")
        return {"path": str(path)}

    def upload(self, name: str, data: bytes) -> dict:
        """Stores an image dropped in the browser in ``references`` next to the scene."""
        if self.path is None:
            raise ApiError("Please open a scene first.")
        original = Path(name.replace("\\", "/")).name
        suffix = Path(original).suffix.lower()
        if suffix not in ALLOWED_REFERENCE_SUFFIXES:
            raise ApiError("Please drop a PNG, JPG, JPEG or WebP file.")
        if not data:
            raise ApiError("The file is empty.")
        stem = re.sub(r"[^\w.-]+", "_", Path(original).stem).strip("._") or "image"
        folder = self.path.parent / REFERENCE_FOLDER
        try:
            folder.mkdir(exist_ok=True)
            for number in range(1, 1000):
                filename = f"{stem}{suffix}" if number == 1 else f"{stem}-{number}{suffix}"
                target = folder / filename
                if target.exists():
                    if target.read_bytes() == data:
                        break
                    continue
                with open(target, "xb") as file:
                    file.write(data)
                break
            else:
                raise ApiError("No free file name found")
        except OSError as error:
            raise ApiError(f"Could not save image: {error}") from error
        return {"path": str(Path(REFERENCE_FOLDER) / filename)}

    def image_path(self, raw: str) -> Path:
        path = Path(raw.strip())
        if not path.is_absolute():
            path = (self.path.parent if self.path else Path.cwd()) / path
        path = path.resolve()
        if path.suffix.lower() not in ALLOWED_REFERENCE_SUFFIXES or not path.is_file():
            raise ApiError("Image not found", HTTPStatus.NOT_FOUND)
        return path

    # --- CLI runs -----------------------------------------------------------

    def run(self, mode: str, overwrite: bool = False) -> dict:
        if mode not in RUN_TITLES:
            raise ApiError("Unknown command")
        with self.lock:
            if self.running:
                raise ApiError("Please wait until the running command has finished.", HTTPStatus.CONFLICT)
            if self.path is None:
                raise ApiError("Please open a scene first.")
            path = self.path
            if mode == "txt":
                destination = path.with_suffix(".txt")
                if destination.resolve() == path.resolve():
                    raise ApiError("The TXT file must not be the open scene.")
                if destination.exists() and not overwrite:
                    return {"confirm": f"The file already exists:\n{destination}\n\nOverwrite?"}
                command = cli_command(path, True, txt=True)
                target: Callable[[], int] = lambda: self._export(command, destination)
            else:
                command = cli_command(path, mode != "generate", compare_prices=mode == "prices")
                target = lambda: self._stream(command)
            self.running, self.exit_code, self.run_title = True, None, RUN_TITLES[mode]
            self.output.append(f"\n--- {self.run_title} ---\n")
        threading.Thread(target=self._finish, args=(target,), daemon=True).start()
        return {"started": True}

    def run_status(self, since: int) -> dict:
        with self.lock:
            since = max(0, min(since, len(self.output)))
            return {
                "running": self.running, "exit_code": self.exit_code, "title": self.run_title,
                "lines": self.output[since:], "next": len(self.output),
            }

    def _finish(self, target: Callable[[], int]) -> None:
        try:
            code = target()
        except Exception as error:  # a run must not block the server
            self.output.append(f"Error: {error}\n")
            code = 1
        with self.lock:
            self.output.append(f"\nFinished with exit code {code}.\n")
            self.running, self.exit_code = False, code

    @staticmethod
    def _env() -> dict[str, str]:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        return env

    def _stream(self, command: list[str]) -> int:
        try:
            with subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=self._env(),
            ) as process:
                assert process.stdout is not None
                for line in process.stdout:
                    self.output.append(line)
                return process.wait()
        except OSError as error:
            self.output.append(f"Could not start CLI: {error}\n")
            return 1

    def _export(self, command: list[str], destination: Path) -> int:
        try:
            result = subprocess.run(
                command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", env=self._env(),
            )
            if result.stderr:
                self.output.append(result.stderr)
            if result.returncode:
                self.output.append("Export failed; the TXT file was not changed.\n")
                return result.returncode
            save_document(destination, result.stdout)
            self.output.append(f"Export saved: {destination}\n")
            return 0
        except OSError as error:
            self.output.append(f"Export failed: {error}\n")
            return 1


def make_handler(app: WebApp, token: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "GenImage"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _send(self, status: int, body: bytes, content_type: str, headers: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send(status, body, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

        def _allowed(self) -> bool:
            # DNS rebinding protection: only direct requests via the local address.
            port = self.server.server_address[1]
            return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _authorized(self, query: dict) -> bool:
            supplied = self.headers.get("X-GenImage-Token") or query.get("token", [""])[0]
            return secrets.compare_digest(supplied.encode(), token.encode())

        def _body(self, limit: int) -> bytes:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise ApiError("Invalid length") from None
            if length < 0 or length > limit:
                raise ApiError("Request too large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return self.rfile.read(length)

        def do_GET(self) -> None:
            self._dispatch(post=False)

        def do_POST(self) -> None:
            self._dispatch(post=True)

        def _dispatch(self, post: bool) -> None:
            url = urlparse(self.path)
            query = parse_qs(url.query)
            try:
                if not self._allowed():
                    raise ApiError("Unknown host", HTTPStatus.FORBIDDEN)
                if not url.path.startswith("/api/"):
                    if post:
                        raise ApiError("Not found", HTTPStatus.NOT_FOUND)
                    self._static(url.path)
                elif not self._authorized(query):
                    raise ApiError("Not authorized", HTTPStatus.FORBIDDEN)
                elif post:
                    self._post(url.path, query)
                else:
                    self._get(url.path, query)
            except ApiError as error:
                self._json({"error": str(error)}, error.status)
            except Exception as error:  # make unexpected errors visible
                self._json({"error": f"Internal error: {error}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def _static(self, path: str) -> None:
            if path in ("/", "/index.html"):
                html = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{TOKEN}}", token)
                self._send(HTTPStatus.OK, html.encode("utf-8"), "text/html; charset=utf-8",
                           {"Cache-Control": "no-store"})
                return
            name = path.removeprefix("/static/")
            if path.startswith("/static/") and name in STATIC_FILES:
                self._send(HTTPStatus.OK, (STATIC / name).read_bytes(), f"{STATIC_FILES[name]}; charset=utf-8",
                           {"Cache-Control": "no-cache"})
                return
            raise ApiError("Not found", HTTPStatus.NOT_FOUND)

        def _get(self, path: str, query: dict) -> None:
            if path == "/api/state":
                self._json(app.state())
            elif path == "/api/output":
                try:
                    since = int(query.get("since", ["0"])[0])
                except ValueError:
                    since = 0
                self._json(app.run_status(since))
            elif path == "/api/image":
                self._image(query.get("path", [""])[0])
            else:
                raise ApiError("Not found", HTTPStatus.NOT_FOUND)

        def _image(self, raw: str) -> None:
            image = app.image_path(raw)
            modified = int(image.stat().st_mtime)
            since = self.headers.get("If-Modified-Since")
            if since:
                try:
                    if int(parsedate_to_datetime(since).timestamp()) >= modified:
                        self.send_response(HTTPStatus.NOT_MODIFIED)
                        self.end_headers()
                        return
                except (TypeError, ValueError):
                    pass
            content_type = mimetypes.guess_type(image.name)[0] or "application/octet-stream"
            self._send(HTTPStatus.OK, image.read_bytes(), content_type, {
                "Last-Modified": formatdate(modified, usegmt=True), "Cache-Control": "no-cache",
            })

        def _post(self, path: str, query: dict) -> None:
            if path == "/api/upload":
                self._json(app.upload(query.get("name", [""])[0], self._body(MAX_UPLOAD)))
                return
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                raise ApiError("JSON expected", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            try:
                data = json.loads(self._body(MAX_JSON) or b"{}")
            except (ValueError, UnicodeError):
                raise ApiError("Invalid JSON") from None
            if not isinstance(data, dict):
                raise ApiError("Invalid JSON")
            if path == "/api/open":
                path_value = data.get("path")
                self._json(app.open(path_value if isinstance(path_value, str) else None))
            elif path == "/api/reload":
                self._json(app.reload())
            elif path == "/api/save":
                self._json(app.save(data, save_as=bool(data.get("save_as"))))
            elif path == "/api/browse-image":
                self._json(app.browse_image())
            elif path == "/api/run":
                self._json(app.run(str(data.get("mode", "")), bool(data.get("overwrite"))))
            else:
                raise ApiError("Not found", HTTPStatus.NOT_FOUND)

    return Handler


class LocalServer(ThreadingHTTPServer):
    # On Windows, SO_REUSEADDR allows multiple servers on the same port.
    allow_reuse_address = False
    daemon_threads = True


def create_server(app: WebApp, token: str, port: int) -> LocalServer:
    handler = make_handler(app, token)
    try:
        return LocalServer(("127.0.0.1", port), handler)
    except OSError:
        return LocalServer(("127.0.0.1", 0), handler)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="genimage-web", description="Scene editor in the browser")
    parser.add_argument("scene", nargs="?", type=Path, help="optional: scene file to open directly")
    parser.add_argument("--port", type=int, default=8765, help="preferred port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    args = parser.parse_args(argv)
    dialogs = TkDialogs()
    app = WebApp(dialogs)
    if args.scene:
        try:
            app.load(args.scene)
        except ApiError as error:
            print(f"Could not open scene: {error}")
    server = create_server(app, secrets.token_urlsafe(24), args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"GenImage is running at {url}\nKeep this window open; press Ctrl+C to quit.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        dialogs.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
