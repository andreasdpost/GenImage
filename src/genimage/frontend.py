"""Simple desktop editor for scene files."""

from __future__ import annotations

import os
import queue
import re
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from .editing import FIELDS, MODELS, cli_command, save_document
from .errors import KieError
from .scene.editor import EditablePrompt, EditableReference, SceneDocument
from .scene.parser import _COMMENT, _SETTING_LINE
from .scene.planner import ALLOWED_REFERENCE_SUFFIXES
from .scene.references import ALIAS_PATTERN

__all__ = ["FIELDS", "MODELS", "Frontend", "cli_command", "main", "save_document"]


class PromptFields:
    def __init__(
        self, parent: ttk.Frame, number: int, prompt: EditablePrompt,
        original_index: int | None, on_change: Callable[[], None],
        on_delete: Callable[["PromptFields"], None],
    ) -> None:
        frame = self.frame = ttk.LabelFrame(parent, text=f"Prompt {number}", padding=5)
        frame.pack(fill="x", expand=True, pady=4)
        frame.columnconfigure(1, weight=1)
        self.original_index = original_index
        self.active = tk.BooleanVar(value=prompt.active)
        self.active.trace_add("write", lambda *_: on_change())
        self.title = tk.StringVar(value=prompt.title)
        ttk.Checkbutton(frame, text="Active", variable=self.active).grid(row=0, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.title).grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Button(frame, text="Delete", command=lambda: on_delete(self)).grid(row=0, column=2)
        text_frame = ttk.Frame(frame)
        text_frame.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(5, 0))
        text_frame.columnconfigure(0, weight=1)
        self.text = tk.Text(text_frame, height=8, wrap="word", undo=True)
        self.text.grid(row=0, column=0, sticky="ew")
        self.scrollbar = ttk.Scrollbar(text_frame, orient="vertical", command=self.text.yview)
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.text.configure(yscrollcommand=self.scrollbar.set)
        self.text.bind("<MouseWheel>", self.scroll_text)
        self.text.insert("1.0", prompt.text)
        size_controls = ttk.Frame(frame)
        size_controls.grid(row=2, column=0, columnspan=3, sticky="e", pady=(3, 0))
        ttk.Label(size_controls, text="Text box:").pack(side="left")
        self.shrink_button = ttk.Button(
            size_controls, text="−", width=3, command=lambda: self.resize_text(-3)
        )
        self.shrink_button.pack(side="left", padx=2)
        self.grow_button = ttk.Button(
            size_controls, text="+", width=3, command=lambda: self.resize_text(3)
        )
        self.grow_button.pack(side="left")

    def scroll_text(self, event: tk.Event) -> str:
        self.text.yview_scroll(-int(event.delta / 120), "units")
        return "break"

    def resize_text(self, delta: int) -> None:
        self.text.configure(height=max(3, int(self.text.cget("height")) + delta))

    def value(self) -> EditablePrompt:
        return EditablePrompt(self.title.get(), self.text.get("1.0", "end-1c"), self.active.get())


