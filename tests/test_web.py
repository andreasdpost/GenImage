import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from genimage.web.server import ApiError, WebApp, create_server

EXAMPLE = """# Scene: Example

## Style
Cinematic.

## Settings
- media_type: image
<!-- keep settings comment -->

## References
- #hero: hero.png | the hero

# Prompt: First
variants: 2
#hero walks.

# Prompt: Second
<!-- genimage:disabled -->
#hero runs.
"""


class FakeDialogs:
    def __init__(self, path=None):
        self.path = path

    def open_scene(self, initialdir):
        return self.path

    def save_scene(self, initialdir, initialfile):
        return self.path

    def open_image(self, initialdir):
        return self.path


class WebAppTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.scene = self.folder / "scene.md"
        self.scene.write_text(EXAMPLE, encoding="utf-8", newline="")
        (self.folder / "hero.png").write_bytes(b"png")
        self.app = WebApp(FakeDialogs())
        self.doc = self.app.load(self.scene)["document"]

    def payload(self, **changes):
        data = {key: self.doc[key] for key in ("name", "style", "settings", "references", "prompts")}
        data.update(changes)
        return data

    def test_load_serializes_document(self):
        self.assertEqual(self.doc["name"], "Example")
        self.assertEqual(self.doc["settings"]["media_type"], "image")
        self.assertEqual(self.doc["references"][0], {"tag": "hero", "path": "hero.png", "description": "the hero", "original": 0})
        self.assertEqual([p["active"] for p in self.doc["prompts"]], [True, False])
        self.assertEqual(self.doc["prompts"][0]["text"], "variants: 2\n#hero walks.")

    def test_unchanged_save_keeps_file(self):
        self.app.save(self.payload())
        self.assertEqual(self.scene.read_text(encoding="utf-8"), EXAMPLE)

    def test_save_edits_adds_and_removes(self):
        prompts = [dict(self.doc["prompts"][1], active=True, text="#hero sleeps.")]
        prompts.append({"title": "Third", "text": "#villain laughs.", "active": True, "original": None})
        references = self.doc["references"] + [
            {"tag": "villain", "path": "hero.png", "description": "the villain", "original": None}
        ]
        result = self.app.save(self.payload(prompts=prompts, references=references))
        text = self.scene.read_text(encoding="utf-8")
        self.assertNotIn("# Prompt: First", text)
        self.assertNotIn("genimage:disabled", text)
        self.assertIn("#hero sleeps.", text)
        self.assertIn("# Prompt: Third", text)
        self.assertIn("- #villain: hero.png | the villain", text)
        self.assertIn("<!-- keep settings comment -->", text)
        self.assertEqual([p["original"] for p in result["document"]["prompts"]], [0, 1])

    def test_save_rejects_reordered_or_interleaved_items(self):
        reordered = list(reversed(self.doc["prompts"]))
        with self.assertRaisesRegex(ApiError, "reordered"):
            self.app.save(self.payload(prompts=reordered))
        interleaved = [{"title": "New", "text": "x", "active": True, "original": None}, *self.doc["prompts"]]
        with self.assertRaisesRegex(ApiError, "at the end"):
            self.app.save(self.payload(prompts=interleaved))
        self.assertEqual(self.scene.read_text(encoding="utf-8"), EXAMPLE)

    def test_save_reports_invalid_content(self):
        prompts = [dict(self.doc["prompts"][0], title=""), self.doc["prompts"][1]]
        with self.assertRaisesRegex(ApiError, "Save failed"):
            self.app.save(self.payload(prompts=prompts))
        self.assertEqual(self.scene.read_text(encoding="utf-8"), EXAMPLE)

    def test_save_as_uses_dialog_and_rewrites_relative_paths(self):
        target_dir = self.folder / "sub"
        target_dir.mkdir()
        self.app.dialogs = FakeDialogs(str(target_dir / "copy.md"))
        result = self.app.save(self.payload(), save_as=True)
        self.assertEqual(Path(result["document"]["path"]), (target_dir / "copy.md").resolve())
        self.assertIn(f"- #hero: {Path('..') / 'hero.png'} | the hero", (target_dir / "copy.md").read_text(encoding="utf-8"))
        self.app.dialogs = FakeDialogs(None)
        self.assertEqual(self.app.save(self.payload(), save_as=True), {"cancelled": True})

    def test_upload_stores_reference_next_to_scene(self):
        first = self.app.upload("C:\\fake\\My Hero!.png", b"one")
        self.assertEqual(first["path"], str(Path("references") / "My_Hero.png"))
        self.assertEqual(self.app.upload("My Hero!.png", b"one"), first)
        second = self.app.upload("My Hero!.png", b"two")
        self.assertEqual(second["path"], str(Path("references") / "My_Hero-2.png"))
        self.assertEqual((self.folder / second["path"]).read_bytes(), b"two")
        with self.assertRaises(ApiError):
            self.app.upload("evil.exe", b"x")

    def test_image_path_only_serves_existing_images(self):
        self.assertEqual(self.app.image_path("hero.png"), (self.folder / "hero.png").resolve())
        with self.assertRaises(ApiError):
            self.app.image_path("scene.md")
        with self.assertRaises(ApiError):
            self.app.image_path("missing.png")

    def test_open_without_path_uses_dialog(self):
        self.app.dialogs = FakeDialogs(None)
        self.assertEqual(self.app.open(None), {"cancelled": True})
        self.app.dialogs = FakeDialogs(str(self.scene))
        self.assertEqual(self.app.open(None)["document"]["name"], "Example")
        with self.assertRaises(ApiError):
            self.app.open(str(self.folder / "missing.md"))

    def wait_for_run(self):
        for _ in range(200):
            if not self.app.running:
                return
            time.sleep(0.02)
        self.fail("Run did not finish")

    def test_run_check_streams_cli_output(self):
        result = self.app.run("check")
        self.assertEqual(result, {"started": True})
        self.wait_for_run()
        status = self.app.run_status(0)
        output = "".join(status["lines"])
        self.assertEqual(status["exit_code"], 0, output)
        self.assertIn("--- Check ---", output)
        self.assertIn("First", output)
        self.assertEqual(self.app.run_status(status["next"])["lines"], [])

    def test_txt_export_asks_before_overwrite(self):
        txt = self.scene.with_suffix(".txt")
        txt.write_text("old", encoding="utf-8")
        self.assertIn("confirm", self.app.run("txt"))
        self.assertFalse(self.app.running)
        self.app.run("txt", overwrite=True)
        self.wait_for_run()
        self.assertEqual(self.app.exit_code, 0, "".join(self.app.output))
        self.assertNotEqual(txt.read_text(encoding="utf-8"), "old")

    def test_run_rejects_parallel_runs(self):
        with patch.object(WebApp, "_stream", side_effect=lambda command: time.sleep(0.3) or 0):
            self.app.run("check")
            with self.assertRaises(ApiError):
                self.app.run("generate")
            self.wait_for_run()
        with self.assertRaises(ApiError):
            self.app.run("unknown")


class HttpTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        (folder / "scene.md").write_text(EXAMPLE, encoding="utf-8")
        (folder / "hero.png").write_bytes(b"png")
        app = WebApp(FakeDialogs())
        app.load(folder / "scene.md")
        self.server = create_server(app, "secret", 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response, data

    def test_index_contains_token_and_static_files_load(self):
        response, data = self.request("GET", "/")
        self.assertEqual(response.status, 200)
        self.assertIn(b'content="secret"', data)
        for name in ("app.js", "app.css"):
            self.assertEqual(self.request("GET", f"/static/{name}")[0].status, 200)
        self.assertEqual(self.request("GET", "/static/../server.py")[0].status, 404)

    def test_api_requires_token_and_local_host(self):
        self.assertEqual(self.request("GET", "/api/state")[0].status, 403)
        response, data = self.request("GET", "/api/state", headers={"X-GenImage-Token": "secret"})
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)["document"]["name"], "Example")
        response, _ = self.request("GET", "/api/state", headers={"X-GenImage-Token": "secret", "Host": "evil.example"})
        self.assertEqual(response.status, 403)

    def test_image_and_json_errors(self):
        response, data = self.request("GET", "/api/image?token=secret&path=hero.png")
        self.assertEqual((response.status, data), (200, b"png"))
        modified = response.getheader("Last-Modified")
        response, _ = self.request("GET", "/api/image?token=secret&path=hero.png", headers={"If-Modified-Since": modified})
        self.assertEqual(response.status, 304)
        response, _ = self.request("POST", "/api/run", body=b"mode=check", headers={
            "X-GenImage-Token": "secret", "Content-Type": "application/x-www-form-urlencoded",
        })
        self.assertEqual(response.status, 415)
        response, data = self.request("POST", "/api/run", body=b'{"mode": "nope"}', headers={
            "X-GenImage-Token": "secret", "Content-Type": "application/json",
        })
        self.assertEqual(response.status, 400)
        self.assertIn("Unknown command", json.loads(data)["error"])


if __name__ == "__main__":
    unittest.main()
