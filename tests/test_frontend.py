import contextlib
import io
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from genimage.cli import main
from genimage.frontend import Frontend, cli_command, save_document
from genimage.scene import SceneFormatError, SceneParser, ScenePlanner
from genimage.scene.editor import EditablePrompt, EditableReference, SceneDocument


EXAMPLE = """# Scene: Example

## Style
Cinematic.

## Settings
- media_type: image
- model: nano-banana-pro
<!-- keep settings comment -->

## References
- #hero: "hero.png" | the hero
<!-- keep reference comment -->

# Prompt: First
variants: 2
<!-- keep prompt comment -->
#hero walks.

# Prompt: Second
#hero runs.
"""


class FrontendDocumentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.source = self.folder / "scene.md"
        (self.folder / "hero.png").write_bytes(b"png")
        self.doc = SceneDocument(EXAMPLE, self.source)
        self.style = self.doc.style
        self.settings = dict(self.doc.settings)
        self.prompts = [EditablePrompt(p.title, p.text, p.active) for p in self.doc.prompts]

    def render(self, doc=None, path=None):
        if doc is None:
            return self.doc.render(
                self.doc.name, self.style, self.settings, self.prompts, path or self.source
            )
        return doc.render(doc.name, doc.style, doc.settings, doc.prompts, path or self.source)

    def test_roundtrip_unmodified_examples(self):
        for path in Path("examples/scenes").glob("*.md"):
            with self.subTest(path=path):
                content = path.read_text(encoding="utf-8")
                doc = SceneDocument(content, path)
                self.assertEqual(self.render(doc, path), content)

    def test_edit_preserves_comments_references_and_prompt_overrides(self):
        self.style = "New style."
        self.settings["model"] = "nano-banana-2"
        self.prompts[1].title = "Renamed"
        self.prompts[1].active = False
        self.prompts.append(EditablePrompt("Third", "A new scene."))
        result = self.render()
        for text in ("<!-- keep settings comment -->", "<!-- keep reference comment -->",
                     "<!-- keep prompt comment -->", "variants: 2", '#hero: "hero.png"'):
            self.assertIn(text, result)
        scene = SceneParser().parse(result, self.source)
        self.assertEqual(scene.style, "New style.")
        self.assertEqual(scene.settings.model, "nano-banana-2")
        self.assertEqual([p.active for p in scene.prompts], [True, False, True])
        self.assertEqual(scene.prompts[0].settings.variants, 2)

    def test_save_as_rebases_references_and_keeps_scene_name(self):
        destination = self.folder / "other" / "new.md"
        destination.parent.mkdir()
        result = self.render(path=destination)
        scene = SceneParser().parse(result, destination)
        self.assertEqual(scene.references[0].path.resolve(), (self.folder / "hero.png").resolve())
        self.assertIn("<!-- keep reference comment -->", result)

        doc = SceneDocument("# Prompt: Test\nText\n", self.source)
        moved = self.render(doc, destination)
        self.assertEqual(SceneParser().parse(moved, destination).name, "scene")
        self.assertEqual(self.render(SceneDocument(moved, destination), destination), moved)

    def test_edit_add_delete_references_and_save_as(self):
        destination = self.folder / "other" / "new.md"
        destination.parent.mkdir()
        refs = [EditableReference("hero", "hero.png", "new hero"),
                EditableReference("other", "other image.png", "other image")]
        content = self.doc.render(
            self.doc.name, self.style, self.settings, self.prompts, destination, references=refs
        )
        scene = SceneParser().parse(content, destination)
        self.assertEqual([r.alias for r in scene.references], ["hero", "other"])
        self.assertEqual(scene.references[0].description, "new hero")
        self.assertEqual(scene.references[1].path.resolve(), (self.folder / "other image.png").resolve())
        self.assertIn("<!-- keep reference comment -->", content)
        doc = SceneDocument(content, destination)
        new = doc.render(
            doc.name, doc.style, doc.settings, doc.prompts, destination,
            references=[doc.references[1]], removed_reference_indices=frozenset({0}),
        )
        self.assertEqual([r.alias for r in SceneParser().parse(new, destination).references], ["other"])
        self.assertIn("<!-- keep reference comment -->", new)

    def test_add_reference_without_section_and_validate_inputs(self):
        doc = SceneDocument("# Prompt: Test\n#hero walks\n", self.source)
        ref = EditableReference("#hero", "hero.png", "a hero")
        result = doc.render(doc.name, "Style", {}, doc.prompts, self.source, references=[ref])
        parsed = SceneParser().parse(result, self.source)
        self.assertEqual(parsed.references[0].label, "a hero")
        self.assertTrue(ScenePlanner().plan(parsed, self.folder).is_valid)
        for invalid in (
            EditableReference("bad tag", "hero.png"),
            EditableReference("hero", ""),
            EditableReference("hero", "https://example.com/image.png"),
            EditableReference("hero", "hero.png", "<!-- hidden -->"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises((ValueError, SceneFormatError)):
                doc.render(doc.name, doc.style, {}, doc.prompts, self.source, references=[invalid])
        with self.assertRaisesRegex(ValueError, "duplicated"):
            doc.render(doc.name, doc.style, {}, doc.prompts, self.source, references=[ref, ref])

    def test_reference_inline_comment_is_not_lost(self):
        doc = SceneDocument("## References\n#hero: hero.png <!-- important -->\n# Prompt: P\nText\n", self.source)
        self.assertIn("<!-- important -->", self.render(doc))
        with self.assertRaisesRegex(ValueError, "comment"):
            doc.render(doc.name, doc.style, {}, doc.prompts, self.source,
                       references=[EditableReference("hero", "hero.png", "changed")])

    def test_rejects_unsafe_content_and_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, "more than once"):
            SceneDocument("## Settings\nmodel: x\nmodel: y\n# Prompt: P\nT\n", self.source)
        with self.assertRaisesRegex(ValueError, "comment"):
            SceneDocument("<!-- not closed\n# Prompt: P\nT\n", self.source)
        self.prompts[0].title = ""
        with self.assertRaisesRegex(ValueError, "title"):
            self.render()

    def test_missing_sections_can_be_added(self):
        doc = SceneDocument("# Prompt: P\nText\n", self.source)
        result = doc.render(doc.name, "A style", {"model": "nano-banana-2"}, doc.prompts, self.source)
        scene = SceneParser().parse(result, self.source)
        self.assertEqual((scene.style, scene.settings.model), ("A style", "nano-banana-2"))

    def test_new_scene_heading_and_style_insert_in_correct_order(self):
        doc = SceneDocument("# Prompt: P\nText\n", self.source)
        destination = self.folder / "renamed.md"
        result = doc.render(doc.name, "A style", {"model": "nano-banana-2"}, doc.prompts, destination)
        reopened = SceneDocument(result, destination)
        self.assertEqual(reopened.name, "scene")
        self.assertEqual(reopened.style, "A style")
        changed = reopened.render(reopened.name, "Changed", reopened.settings, reopened.prompts, destination)
        self.assertEqual(SceneParser().parse(changed, destination).name, "scene")

    def test_style_multiline_comment_and_invalid_heading(self):
        self.style = "Before\n<!-- note\nnote -->\nAfter"
        result = self.render()
        self.assertIn("<!-- note\nnote -->", result)
        self.style = "Before\n## Settings\nmodel: nano-banana-2"
        with self.assertRaisesRegex(SceneFormatError, "Style"):
            self.render()

    def test_disabled_prompts_keep_indices_and_do_not_execute(self):
        self.prompts[0].active = False
        result = self.render()
        scene = SceneParser().parse(result, self.source)
        plan = ScenePlanner().plan(scene, self.folder)
        self.assertTrue(plan.is_valid)
        self.assertEqual([item.output_stem for item in plan.items], ["02_second"])
        self.assertEqual(plan.task_count, 1)
        self.assertIn("<!-- keep prompt comment -->", result)
        self.prompts[1].active = False
        result = self.render()
        plan = ScenePlanner().plan(SceneParser().parse(result, self.source), self.folder)
        self.assertFalse(plan.is_valid)
        self.assertIn("No active prompt", plan.problems[0].message)
        self.source.write_text(result, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with patch("genimage.cli.KieClientFactory") as factory:
                self.assertEqual(main([str(self.source)]), 1)
                factory.assert_not_called()

    def test_disabled_marker_must_be_immediately_after_heading(self):
        scene = SceneParser().parse(
            "# Prompt: P\nText\n<!-- genimage:disabled -->\n", self.source
        )
        self.assertTrue(scene.prompts[0].active)

    def test_compare_prices_command(self):
        command = cli_command(self.source, True, compare_prices=True)
        self.assertEqual(command[-2:], [str(self.source), "--compare-prices"])
        self.assertNotIn("--dry-run", command)

    def test_atomic_save_and_real_cli_dry_run(self):
        save_document(self.source, self.render())
        result = subprocess.run(cli_command(self.source, True), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("First", result.stdout)
        self.assertIn("Second", result.stdout)

    def test_delete_prompt_and_add_new_without_losing_other_content(self):
        self.prompts.pop(0)
        self.prompts[0].title = "Edited second"
        self.prompts.append(EditablePrompt("Third", "New prompt"))
        result = self.doc.render(
            self.doc.name, self.style, self.settings, self.prompts, self.source, frozenset({0})
        )
        self.assertNotIn("# Prompt: First", result)
        self.assertNotIn("keep prompt comment", result)
        self.assertIn("<!-- keep settings comment -->", result)
        self.assertIn('<!-- keep reference comment -->', result)
        scene = SceneParser().parse(result, self.source)
        self.assertEqual([p.title for p in scene.prompts], ["Edited second", "Third"])
        self.assertEqual(scene.prompts[0].text, "#hero runs.")

    def test_delete_last_prompt_with_added_prompt_and_header_changes(self):
        doc = SceneDocument("# Prompt: First\nText\n# Prompt: Last\nOther\n", self.source)
        result = doc.render(
            doc.name, "New style", {}, [doc.prompts[0], EditablePrompt("New", "New text")],
            self.source, frozenset({1}),
        )
        scene = SceneParser().parse(result, self.source)
        self.assertEqual(scene.style, "New style")
        self.assertEqual([prompt.title for prompt in scene.prompts], ["First", "New"])
        with self.assertRaisesRegex(ValueError, "At least one prompt"):
            doc.render(doc.name, doc.style, {}, [], self.source, frozenset({0, 1}))

    def test_real_generation_uses_only_active_prompts_with_fake_runner(self):
        self.prompts[0].active = False
        self.source.write_text(self.render(), encoding="utf-8")
        indices = []

        def run(plan, **kwargs):
            indices.extend(item.index for item in plan.items)
            return [SimpleNamespace(succeeded=True, skipped=False, credits=0) for item in plan.items]

        runner = SimpleNamespace(run=run)
        factory = SimpleNamespace(batch_runner=lambda: runner)
        with patch("genimage.cli.KieConfig.from_env"), patch(
            "genimage.cli.KieClientFactory", return_value=factory
        ), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(self.source)]), 0)
        self.assertIn("1 generated", output.getvalue())
        self.assertEqual(indices, [2])