class ReferenceFields:
    def __init__(
        self, parent: ttk.Frame, reference: EditableReference, original_index: int | None,
        on_delete: Callable[["ReferenceFields"], None],
        on_insert: Callable[["ReferenceFields", bool], None],
        drop_supported: bool,
    ) -> None:
        self.frame = ttk.Frame(parent)
        self.frame.pack(fill="x", pady=3)
        self.frame.columnconfigure(3, weight=1)
        self.frame.columnconfigure(6, weight=1)
        self.original_index = original_index
        self.tag = tk.StringVar(value=reference.tag)
        self.path = tk.StringVar(value=reference.path)
        self.description = tk.StringVar(value=reference.description)
        self.tag_button = ttk.Button(self.frame, text="Tag #", command=lambda: on_insert(self, False))
        self.tag_button.grid(row=0, column=0, sticky="w")
        tag_entry = ttk.Entry(self.frame, textvariable=self.tag, width=14)
        tag_entry.grid(row=0, column=1, padx=4)
        file_label = ttk.Label(self.frame, text="File")
        file_label.grid(row=0, column=2)
        self.path_entry = ttk.Entry(self.frame, textvariable=self.path)
        self.path_entry.grid(row=0, column=3, sticky="ew", padx=4)
        browse_button = ttk.Button(self.frame, text="Browse …", command=self.choose_file)
        browse_button.grid(row=0, column=4)
        description_label = ttk.Label(self.frame, text="Alias / description")
        description_label.grid(row=0, column=5, padx=4)
        description_entry = ttk.Entry(self.frame, textvariable=self.description)
        description_entry.grid(row=0, column=6, sticky="ew")
        delete_button = ttk.Button(self.frame, text="Delete", command=lambda: on_delete(self))
        delete_button.grid(row=0, column=7, padx=4)
        self.first_frame_button = ttk.Button(
            self.frame, text="As first frame", command=lambda: on_insert(self, True)
        )
        self.first_frame_button.grid(row=1, column=0, columnspan=2, sticky="w", pady=(3, 0))
        if drop_supported:
            from tkinterdnd2 import DND_FILES

            for widget in (
                self.frame, self.tag_button, tag_entry, file_label, self.path_entry, browse_button,
                description_label, description_entry, delete_button, self.first_frame_button,
            ):
                widget.drop_target_register(DND_FILES)
                widget.dnd_bind("<<Drop>>", self.drop_file)

    def drop_file(self, event: tk.Event) -> str:
        try:
            paths = self.frame.tk.splitlist(event.data)
            if len(paths) != 1:
                raise ValueError("Please drop exactly one image file onto the reference.")
            path = Path(paths[0])
            if (
                not path.is_absolute() or not path.is_file()
                or path.suffix.lower() not in ALLOWED_REFERENCE_SUFFIXES
            ):
                raise ValueError("Please select an existing PNG, JPG, JPEG or WebP file.")
            self.path.set(str(path.resolve()))
        except (tk.TclError, OSError, ValueError) as error:
            messagebox.showerror("Drop image", str(error))
            return "refuse_drop"
        return "copy"

    def choose_file(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select reference image",
            filetypes=(("Images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*.*")),
        )
        if selected:
            self.path.set(str(Path(selected).resolve()))

    def value(self) -> EditableReference:
        return EditableReference(self.tag.get(), self.path.get(), self.description.get())


