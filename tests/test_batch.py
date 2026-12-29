import tempfile
import unittest
from pathlib import Path

from genimage.errors import KieApiError
from genimage.models import AspectRatio, CreatedTask, TaskDetail, TaskState, UploadedFile
from genimage.scene import SceneParser, ScenePlanner
from genimage.services import (
    BatchRunner,
    ReferenceUploader,
    SlidingWindowRateLimiter,
    TaskPoller,
    TaskSubmitter,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class RateLimiterTest(unittest.TestCase):
    def test_blocks_when_window_is_full(self):
        clock = FakeClock()
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10, clock=clock, sleep=clock.sleep)
        for _ in range(3):
            limiter.acquire()
        self.assertEqual(clock.sleeps, [10])


class FakeJobs:
    def __init__(self, fail_titles=(), rate_limited_calls=0):
        self.requests = []
        self._fail_titles = fail_titles
        self._rate_limited = rate_limited_calls

    def create_task(self, request):
        if self._rate_limited:
            self._rate_limited -= 1
            raise KieApiError(429, "rate limited")
        self.requests.append(request)
        return CreatedTask(f"t{len(self.requests)}")

    def get_task(self, task_id):
        if any(t in self.requests[int(task_id[1:]) - 1].input.prompt for t in self._fail_titles):
            return TaskDetail(task_id, "m", TaskState.FAIL, fail_code="501", fail_message="nope")
        return TaskDetail(task_id, "m", TaskState.SUCCESS, result_urls=(f"https://x/{task_id}.png",), credits_consumed=18)


class FakeUploadClient:
    def __init__(self):
        self.uploads = []

    def upload_file(self, path):
        self.uploads.append(path)
        return UploadedFile(path.name, "", f"https://tmp/{path.name}", 1, "image/png")


class FakeDownloader:
    def download(self, url, target_dir, file_stem):
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{file_stem}.png"
        target.write_bytes(b"img")
        return target


class TaskSubmitterTest(unittest.TestCase):
    def test_retries_on_429(self):
        clock = FakeClock()
        jobs = FakeJobs(rate_limited_calls=2)
        submitter = TaskSubmitter(jobs, SlidingWindowRateLimiter(clock=clock, sleep=clock.sleep), sleep=clock.sleep)
        self.assertEqual(submitter.submit(object()).task_id, "t1")
        self.assertEqual(clock.sleeps, [10, 20])

    def test_gives_up_after_max_retries(self):
        clock = FakeClock()
        submitter = TaskSubmitter(
            FakeJobs(rate_limited_calls=9), SlidingWindowRateLimiter(clock=clock, sleep=clock.sleep),
            max_retries=1, sleep=clock.sleep,
        )
        with self.assertRaises(KieApiError):
            submitter.submit(object())


class BatchRunnerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        (self.dir / "hero.png").write_bytes(b"png")
        (self.dir / "villain.png").write_bytes(b"png")
        scene = SceneParser().parse(
            "## Style\nCinematic.\n## References\n- #hero: hero.png\n- #villain: villain.png\n"
            "# Prompt: One\nA #hero #villain\n# Prompt: Two\nB broken #villain\n"
            "# Prompt: Three\naspect_ratio: 16:9\nC #hero\n",
            self.dir / "s.md",
        )
        self.plan = ScenePlanner().plan(scene, self.dir / "out")

    def tearDown(self):
        self._tmp.cleanup()

    def runner(self, jobs, upload_client):
        clock = FakeClock()
        return BatchRunner(
            ReferenceUploader(upload_client),
            TaskSubmitter(jobs, SlidingWindowRateLimiter(clock=clock, sleep=clock.sleep)),
            TaskPoller(jobs, sleep=lambda _: None),
            FakeDownloader(),
            log=lambda _: None,
        )

    def test_runs_all_prompts_and_isolates_failures(self):
        jobs, uploads = FakeJobs(fail_titles=("broken",)), FakeUploadClient()
        results = self.runner(jobs, uploads).run(self.plan)

        self.assertEqual([r.succeeded for r in results], [True, False, True])
        self.assertEqual([f.name for f in results[0].files], ["01_one.png"])
        self.assertEqual(sum(r.credits for r in results), 36)
        # Two different references, each uploaded only once, order is preserved.
        self.assertEqual(len(uploads.uploads), 2)
        self.assertEqual(jobs.requests[0].input.image_urls, ("https://tmp/hero.png", "https://tmp/villain.png"))
        self.assertTrue(jobs.requests[0].input.prompt.startswith("Cinematic.\n\nA hero (reference image 1)"))
        self.assertEqual(jobs.requests[1].input.image_urls, ("https://tmp/villain.png",))
        self.assertEqual(jobs.requests[2].input.image_urls, ("https://tmp/hero.png",))
        self.assertEqual(jobs.requests[2].input.aspect_ratio, AspectRatio.LANDSCAPE_16_9)

    def test_submits_one_task_per_variant(self):
        scene = SceneParser().parse(
            "## Settings\nvariants: 2\n# Prompt: One\nA\n# Prompt: Two\nvariants: 1\nB\n", self.dir / "v.md"
        )
        plan = ScenePlanner().plan(scene, self.dir / "out")
        jobs = FakeJobs()
        results = self.runner(jobs, FakeUploadClient()).run(plan)

        self.assertEqual(len(jobs.requests), 3)
        self.assertEqual([r.output_stem for r in results], ["01_one_v1", "01_one_v2", "02_two"])
        self.assertEqual([f.name for r in results for f in r.files], ["01_one_v1.png", "01_one_v2.png", "02_two.png"])

    def test_submits_selected_image_model_with_references(self):
        scene = SceneParser().parse(
            "## Settings\nmodel: nano-banana-2\naspect_ratio: 16:9\noutput_format: jpg\n"
            "## References\n- #hero: hero.png\n# Prompt: One\n#hero\n",
            self.dir / "model.md",
        )
        plan = ScenePlanner().plan(scene, self.dir / "out")
        jobs = FakeJobs()
        self.runner(jobs, FakeUploadClient()).run(plan)
        self.assertEqual(jobs.requests[0].model, "nano-banana-2")
        self.assertEqual(jobs.requests[0].input.image_urls, ("https://tmp/hero.png",))

    def test_resumes_only_missing_variant(self):
        scene = SceneParser().parse("## Settings\nvariants: 3\n# Prompt: One\nA\n", self.dir / "v.md")
        plan = ScenePlanner().plan(scene, self.dir / "out")
        plan.output_dir.mkdir(parents=True)
        (plan.output_dir / "01_one_v1.png").write_bytes(b"old")
        (plan.output_dir / "01_one_v3.png").write_bytes(b"old")
        jobs = FakeJobs()
        results = self.runner(jobs, FakeUploadClient()).run(plan, existing="skip")

        self.assertEqual(len(jobs.requests), 1)
        self.assertEqual([r.skipped for r in results], [True, False, True])

    def test_skips_existing_images(self):
        out = self.dir / "out" / "s"
        out.mkdir(parents=True)
        (out / "01_one.png").write_bytes(b"old")
        jobs = FakeJobs()
        results = self.runner(jobs, FakeUploadClient()).run(self.plan, existing="skip")

        self.assertTrue(results[0].skipped)
        self.assertEqual(len(jobs.requests), 2)

    def test_existing_images_get_numbered_suffix_by_default(self):
        out = self.dir / "out" / "s"
        out.mkdir(parents=True)
        (out / "01_one.png").write_bytes(b"old")
        (out / "01_one-2.png").write_bytes(b"old")
        jobs = FakeJobs()
        results = self.runner(jobs, FakeUploadClient()).run(self.plan)

        self.assertEqual(len(jobs.requests), 3)
        self.assertFalse(results[0].skipped)
        self.assertEqual(results[0].output_stem, "01_one-3")
        self.assertEqual([f.name for f in results[0].files], ["01_one-3.png"])
        self.assertEqual(results[2].output_stem, "03_three")
        self.assertEqual((out / "01_one.png").read_bytes(), b"old")

    def test_overwrite_keeps_original_names(self):
        out = self.dir / "out" / "s"
        out.mkdir(parents=True)
        (out / "01_one.png").write_bytes(b"old")
        jobs = FakeJobs()
        results = self.runner(jobs, FakeUploadClient()).run(self.plan, existing="overwrite")

        self.assertEqual(len(jobs.requests), 3)
        self.assertEqual(results[0].output_stem, "01_one")


if __name__ == "__main__":
    unittest.main()