class FrontendWindowTest(unittest.TestCase):
    def test_drag_drop_reference_target_and_persistence(self):
        import tkinter as tk

        try:
            from tkinterdnd2 import TkinterDnD
        except ModuleNotFoundError:
            self.skipTest("Optional drag-and-drop dependency missing")
        try:
            root = TkinterDnD.Tk()
        except (tk.TclError, RuntimeError) as error:
            self.skipTest(f"Drag-and-drop unavailable: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            image = Path(tmp) / "image with spaces ü.png"
            image.write_bytes(b"png")
            path.write_text("# Prompt: P\n#hero walks\n", encoding="utf-8")
            app = Frontend(root, drop_supported=True)
            app.load(path)
            app.add_reference()
            reference = app.reference_fields[0]
            reference.tag.set("hero")
            reference.description.set("a hero")
            for widget in (reference.frame, reference.tag_button, reference.path_entry):
                types = root.tk.call("bind", widget._w, "<<DropTargetTypes>>")
                self.assertTrue(types)
                self.assertTrue(widget.dnd_bind("<<Drop>>"))
            event = SimpleNamespace(data=root.tk.call("list", str(image)))
            self.assertEqual(reference.drop_file(event), "copy")
            self.assertEqual(reference.path.get(), str(image.resolve()))
            self.assertEqual((reference.tag.get(), reference.description.get()), ("hero", "a hero"))
            self.assertTrue(app.dirty())
            self.assertTrue(app.save())
            self.assertEqual(SceneParser().parse_file(path).references[0].path.resolve(), image.resolve())
            reference = app.reference_fields[0]
            prior = reference.path.get()
            invalid_inputs = (
                root.tk.call("list", str(image), str(image)),
                root.tk.call("list", str(Path(tmp) / "missing.png")),
                root.tk.call("list", str(path)),
                "{unclosed",
            )
            for data in invalid_inputs:
                with self.subTest(data=data), patch("genimage.frontend.messagebox.showerror") as error:
                    self.assertEqual(reference.drop_file(SimpleNamespace(data=data)), "refuse_drop")
                    error.assert_called_once()
                    self.assertEqual(reference.path.get(), prior)

    def test_export_txt_real_cli_and_overwrite_confirmation(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene with spaces.md"
            (path.parent / "hero.png").write_bytes(b"png")
            path.write_text(
                "## Style\nStyle with umlauts: äöü.\n"
                "## References\n#hero: hero.png | a figure\n"
                "# Prompt: One\n#hero walks.\n"
                "# Prompt: Off\n<!-- genimage:disabled -->\nDo not export.\n",
                encoding="utf-8",
            )
            app = Frontend(root)
            app.load(path)
            app.prompt_fields[0].title.set("Edited")
            with patch("genimage.frontend.messagebox.askyesno", return_value=True) as confirm:
                app.export_txt()
                confirm.assert_called_once()
            deadline = time.monotonic() + 15
            while app.running and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            self.assertFalse(app.running)
            target = path.with_suffix(".txt")
            expected = "# Prompt: Edited\n\nStyle with umlauts: äöü.\n\nA figure (reference image 1) walks.\n"
            self.assertEqual(target.read_text(encoding="utf-8"), expected)
            self.assertIn(str(target), app.output.get("1.0", "end"))
            target.write_text("existing", encoding="utf-8")
            with patch("genimage.frontend.messagebox.askyesno", return_value=False):
                app.export_txt()
            self.assertEqual(target.read_text(encoding="utf-8"), "existing")
            self.assertFalse(app.running)
            with patch("genimage.frontend.messagebox.askyesno", return_value=True):
                app.export_txt()
            deadline = time.monotonic() + 15
            while app.running and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            self.assertFalse(app.running)
            self.assertEqual(target.read_text(encoding="utf-8"), expected)

    def test_export_error_preserves_existing_file_and_displays_error(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text("# Prompt: Invalid\n#missing\n", encoding="utf-8")
            target = path.with_suffix(".txt")
            target.write_text("existing", encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            with patch("genimage.frontend.messagebox.askyesno", return_value=True):
                app.export_txt()
            deadline = time.monotonic() + 15
            while app.running and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            self.assertFalse(app.running)
            self.assertEqual(target.read_text(encoding="utf-8"), "existing")
            output = app.output.get("1.0", "end")
            self.assertIn("#missing", output)
            self.assertIn("Export failed", output)
            self.assertIn("exit code 1", output)

    def test_export_requires_saved_changes_and_handles_write_error(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text("# Prompt: P\nText\n", encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            app.prompt_fields[0].title.set("Changed")
            with patch("genimage.frontend.messagebox.askyesno", return_value=False):
                app.export_txt()
            self.assertFalse(path.with_suffix(".txt").exists())
            self.assertTrue(app.dirty())
            self.assertTrue(app.save())
            with patch("genimage.frontend.save_document", side_effect=OSError("No write access")):
                app.export_txt()
                deadline = time.monotonic() + 15
                while app.running and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
            self.assertFalse(app.running)
            self.assertFalse(path.with_suffix(".txt").exists())
            self.assertIn("No write access", app.output.get("1.0", "end"))

    def test_prompt_scrollbar_and_resizing(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text("# Prompt: P\n" + "\n".join(f"Line {i}" for i in range(50)) + "\n",
                            encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            prompt = app.prompt_fields[0]
            root.update_idletasks()
            self.assertEqual(int(prompt.text.cget("height")), 8)
            self.assertNotEqual(prompt.scrollbar.cget("command"), "")
            self.assertNotEqual(prompt.text.cget("yscrollcommand"), "")
            before = prompt.text.yview()[0]
            prompt.scrollbar.tk.call(prompt.scrollbar.cget("command"), "moveto", "1.0")
            self.assertGreater(prompt.text.yview()[0], before)
            self.assertEqual(prompt.scroll_text(SimpleNamespace(delta=120)), "break")
            prompt.grow_button.invoke()
            self.assertEqual(int(prompt.text.cget("height")), 11)
            self.assertFalse(app.dirty())
            self.assertTrue(app.save())
            prompt = app.prompt_fields[0]
            self.assertEqual(int(prompt.text.cget("height")), 11)
            for _ in range(10):
                prompt.shrink_button.invoke()
            self.assertEqual(int(prompt.text.cget("height")), 3)
            self.assertEqual(prompt.value().text.count("Line "), 50)

    def test_insert_reference_at_cursor_and_set_first_frame(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            (path.parent / "car.png").write_bytes(b"png")
            path.write_text(
                "## Settings\nmedia_type: video\nmodel: google/gemini-omni-flash-1-2\n"
                "## References\n#car: car.png | a car\n"
                "# Prompt: First\nA drives.\n# Prompt: Second\nOther.\n",
                encoding="utf-8",
            )
            app = Frontend(root)
            app.load(path)
            reference = app.reference_fields[0]
            with patch("genimage.frontend.messagebox.showinfo") as info:
                reference.tag_button.invoke()
                info.assert_called_once()
            prompt = app.prompt_fields[0]
            prompt.text.event_generate("<FocusIn>")
            prompt.text.mark_set("insert", "1.2")
            reference.tag_button.invoke()
            self.assertEqual(prompt.value().text, "A #cardrives.")
            prompt.text.mark_set("insert", "1.6")
            prompt.text.insert("insert", " ")
            reference.first_frame_button.invoke()
            self.assertEqual(prompt.value().text, "first_frame: #car\nA #car drives.")
            reference.first_frame_button.invoke()
            self.assertEqual(prompt.value().text.count("first_frame:"), 1)
            self.assertEqual(app.prompt_fields[1].value().text, "Other.")
            self.assertTrue(app.save())
            scene = SceneParser().parse_file(path)
            self.assertEqual(scene.prompts[0].settings.first_frame, "car")
            self.assertIsNone(scene.prompts[1].settings.first_frame)
            self.assertTrue(ScenePlanner().plan(scene, path.parent).is_valid)
            with patch("genimage.frontend.messagebox.showinfo") as info:
                app.reference_fields[0].tag_button.invoke()
                info.assert_called()
            second = app.prompt_fields[1]
            second.text.event_generate("<FocusIn>")
            second.text.mark_set("insert", "end-1c")
            app.reference_fields[0].tag_button.invoke()
            self.assertEqual(second.value().text, "Other.#car")
            with patch("genimage.frontend.messagebox.askyesno", return_value=True):
                app.delete_prompt(second)
            with patch("genimage.frontend.messagebox.showinfo") as info:
                app.reference_fields[0].first_frame_button.invoke()
                info.assert_called_once()

    def test_first_frame_replaces_only_safe_uncommented_setting(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text(
                "## References\n#car: car.png\n"
                "# Prompt: P\n<!-- first_frame: #old -->\n"
                "first frame: #old\nText\n",
                encoding="utf-8",
            )
            app = Frontend(root)
            app.load(path)
            prompt = app.prompt_fields[0]
            prompt.text.event_generate("<FocusIn>")
            app.reference_fields[0].first_frame_button.invoke()
            self.assertEqual(
                prompt.value().text, "<!-- first_frame: #old -->\nfirst_frame: #car\nText"
            )
            prompt.text.delete("1.0", "end")
            prompt.text.insert("1.0", "first_frame: #old <!-- note -->\nText")
            with patch("genimage.frontend.messagebox.showerror") as error:
                app.reference_fields[0].first_frame_button.invoke()
                error.assert_called_once()
            self.assertEqual(prompt.value().text, "first_frame: #old <!-- note -->\nText")
            prompt.text.delete("1.0", "end")
            prompt.text.insert("1.0", "first_frame: #old\nfirst_frame: #car\nText")
            with patch("genimage.frontend.messagebox.showerror") as error:
                app.reference_fields[0].first_frame_button.invoke()
                error.assert_called_once()
            self.assertEqual(prompt.value().text, "first_frame: #old\nfirst_frame: #car\nText")
            app.reference_fields[0].tag.set("bad tag")
            with patch("genimage.frontend.messagebox.showerror") as error:
                app.reference_fields[0].tag_button.invoke()
                error.assert_called_once()

    def test_hidden_global_first_frame_survives_edit_and_save(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text(
                "## Settings\nmedia_type: video\nfirst_frame: #hero\n"
                "## References\n#hero: hero.png\n"
                "# Prompt: P\nfirst_frame: #hero\nText\n",
                encoding="utf-8",
            )
            app = Frontend(root)
            app.load(path)
            self.assertNotIn("first_frame", app.settings)
            self.assertFalse(app.dirty())
            app.prompt_fields[0].title.set("Edited")
            self.assertTrue(app.save())
            scene = SceneParser().parse_file(path)
            self.assertEqual(scene.settings.first_frame, "hero")
            self.assertEqual(scene.prompts[0].settings.first_frame, "hero")
            self.assertFalse(app.dirty())

    def test_reference_controls_save_reopen_and_validate(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            image = Path(tmp) / "selected image.png"
            image.write_bytes(b"png")
            path.write_text("# Prompt: P\n#hero walks\n", encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            app.add_reference()
            reference = app.reference_fields[0]
            reference.tag.set("hero")
            reference.description.set("a hero")
            with patch("genimage.frontend.filedialog.askopenfilename", return_value=str(image)):
                reference.choose_file()
            self.assertEqual(Path(reference.path.get()), image)
            self.assertTrue(app.dirty())
            self.assertTrue(app.save())
            self.assertFalse(app.dirty())
            self.assertEqual(app.reference_fields[0].description.get(), "a hero")
            parsed = SceneParser().parse_file(path)
            self.assertEqual(parsed.references[0].path.resolve(), image.resolve())
            self.assertTrue(ScenePlanner().plan(parsed, path.parent).is_valid)
            app.check()
            deadline = time.monotonic() + 15
            while app.running and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            self.assertFalse(app.running, "CLI dry run did not finish")
            output = app.output.get("1.0", "end")
            self.assertIn("A hero (reference image 1)", output)
            self.assertIn("exit code 0", output)
            app.reference_fields[0].tag.set("invalid tag")
            with patch("genimage.frontend.messagebox.showerror") as error:
                self.assertFalse(app.save())
                error.assert_called_once()
            self.assertEqual(SceneParser().parse_file(path).references[0].alias, "hero")
            with patch("genimage.frontend.messagebox.askyesno", return_value=True):
                app.delete_reference(app.reference_fields[0])
            self.assertTrue(app.save())
            self.assertEqual(SceneParser().parse_file(path).references, ())

    def test_toggle_all_delete_and_save(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text(EXAMPLE, encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            self.assertEqual(app.all_active.get(), 1)
            app.all_active_checkbox.invoke()
            self.assertEqual([p.active.get() for p in app.prompt_fields], [False, False])
            self.assertTrue(app.dirty())
            app.prompt_fields[0].active.set(True)
            self.assertEqual(app.all_active.get(), -1)
            app.all_active_checkbox.invoke()
            self.assertEqual([p.active.get() for p in app.prompt_fields], [True, True])
            self.assertFalse(app.dirty())
            app.add_prompt(EditablePrompt("New", "New text", False))
            self.assertEqual(app.all_active.get(), -1)
            with patch("genimage.frontend.messagebox.askyesno", return_value=False):
                button = next(
                    child for child in app.prompt_fields[0].frame.winfo_children()
                    if child.winfo_class() == "TButton"
                )
                button.invoke()
            self.assertEqual(len(app.prompt_fields), 3)
            with patch("genimage.frontend.messagebox.askyesno", return_value=True):
                app.delete_prompt(app.prompt_fields[0])
            self.assertEqual(app.prompt_fields[0].frame.cget("text"), "Prompt 1")
            app.all_active_checkbox.invoke()
            self.assertEqual([p.active.get() for p in app.prompt_fields], [True, True])
            self.assertTrue(app.save())
            self.assertFalse(app.dirty())
            scene = SceneParser().parse_file(path)
            self.assertEqual([p.title for p in scene.prompts], ["Second", "New"])
            self.assertEqual([p.active for p in scene.prompts], [True, True])
            with patch("genimage.frontend.messagebox.askyesno", return_value=True):
                app.delete_prompt(app.prompt_fields[1])
            with patch("genimage.frontend.messagebox.showinfo") as info:
                app.delete_prompt(app.prompt_fields[0])
                info.assert_called_once()
            self.assertEqual(len(app.prompt_fields), 1)
            self.assertTrue(app.save())
            self.assertEqual([p.title for p in SceneParser().parse_file(path).prompts], ["Second"])

    def test_toggle_all_is_persisted(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text(EXAMPLE, encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            app.all_active_checkbox.invoke()
            self.assertTrue(app.save())
            self.assertEqual([p.active for p in SceneParser().parse_file(path).prompts], [False, False])
            self.assertEqual(app.all_active.get(), 0)
            app.all_active_checkbox.invoke()
            self.assertTrue(app.save())
            self.assertEqual([p.active for p in SceneParser().parse_file(path).prompts], [True, True])

    def test_window_reload_picks_up_external_changes(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text("# Scene: Old\n# Prompt: First\nText\n", encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            path.write_text("# Scene: New\n# Prompt: First\nText\n# Prompt: Second\nMore\n", encoding="utf-8")
            app.reload()
            self.assertEqual(app.name.get(), "New")
            self.assertEqual(len(app.prompt_fields), 2)
            self.assertFalse(app.dirty())

    def test_window_open_edit_save_and_check(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.md"
            path.write_text("# Scene: Window\n# Prompt: First\nText\n", encoding="utf-8")
            app = Frontend(root)
            app.load(path)
            self.assertFalse(app.dirty())
            app.prompt_fields[0].active.set(False)
            app.add_prompt(EditablePrompt("Second", "More text"))
            self.assertTrue(app.save())
            self.assertFalse(app.dirty())
            with patch.object(app, "_run_process") as runner:
                app.check()
                for _ in range(100):
                    if runner.called:
                        break
                    root.update()
                self.assertTrue(runner.called)
                self.assertEqual(runner.call_args.args[0], cli_command(path, True))
            parsed = SceneParser().parse_file(path)
            self.assertEqual([p.active for p in parsed.prompts], [False, True])

    def test_actual_dry_run_from_window(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "video.md"
            path.write_text(
                "# Scene: Video\n## Settings\nmedia_type: video\n"
                "model: google/gemini-omni-flash-1-2\naspect_ratio: 16:9\n"
                "# Prompt: Walk through the rain\nA person walks.\n",
                encoding="utf-8",
            )
            app = Frontend(root)
            app.load(path)
            app.check()
            deadline = time.monotonic() + 15
            while app.running and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            self.assertFalse(app.running, "CLI dry run did not finish")
            output = app.output.get("1.0", "end")
            self.assertIn("Walk through the rain", output)
            self.assertIn("exit code 0", output)

    def test_window_save_as_reference_scene_and_dry_run(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No desktop available: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            app = Frontend(root)
            app.load(Path("examples/scenes/banana-alps.md"))
            app.prompt_fields[0].active.set(False)
            destination = Path(tmp) / "copy.md"
            self.assertTrue(app.save_to(destination))
            parsed = SceneParser().parse_file(destination)
            self.assertEqual(
                parsed.references[0].path.resolve(),
                Path("examples/references/banana.png").resolve(),
            )
            app.check()
            deadline = time.monotonic() + 15
            while app.running and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            self.assertFalse(app.running, "CLI dry run did not finish")
            output = app.output.get("1.0", "end")
            self.assertIn("[02] Summit panorama", output)
            self.assertNotIn("[01] Arrival", output)
            self.assertIn("exit code 0", output)


if __name__ == "__main__":
    unittest.main()