class Frontend:
    def __init__(self, root: tk.Tk, drop_supported: bool = False) -> None:
        self.root = root
        self.drop_supported = drop_supported
        self.root.title("GenImage – Scene Editor")
        self.root.geometry("1000x800")
        self.document: SceneDocument | None = None
        self.path: Path | None = None
        self.prompt_fields: list[PromptFields] = []
        self.reference_fields: list[ReferenceFields] = []
        self.selected_prompt: PromptFields | None = None
        self.events: queue.Queue[tuple[str, str | int]] = queue.Queue()
        self.running = False

        toolbar = ttk.Frame(root, padding=5)
        toolbar.pack(fill="x")
        for label, command in (
            ("Open", self.open_file), ("Reload", self.reload), ("Save", self.save),
            ("Save as", self.save_as), ("Check", self.check),
            ("Compare prices", self.compare_prices),
            ("Export TXT", self.export_txt), ("Generate", self.generate),
        ):
            ttk.Button(toolbar, text=label, command=command).pack(side="left", padx=3)
        self.path_label = ttk.Label(toolbar, text="No template open")
        self.path_label.pack(side="left", padx=10)

        panes = ttk.Panedwindow(root, orient="vertical")
        panes.pack(fill="both", expand=True, padx=8, pady=5)
        canvas_frame = ttk.Frame(panes)
        panes.add(canvas_frame, weight=4)
        canvas = tk.Canvas(canvas_frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        form = ttk.Frame(canvas, padding=5)
        window = canvas.create_window((0, 0), window=form, anchor="nw")
        form.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        canvas.bind_all("<MouseWheel>", lambda event: canvas.yview_scroll(-int(event.delta / 120), "units"))

        header = ttk.Frame(form)
        header.pack(fill="x")
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="Scene name").grid(row=0, column=0, sticky="w")
        self.name = tk.StringVar()
        ttk.Entry(header, textvariable=self.name).grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Label(header, text="Style").grid(row=1, column=0, sticky="nw", pady=5)
        self.style = tk.Text(header, height=4, wrap="word", undo=True)
        self.style.grid(row=1, column=1, sticky="ew", padx=5, pady=5)
        style_size = ttk.Frame(header)
        style_size.grid(row=2, column=1, sticky="e", padx=5)
        ttk.Label(style_size, text="Text box:").pack(side="left")
        ttk.Button(style_size, text="−", width=3, command=lambda: self.resize_style(-3)).pack(side="left", padx=2)
        ttk.Button(style_size, text="+", width=3, command=lambda: self.resize_style(3)).pack(side="left")

        setting_frame = ttk.LabelFrame(form, text="Settings (empty = default)", padding=5)
        setting_frame.pack(fill="x", pady=5)
        self.settings: dict[str, tk.StringVar] = {}
        for index, (key, label, values) in enumerate(FIELDS):
            row, col = divmod(index, 2)
            ttk.Label(setting_frame, text=label).grid(row=row, column=col * 2, sticky="w", padx=5, pady=2)
            variable = tk.StringVar()
            self.settings[key] = variable
            widget = (
                ttk.Combobox(setting_frame, textvariable=variable, values=("", *values))
                if values else ttk.Entry(setting_frame, textvariable=variable)
            )
            widget.grid(row=row, column=col * 2 + 1, sticky="ew", padx=5, pady=2)
        setting_frame.columnconfigure(1, weight=1)
        setting_frame.columnconfigure(3, weight=1)
        reference_frame = ttk.LabelFrame(form, text="References", padding=5)
        reference_frame.pack(fill="x", pady=5)
        ttk.Label(
            reference_frame,
            text="Click a prompt, then choose Tag # or As first frame. The alias describes the image.",
        ).pack(anchor="w")
        ttk.Label(
            reference_frame,
            text=(
                "Drag an image file onto a reference row or select it via Browse."
                if self.drop_supported else
                "Drag-and-drop unavailable; select images via Browse."
            ),
        ).pack(anchor="w")
        self.reference_container = ttk.Frame(reference_frame)
        self.reference_container.pack(fill="x")
        ttk.Button(reference_frame, text="+ Add reference", command=self.add_reference).pack(anchor="w", pady=5)
        ttk.Label(form, text="Prompt text may also contain per-prompt settings and comments.").pack(anchor="w")
        self.all_active = tk.IntVar(value=0)
        self.all_active_checkbox = ttk.Checkbutton(
            form, text="All prompts active", variable=self.all_active,
            onvalue=1, offvalue=0, command=self.set_all_active,
        )
        self.all_active_checkbox.pack(anchor="w", pady=(5, 0))
        self.all_active_checkbox.state(["disabled"])
        self.prompt_container = ttk.Frame(form)
        self.prompt_container.pack(fill="x")
        ttk.Button(form, text="+ Add prompt", command=self.add_prompt).pack(anchor="w", pady=5)

        output_frame = ttk.LabelFrame(panes, text="CLI output", padding=5)
        panes.add(output_frame, weight=1)
        self.output = tk.Text(output_frame, height=9, wrap="word", state="disabled")
        output_scroll = ttk.Scrollbar(output_frame, command=self.output.yview)
        self.output.configure(yscrollcommand=output_scroll.set)
        self.output.pack(side="left", fill="both", expand=True)
        output_scroll.pack(side="right", fill="y")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Control-s>", self.save_shortcut)
        self.root.bind("<Control-S>", self.save_shortcut)
        self.root.bind("<Destroy>", self.on_destroy, add="+")
        self.poll_id = self.root.after(100, self.poll_events)

    def values(self) -> tuple[str, str, dict[str, str], list[EditablePrompt]]:
        return (
            self.name.get(), self.style.get("1.0", "end-1c"),
            {
                **(self.document.settings if self.document else {}),
                **{key: value.get() for key, value in self.settings.items()},
            },
            [fields.value() for fields in self.prompt_fields],
        )

    def dirty(self) -> bool:
        if self.document is None:
            return False
        name, style, settings, prompts = self.values()
        return (
            name != self.document.name or style != self.document.style
            or any(settings[key] != self.document.settings.get(key, "") for key in settings)
            or prompts != self.document.prompts
            or [item.value() for item in self.reference_fields] != self.document.references
        )

    def confirm_discard(self) -> bool:
        if not self.dirty():
            return True
        choice = messagebox.askyesnocancel("Unsaved changes", "Save changes now?")
        if choice is None:
            return False
        return self.save() if choice else True

    def load(self, path: Path) -> None:
        try:
            document = SceneDocument(path.read_text(encoding="utf-8"), path)
        except (OSError, UnicodeError, KieError, ValueError) as error:
            messagebox.showerror("Open template", str(error))
            return
        self.show_document(document, path)

    def show_document(self, document: SceneDocument, path: Path) -> None:
        self.document, self.path = document, path.resolve()
        self.selected_prompt = None
        self.path_label.configure(text=str(self.path))
        self.name.set(document.name)
        self.style.delete("1.0", "end")
        self.style.insert("1.0", document.style)
        for key, variable in self.settings.items():
            variable.set(document.settings.get(key, ""))
        for child in self.reference_container.winfo_children():
            child.destroy()
        self.reference_fields.clear()
        for index, reference in enumerate(document.references):
            self.add_reference(reference, original_index=index)
        for child in self.prompt_container.winfo_children():
            child.destroy()
        self.prompt_fields.clear()
        for index, prompt in enumerate(document.prompts):
            self.add_prompt(prompt, original_index=index)
        self.update_all_active()

    def reload(self) -> None:
        if self.path is None:
            messagebox.showinfo("Open template", "Please open a template first.")
            return
        if self.running:
            messagebox.showinfo("Run in progress", "Please wait until the running command has finished.")
            return
        if self.dirty() and not messagebox.askyesno(
            "Reload", "Unsaved changes in the window will be lost.\n\nReload the file from disk?"
        ):
            return
        self.load(self.path)

    def open_file(self) -> None:
        if not self.confirm_discard():
            return
        selected = filedialog.askopenfilename(
            title="Open template", filetypes=(("Markdown", "*.md"), ("All files", "*.*"))
        )
        if selected:
            self.load(Path(selected))

    def add_reference(
        self, reference: EditableReference | None = None, original_index: int | None = None
    ) -> None:
        if self.document is None:
            messagebox.showinfo("Open template", "Please open a template first.")
            return
        self.reference_fields.append(ReferenceFields(
            self.reference_container, reference or EditableReference("", ""),
            original_index, self.delete_reference, self.insert_reference, self.drop_supported,
        ))

    def delete_reference(self, fields: ReferenceFields) -> None:
        if not messagebox.askyesno(
            "Delete reference", "Remove reference? Uses of the tag in prompts remain unchanged."
        ):
            return
        fields.frame.destroy()
        self.reference_fields.remove(fields)

    def insert_reference(self, reference: ReferenceFields, as_first_frame: bool) -> None:
        prompt = self.selected_prompt
        if prompt is None or prompt not in self.prompt_fields:
            messagebox.showinfo("Select prompt", "Please click into the desired prompt text box first.")
            return
        tag = reference.tag.get().strip().removeprefix("#")
        if not re.fullmatch(ALIAS_PATTERN, tag):
            messagebox.showerror("Invalid tag", "Please enter a valid reference tag first.")
            return
        if as_first_frame:
            text = prompt.text.get("1.0", "end-1c")
            masked = _COMMENT.sub(lambda match: re.sub(r"[^\r\n]", " ", match.group()), text)
            matches = []
            lines = text.splitlines()
            for index, line in enumerate(masked.splitlines()):
                match = _SETTING_LINE.match(line)
                if match and re.sub(r"[_ ]", "", match.group(1).lower()) == "firstframe":
                    matches.append(index)
            if len(matches) > 1 or (matches and ("<!--" in lines[matches[0]] or "-->" in lines[matches[0]])):
                messagebox.showerror(
                    "Set first frame",
                    "Existing first frame settings cannot be replaced safely. "
                    "Please edit the first_frame line in the prompt manually.",
                )
                return
            if matches:
                line_number = matches[0] + 1
                prompt.text.delete(f"{line_number}.0", f"{line_number}.end")
                prompt.text.insert(f"{line_number}.0", f"first_frame: #{tag}")
            else:
                prompt.text.insert("1.0", f"first_frame: #{tag}\n")
        else:
            prompt.text.insert("insert", f"#{tag}")
        prompt.text.focus_set()
        prompt.text.see("insert")

    def add_prompt(self, prompt: EditablePrompt | None = None, original_index: int | None = None) -> None:
        if self.document is None:
            messagebox.showinfo("Open template", "Please open a template first.")
            return
        fields = PromptFields(
            self.prompt_container, len(self.prompt_fields) + 1, prompt or EditablePrompt("", ""),
            original_index, self.update_all_active, self.delete_prompt,
        )
        fields.text.bind("<FocusIn>", lambda _event: setattr(self, "selected_prompt", fields))
        self.prompt_fields.append(fields)
        self.update_all_active()

    def update_all_active(self) -> None:
        active = [fields.active.get() for fields in self.prompt_fields]
        self.all_active.set(1 if active and all(active) else 0 if not any(active) else -1)
        self.all_active_checkbox.state(["alternate"] if self.all_active.get() == -1 else ["!alternate"])
        self.all_active_checkbox.state(["!disabled"] if active else ["disabled"])

    def set_all_active(self) -> None:
        enabled = self.all_active.get() == 1
        for fields in self.prompt_fields:
            fields.active.set(enabled)
        self.update_all_active()

    def delete_prompt(self, fields: PromptFields) -> None:
        if len(self.prompt_fields) == 1:
            messagebox.showinfo("Delete prompt", "At least one prompt must remain.")
            return
        if not messagebox.askyesno(
            "Delete prompt",
            "Delete this prompt? Saving will renumber the following prompts.",
        ):
            return
        fields.frame.destroy()
        self.prompt_fields.remove(fields)
        if self.selected_prompt is fields:
            self.selected_prompt = None
        for number, item in enumerate(self.prompt_fields, start=1):
            item.frame.configure(text=f"Prompt {number}")
        self.update_all_active()

    def save_to(self, path: Path) -> bool:
        if self.document is None:
            messagebox.showinfo("Open template", "Please open a template first.")
            return False
        try:
            present = {item.original_index for item in self.prompt_fields}
            removed = frozenset(i for i in range(len(self.document.prompts)) if i not in present)
            present_references = {item.original_index for item in self.reference_fields}
            removed_references = frozenset(
                i for i in range(len(self.document.references)) if i not in present_references
            )
            content = self.document.render(
                *self.values(), path, removed,
                references=[item.value() for item in self.reference_fields],
                removed_reference_indices=removed_references,
            )
            new_document = SceneDocument(content, path)
            save_document(path, content)
        except (OSError, UnicodeError, KieError, ValueError) as error:
            messagebox.showerror("Save failed", str(error))
            return False
        heights = [int(item.text.cget("height")) for item in self.prompt_fields]
        self.show_document(new_document, path)
        for item, height in zip(self.prompt_fields, heights):
            item.text.configure(height=height)
        return True

    def save(self) -> bool:
        if self.path is None:
            return self.save_as()
        return self.save_to(self.path)

    def resize_style(self, delta: int) -> None:
        self.style.configure(height=max(3, int(self.style.cget("height")) + delta))

    def save_shortcut(self, event: tk.Event) -> str:
        self.save()
        return "break"

    def save_as(self) -> bool:
        if self.document is None:
            messagebox.showinfo("Open template", "Please open a template first.")
            return False
        selected = filedialog.asksaveasfilename(
            title="Save template", defaultextension=".md",
            filetypes=(("Markdown", "*.md"), ("All files", "*.*")),
        )
        return self.save_to(Path(selected)) if selected else False

    def check(self) -> None:
        self.run_cli(True)

    def compare_prices(self) -> None:
        self.run_cli(True, compare_prices=True)

    def export_txt(self) -> None:
        if not self.prepare_run():
            return
        assert self.path is not None
        destination = self.path.with_suffix(".txt")
        if destination.resolve() == self.path.resolve():
            messagebox.showerror("Export failed", "The TXT file must not be the open template.")
            return
        if destination.exists() and not messagebox.askyesno(
            "Overwrite TXT file", f"The file already exists:\n{destination}\n\nOverwrite?"
        ):
            return
        self.append_output("\n--- Export TXT ---\n")
        self.running = True
        threading.Thread(
            target=self._export_process, args=(cli_command(self.path, True, txt=True), destination), daemon=True,
        ).start()

    def generate(self) -> None:
        if self.running:
            messagebox.showinfo("Run in progress", "Please wait until the running command has finished.")
            return
        if self.document is None:
            messagebox.showinfo("Open template", "Please open a template first.")
            return
        if messagebox.askyesno(
            "Confirm costs",
            "Generation may consume credits. Use 'Check' first to review the costs.\n\nStart now?",
        ):
            self.run_cli(False)

    def prepare_run(self) -> bool:
        if self.running:
            messagebox.showinfo("Run in progress", "Please wait until the running command has finished.")
            return False
        if self.document is None or self.path is None:
            messagebox.showinfo("Open template", "Please open a template first.")
            return False
        if self.dirty():
            if not messagebox.askyesno("Save", "Save changes before running?"):
                return False
            if not self.save():
                return False
        return True

    def run_cli(self, dry_run: bool, compare_prices: bool = False) -> None:
        if not self.prepare_run():
            return
        assert self.path is not None
        command = cli_command(self.path, dry_run, compare_prices=compare_prices)
        title = "Compare prices" if compare_prices else "Check" if dry_run else "Generate"
        self.append_output(f"\n--- {title} ---\n")
        self.running = True
        threading.Thread(target=self._run_process, args=(command,), daemon=True).start()

    def _run_process(self, command: list[str]) -> None:
        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            with subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=env,
            ) as process:
                assert process.stdout is not None
                for line in process.stdout:
                    self.events.put(("output", line))
                code = process.wait()
        except OSError as error:
            self.events.put(("output", f"Could not start CLI: {error}\n"))
            code = 1
        self.events.put(("done", code))

    def _export_process(self, command: list[str], destination: Path) -> None:
        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            result = subprocess.run(
                command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", env=env,
            )
            if result.stderr:
                self.events.put(("output", result.stderr))
            if result.returncode:
                self.events.put(("output", "Export failed; the TXT file was not changed.\n"))
                code = result.returncode
            else:
                save_document(destination, result.stdout)
                self.events.put(("output", f"Export saved: {destination}\n"))
                code = 0
        except OSError as error:
            self.events.put(("output", f"Export failed: {error}\n"))
            code = 1
        self.events.put(("done", code))

    def append_output(self, text: str) -> None:
        self.output.configure(state="normal")
        self.output.insert("end", text)
        self.output.see("end")
        self.output.configure(state="disabled")

    def poll_events(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "output":
                    self.append_output(str(value))
                else:
                    self.running = False
                    self.append_output(f"\nFinished with exit code {value}.\n")
        except queue.Empty:
            pass
        self.poll_id = self.root.after(100, self.poll_events)

    def on_destroy(self, event: tk.Event) -> None:
        if event.widget is self.root:
            self.root.after_cancel(self.poll_id)

    def close(self) -> None:
        if self.running:
            messagebox.showinfo("Run in progress", "Please wait until the running command has finished.")
            return
        if self.confirm_discard():
            self.root.destroy()


def main() -> None:
    try:
        from tkinterdnd2 import TkinterDnD
    except ModuleNotFoundError as error:
        if error.name != "tkinterdnd2":
            raise
        root = tk.Tk()
        Frontend(root)
    else:
        try:
            root = TkinterDnD.Tk()
        except (RuntimeError, tk.TclError) as error:
            root = tk.Tk()
            messagebox.showwarning(
                "Drag-and-drop unavailable",
                f"Drag-and-drop could not be started: {error}\n"
                "File selection via Browse is still available.",
                parent=root,
            )
            Frontend(root)
        else:
            Frontend(root, drop_supported=True)
    root.mainloop()


if __name__ == "__main__":
    main()
