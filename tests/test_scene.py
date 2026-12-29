import tempfile
import unittest
from pathlib import Path

from genimage.models import AspectRatio, Resolution, VeoGenerationType, VeoModel
from genimage.scene import SceneFormatError, SceneParser, ScenePlanner
from genimage.services import DryRunReport

SCENE = """# Scene: Alps Test

## Style
Photo-realistic Alpine setting.
Shot on Arri Alexa.

## Settings
- aspect_ratio: 21:9
- resolution: 2k

## References
- #hero: hero.png | the tall hero in a red jacket
- #Sidekick: "sidekick.png"
- #dog: dog.png | a husky

<!-- - #ignored: ignored.png -->

# Prompt: First Scene
#hero and #sidekick on the summit. #hero laughs.

# Prompt: Only the Sidekick
aspect_ratio: 4:5
#sidekick alone in the snow, channel #1 on the radio, mail to a#b.
"""


class SceneTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        for name in ("hero.png", "sidekick.png"):
            (self.dir / name).write_bytes(b"png")
        self.source = self.dir / "scene.md"

    def tearDown(self):
        self._tmp.cleanup()

    def parse(self, text=SCENE):
        return SceneParser().parse(text, self.source)


class SceneParserTest(SceneTestCase):
    def test_reads_header(self):
        scene = self.parse()
        self.assertEqual(scene.name, "Alps Test")
        self.assertEqual(scene.style, "Photo-realistic Alpine setting.\nShot on Arri Alexa.")
        self.assertEqual(scene.settings.aspect_ratio, AspectRatio.ULTRAWIDE_21_9)
        self.assertEqual(scene.settings.resolution, Resolution.R2K)
        self.assertEqual([r.alias for r in scene.references], ["hero", "sidekick", "dog"])
        self.assertEqual(scene.references[0].path, self.dir / "hero.png")
        self.assertEqual(scene.references[0].description, "the tall hero in a red jacket")
        self.assertEqual(scene.references[1].path, self.dir / "sidekick.png")
        self.assertEqual(scene.references[1].label, "sidekick")

    def test_reads_prompts_with_overrides(self):
        first, second = self.parse().prompts
        self.assertEqual(first.title, "First Scene")
        self.assertIsNone(first.settings.aspect_ratio)
        self.assertTrue(second.text.startswith("#sidekick alone"))
        self.assertEqual(second.settings.aspect_ratio, AspectRatio.PORTRAIT_4_5)

    def test_rejects_duplicate_alias(self):
        with self.assertRaisesRegex(SceneFormatError, "defined twice"):
            self.parse("## References\n- #a: x.png\n- #A: y.png\n# Prompt: p\n#a\n")

    def test_rejects_malformed_reference_line(self):
        with self.assertRaisesRegex(SceneFormatError, ":2: expected"):
            self.parse("## References\nman.jpg\n# Prompt: p\nText\n")

    def test_rejects_file_without_prompts(self):
        with self.assertRaises(SceneFormatError):
            self.parse("# Scene: empty\n## Style\nanything\n")

    def test_reports_invalid_value_with_line_number(self):
        with self.assertRaisesRegex(SceneFormatError, r"scene.md:3: invalid value '7:3'"):
            self.parse("## Settings\n\n- aspect_ratio: 7:3\n# Prompt: a\nText\n")

    def test_rejects_invalid_variants(self):
        for value in ("0", "two", "9"):
            with self.subTest(value=value), self.assertRaisesRegex(SceneFormatError, "variants"):
                self.parse(f"## Settings\nvariants: {value}\n# Prompt: a\nText\n")

    def test_rejects_prompt_without_text(self):
        with self.assertRaises(SceneFormatError):
            self.parse("# Prompt: empty\n\n# Prompt: b\nText\n")


