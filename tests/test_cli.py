import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from genimage.cli import main


class TextDryRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        (self.directory / "hero.png").write_bytes(b"png")
        self.scene = self.directory / "scene.md"

    def run_cli(self, text, *args):
        self.scene.write_text(text, encoding="utf-8")
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = main([str(self.scene), *args])
        return result, stdout.getvalue(), stderr.getvalue()

    def test_only_complete_prompts_are_printed_once(self):
        result, stdout, stderr = self.run_cli(
            """# Scene: Test
## Style
Cinematic.
## Settings
variants: 2
## References
- #hero: hero.png | a hero
- #unused: unused.png
# Prompt: First
#hero walks.
# Prompt: Second
#hero runs.
""",
            "--dry-run", "--txt",
        )
        self.assertEqual(result, 0)
        self.assertEqual(
            stdout,
            "# Prompt: First\n\nCinematic.\n\nA hero (reference image 1) walks.\n\n"
            "# Prompt: Second\n\nCinematic.\n\nA hero (reference image 1) runs.\n",
        )
        self.assertEqual(stderr, "")

    def test_video_prompt_is_printed(self):
        result, stdout, stderr = self.run_cli(
            "## Settings\nmedia_type: video\naspect_ratio: 16:9\n"
            "# Prompt: Video\nA moving camera.\n",
            "--dry-run", "--txt",
        )
        self.assertEqual((result, stdout, stderr), (0, "# Prompt: Video\n\nA moving camera.\n", ""))

    def test_invalid_plan_reports_errors_without_partial_output(self):
        result, stdout, stderr = self.run_cli(
            "# Prompt: Valid\nA scene.\n# Prompt: Invalid\n#missing\n",
            "--dry-run", "--txt",
        )
        self.assertEqual(result, 1)
        self.assertEqual(stdout, "")
        self.assertIn("#missing", stderr)

    def test_txt_requires_dry_run_and_conflicts_with_json(self):
        for args in (("--txt",), ("--dry-run", "--txt", "--json")):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main([str(self.scene), *args])
                self.assertEqual(error.exception.code, 2)

    def test_summary_converts_recorded_credits_for_image_and_video(self):
        for media in ("image", "video"):
            with self.subTest(media=media):
                settings = "media_type: video\naspect_ratio: 16:9\n" if media == "video" else ""
                results = [
                    SimpleNamespace(succeeded=True, skipped=False, credits=18),
                    SimpleNamespace(succeeded=True, skipped=False, credits=54),
                    SimpleNamespace(succeeded=True, skipped=True, credits=0),
                    SimpleNamespace(succeeded=False, skipped=False, credits=0),
                ]
                runner = SimpleNamespace(run=lambda *args, **kwargs: results)
                factory = SimpleNamespace(batch_runner=lambda: runner, video_batch_runner=lambda: runner)
                with patch("genimage.cli.KieConfig.from_env"), patch(
                    "genimage.cli.KieClientFactory", return_value=factory
                ):
                    result, stdout, stderr = self.run_cli(
                        f"## Settings\n{settings}# Prompt: Test\nText\n"
                    )
                self.assertEqual(result, 1)
                self.assertIn("Done: 2 generated, 1 skipped, 1 failed, 72 credits (approx. $0.36).", stdout)
                self.assertEqual(stderr, "")

    def test_existing_file_mode_flags(self):
        for args, expected in (((), "suffix"), (("--skip-existing",), "skip"), (("--force",), "overwrite")):
            with self.subTest(args=args):
                calls = []
                runner = SimpleNamespace(run=lambda plan, **kwargs: calls.append(kwargs) or [])
                factory = SimpleNamespace(batch_runner=lambda: runner, video_batch_runner=lambda: runner)
                with patch("genimage.cli.KieConfig.from_env"), patch(
                    "genimage.cli.KieClientFactory", return_value=factory
                ):
                    self.run_cli("# Prompt: Test\nText\n", *args)
                self.assertEqual(calls, [{"existing": expected}])


if __name__ == "__main__":
    unittest.main()