class ScenePlannerTest(SceneTestCase):
    def test_image_model_global_and_prompt_override(self):
        scene = self.parse(
            "## Settings\nmodel: nano-banana-2\naspect_ratio: 16:9\n"
            "# Prompt: Banana 2\nA\n"
            "# Prompt: Pro\nmodel: nano-banana-pro\nB\n"
        )
        plan = ScenePlanner().plan(scene, Path("out"))
        self.assertTrue(plan.is_valid)
        self.assertEqual([item.job.model for item in plan.items], ["nano-banana-2", "nano-banana-pro"])
        self.assertEqual([item.job.to_request(()).model for item in plan.items], ["nano-banana-2", "nano-banana-pro"])
        report = DryRunReport(show_json=True).render(plan)
        self.assertIn('"model": "nano-banana-2"', report)
        self.assertIn("approx. 26 credits", report)
        self.assertNotIn("No rate on file for other image models", report)
        banana_only = self.parse("## Settings\nmodel: nano-banana-2\n# Prompt: A\nText\n")
        report = DryRunReport().render(ScenePlanner().plan(banana_only, Path("out")))
        self.assertIn("Estimated image cost: approx. 8 credits", report)
        self.assertNotIn("No costs to estimate", report)

    def test_image_model_default_and_invalid_model(self):
        default = ScenePlanner().plan(self.parse("# Prompt: A\nText\n"), Path("out"))
        self.assertEqual(default.items[0].job.model, "nano-banana-pro")
        invalid = ScenePlanner().plan(
            self.parse("## Settings\nmodel: typo\n# Prompt: A\nText\n"), Path("out")
        )
        self.assertFalse(invalid.is_valid)
        self.assertIn("invalid image model", invalid.problems[0].message)

    def test_banana_2_reference_limits(self):
        for i in range(11):
            (self.dir / f"ref{i}.png").write_bytes(b"png")
        refs = "".join(f"- #ref{i}: ref{i}.png\n" for i in range(11))
        for model, count, valid in (
            ("nano-banana-pro", 8, True),
            ("nano-banana-pro", 9, False),
            ("nano-banana-2", 9, True),
            ("nano-banana-2", 10, True),
            ("nano-banana-2", 11, False),
        ):
            with self.subTest(model=model, count=count):
                prompt = " ".join(f"#ref{i}" for i in range(count))
                scene = self.parse(f"## Settings\nmodel: {model}\n## References\n{refs}# Prompt: A\n{prompt}\n")
                plan = ScenePlanner().plan(scene, Path("out"))
                self.assertEqual(plan.is_valid, valid)
                if valid:
                    self.assertEqual(len(plan.items[0].job.to_request(tuple(f"https://x/{i}.png" for i in range(count))).input.image_urls), count)
                else:
                    self.assertIn("reference images", plan.problems[0].message)

    def test_banana_2_extra_aspect_ratios(self):
        for ratio in ("1:4", "4:1", "1:8", "8:1"):
            for model in ("nano-banana-2", "nano-banana-pro"):
                with self.subTest(ratio=ratio, model=model):
                    scene = self.parse(f"## Settings\nmodel: {model}\naspect_ratio: {ratio}\n# Prompt: A\nText\n")
                    plan = ScenePlanner().plan(scene, Path("out"))
                    self.assertEqual(plan.is_valid, model == "nano-banana-2")
                    if plan.is_valid:
                        self.assertEqual(plan.items[0].job.to_request(()).input.aspect_ratio.value, ratio)

    def test_plans_video_prompt_with_reference_image(self):
        scene = self.parse(
            """# Scene: Video Test

## Settings
media_type: video
model: veo3_lite
duration: 8
aspect_ratio: 16:9

## References
- #hero: hero.png | the hero

# Prompt: Walk
#hero walks through the snow.
"""
        )
        item = ScenePlanner().plan(scene, Path("out")).items[0]

        self.assertEqual(item.media_type, "video")
        self.assertEqual(item.video_model, VeoModel.LITE)
        self.assertEqual(item.video_duration, 8)
        request = item.to_video_request(("https://example.test/hero.png",))
        self.assertEqual(request.input.generation_type, VeoGenerationType.REFERENCE_2_VIDEO)
        self.assertEqual(request.input.image_urls, ("https://example.test/hero.png",))

    def test_first_frame_uses_start_image_instead_of_references(self):
        for name in ("start.png",):
            (self.dir / name).write_bytes(b"png")
        text = """# Scene: Frame

## Settings
media_type: video
model: google/gemini-omni-flash-1-2
duration: 8
aspect_ratio: 16:9

## References
- #hero: hero.png | the hero
- #start: start.png | start image

# Prompt: Walk
first_frame: #start
#start
#hero walks away.
"""
        item = ScenePlanner().plan(self.parse(text), Path("out")).items[0]

        self.assertEqual([r.reference.alias for r in item.references], ["start"])
        self.assertEqual(item.job.reference_images, (self.dir / "start.png",))
        self.assertNotIn("reference image", item.job.prompt)
        self.assertNotIn("#", item.job.prompt)
        self.assertIn("The hero walks away.", item.job.prompt)
        omni = item.to_video_request(("https://x/start.png",)).input
        self.assertEqual(omni.first_frame_url, "https://x/start.png")
        self.assertEqual(omni.image_urls, ())

        veo_text = text.replace("google/gemini-omni-flash-1-2", "veo3").replace("duration: 8", "duration: 6")
        veo_item = ScenePlanner().plan(self.parse(veo_text), Path("out")).items[0]
        veo = veo_item.to_video_request(("https://x/start.png",)).input
        self.assertEqual(veo.generation_type, VeoGenerationType.FIRST_AND_LAST_FRAMES_2_VIDEO)
        self.assertEqual(veo.image_urls, ("https://x/start.png",))

    def test_last_frame_for_all_video_models(self):
        from genimage.models.video_request import GROK_VIDEO_MODEL, MINIMAX_H3_IMAGE_MODEL, MINIMAX_H3_MODEL

        for name in ("start.png", "end.png"):
            (self.dir / name).write_bytes(b"png")
        template = """# Scene: Frame

## Settings
media_type: video
model: {model}
{extra}
## References
- #hero: hero.png | the hero
- #start: start.png | start image
- #end: end.png | end image

# Prompt: Walk
{frames}
#hero walks from #start to #end.
"""
        both = "first_frame: #start\nlast_frame: #end"
        urls = ("https://x/start.png", "https://x/end.png")

        def plan(model, frames=both, extra=""):
            return ScenePlanner().plan(self.parse(template.format(model=model, frames=frames, extra=extra)), Path("out"))

        veo = plan("veo3", extra="duration: 6\naspect_ratio: 16:9\n")
        self.assertTrue(veo.is_valid, veo.problems)
        item = veo.items[0]
        self.assertEqual([r.reference.alias for r in item.references], ["start", "end"])
        self.assertEqual(item.job.reference_images, (self.dir / "start.png", self.dir / "end.png"))
        veo_input = item.to_video_request(urls).input
        self.assertEqual(veo_input.generation_type, VeoGenerationType.FIRST_AND_LAST_FRAMES_2_VIDEO)
        self.assertEqual(veo_input.image_urls, urls)
        self.assertIn("last frame", DryRunReport().render(veo))

        gemini = plan("google/gemini-omni-flash-1-2", extra="duration: 8\naspect_ratio: 16:9\n")
        self.assertTrue(gemini.is_valid, gemini.problems)
        omni = gemini.items[0].to_video_request(urls).input
        self.assertEqual((omni.first_frame_url, omni.last_frame_url), urls)
        self.assertEqual(omni.image_urls, ())
        self.assertFalse(plan("google/gemini-omni-flash-1-2", extra="duration: 12\naspect_ratio: 16:9\n").is_valid)

        grok = plan(GROK_VIDEO_MODEL)
        self.assertTrue(grok.is_valid, grok.problems)
        grok_input = grok.items[0].to_video_request(urls).input
        self.assertEqual((grok_input.first_frame_url, grok_input.last_frame_url), urls)
        self.assertEqual(grok_input.image_urls, ())

        minimax = plan(MINIMAX_H3_MODEL, frames="last_frame: #end")
        self.assertTrue(minimax.is_valid, minimax.problems)
        request = minimax.items[0].to_video_request(("https://x/end.png",))
        self.assertEqual(request.model, MINIMAX_H3_IMAGE_MODEL)
        self.assertEqual(request.input.last_frame_url, "https://x/end.png")
        self.assertIsNone(request.input.first_frame_url)

        for model in ("veo3", "google/gemini-omni-flash-1-2", GROK_VIDEO_MODEL):
            with self.subTest(model=model):
                self.assertFalse(plan(model, frames="last_frame: #end", extra="aspect_ratio: 16:9\n").is_valid)

    def test_parses_last_frame_setting(self):
        text = "# Scene: F\n\n## Settings\nlast frame: #end\n\n# Prompt: X\nLast_Frame: #hero\nText\n"
        scene = self.parse(text)
        self.assertEqual(scene.settings.last_frame, "end")
        self.assertEqual(scene.prompts[0].settings.last_frame, "hero")

    def test_first_frame_requires_video_and_known_alias(self):
        base = "# Scene: F\n\n## References\n- #hero: hero.png\n\n# Prompt: X\nfirst_frame: #{alias}\n#hero\n"
        plan = ScenePlanner().plan(self.parse(base.format(alias="hero")), Path("out"))
        self.assertIn("only allowed with media_type: video", plan.problems[0].message)
        video = base.replace("# Prompt", "## Settings\nmedia_type: video\naspect_ratio: 16:9\n\n# Prompt", 1).format(alias="nope")
        plan = ScenePlanner().plan(self.parse(video), Path("out"))
        self.assertIn("unknown reference", plan.problems[0].message)

    def test_prefixes_style_and_rewrites_aliases(self):
        plan = ScenePlanner().plan(self.parse(), Path("out"))

        self.assertTrue(plan.is_valid)
        self.assertEqual(plan.output_dir, Path("out/alps-test"))
        first, second = plan.items
        self.assertEqual(
            first.job.prompt,
            "Photo-realistic Alpine setting.\nShot on Arri Alexa.\n\n"
            "The tall hero in a red jacket (reference image 1) and sidekick (reference image 2) "
            "on the summit. The tall hero in a red jacket laughs.",
        )
        self.assertEqual(first.job.reference_images, (self.dir / "hero.png", self.dir / "sidekick.png"))
        self.assertEqual(first.job.aspect_ratio, AspectRatio.ULTRAWIDE_21_9)
        self.assertEqual(second.job.resolution, Resolution.R2K)
        self.assertEqual(second.output_stem, "02_only-the-sidekick")
        self.assertEqual(len(plan.unique_references), 2)

    def test_renumbers_per_prompt_and_sends_only_used_images(self):
        second = ScenePlanner().plan(self.parse(), Path("out")).items[1]

        self.assertEqual(second.job.reference_images, (self.dir / "sidekick.png",))
        self.assertEqual([(r.reference.alias, r.position) for r in second.references], [("sidekick", 1)])
        # "#1" and "a#b" are not aliases and stay unchanged.
        self.assertIn("Sidekick (reference image 1) alone in the snow, channel #1 on the radio, mail to a#b.", second.job.prompt)

    def test_variants_default_to_one_and_can_be_overridden(self):
        scene = self.parse(SCENE.replace("- resolution: 2k", "- resolution: 2k\n- variants: 2") + "\n# Prompt: Three\nvariants: 3\n#hero\n")
        plan = ScenePlanner().plan(scene, Path("out"))

        self.assertEqual([i.variants for i in plan.items], [2, 2, 3])
        self.assertEqual(plan.items[0].output_stems, ("01_first-scene_v1", "01_first-scene_v2"))
        self.assertEqual(plan.task_count, 7)
        self.assertEqual(ScenePlanner().plan(self.parse(), Path("out")).items[0].output_stems, ("01_first-scene",))

    def test_dry_run_estimates_credits_for_all_variants(self):
        scene = self.parse(SCENE.replace("- resolution: 2k", "- resolution: 1k\n- variants: 2"))
        report = DryRunReport().render(ScenePlanner().plan(scene, Path("out")))
        self.assertIn("4 createTask call(s) for 2 prompt(s)", report)
        self.assertIn("approx. 72 credits", report)
        self.assertIn("01_first-scene_v1.png, 01_first-scene_v2.png", report)

    def test_unknown_alias_is_a_problem(self):
        plan = ScenePlanner().plan(self.parse(SCENE + "\n# Prompt: Three\n#hero meets #cat\n"), Path("out"))
        self.assertEqual([p.index for p in plan.problems], [3])
        self.assertIn("#cat", plan.problems[0].message)

    def test_alias_in_style_applies_to_every_prompt(self):
        plan = ScenePlanner().plan(
            self.parse("## Style\nAlways show #hero.\n## References\n- #hero: hero.png\n# Prompt: a\nWide shot.\n"),
            Path("out"),
        )
        self.assertEqual(plan.items[0].job.reference_images, (self.dir / "hero.png",))

    def test_warns_about_unused_reference(self):
        plan = ScenePlanner().plan(self.parse(), Path("out"))
        self.assertEqual(len(plan.warnings), 1)
        self.assertIn("#dog", plan.warnings[0])

    def test_collects_missing_reference_as_problem(self):
        (self.dir / "sidekick.png").unlink()
        plan = ScenePlanner().plan(self.parse(), Path("out"))

        self.assertFalse(plan.is_valid)
        self.assertEqual([p.index for p in plan.problems], [1, 2])
        self.assertIn("sidekick.png", plan.problems[0].message)

    def test_dry_run_report_shows_mapping_and_placeholders(self):
        report = DryRunReport(show_json=True).render(ScenePlanner().plan(self.parse(), Path("out")))
        self.assertIn('"upload://hero.png"', report)
        self.assertIn("#sidekick → reference image 2 (sidekick.png)", report)
        self.assertIn("#sidekick → reference image 1 (sidekick.png)", report)
        self.assertIn("Reference #dog (dog.png) is not used in any prompt", report)
        self.assertIn("nothing sent", report)


if __name__ == "__main__":
    unittest.main()
