"""Command line: run a scene Markdown file as a batch.

    genimage-scene scene.md --dry-run          # preview only, no API key needed
    genimage-scene scene.md --dry-run --json   # also show the request bodies
    genimage-scene scene.md --dry-run --txt    # only the final prompts
    genimage-scene scene.md --compare-prices   # compare the scene's cost per model
    genimage-scene scene.md                    # run for real (KIE_API_KEY)
    genimage-scene scene.md --skip-existing    # only generate missing files
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from .config import KieConfig
from .errors import KieError
from .factory import KieClientFactory
from .pricing import credits_to_usd
from .scene import SceneParser, ScenePlanner
from .services import DryRunReport, PriceComparison


def main(argv: list[str] | None = None) -> int:
    # When redirected (> file), Python would otherwise use the ANSI code page (cp1252).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="genimage-scene", description="Generate a scene (Markdown) as a batch")
    parser.add_argument("scene", type=Path, help="Markdown file with '# Prompt:' blocks")
    parser.add_argument("--out", type=Path, default=Path("output"), help="output root folder")
    parser.add_argument("--dry-run", action="store_true", help="send nothing, only show the plan")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="show the request bodies in the dry run")
    output.add_argument("--txt", action="store_true", help="show only the final prompts in the dry run")
    parser.add_argument(
        "--compare-prices",
        action="store_true",
        help="send nothing; compare the scene's cost across all models with known pricing",
    )
    existing = parser.add_mutually_exclusive_group()
    existing.add_argument(
        "--skip-existing",
        action="store_true",
        help="skip existing image or video files (resume)",
    )
    existing.add_argument("--force", action="store_true", help="overwrite existing image or video files")
    parser.add_argument(
        "--media",
        choices=("image", "video"),
        help="override the media type; if omitted, read from ## Settings",
    )
    args = parser.parse_args(argv)
    if args.txt and not args.dry_run:
        parser.error("--txt requires --dry-run")

    try:
        scene = SceneParser().parse_file(args.scene)
        if args.media:
            scene = replace(scene, settings=replace(scene.settings, media_type=args.media))
        if args.compare_prices:
            print(PriceComparison().render(scene, args.out))
            return 0
        plan = ScenePlanner().plan(scene, args.out)
        if args.txt:
            if not plan.is_valid:
                for problem in plan.problems:
                    print(f"Error [{problem.index:02d}] {problem.title}: {problem.message}", file=sys.stderr)
                return 1
            print("\n\n".join(f"# Prompt: {item.title}\n\n{item.job.prompt}" for item in plan.items))
            return 0
        if args.dry_run or not plan.is_valid:
            print(DryRunReport(show_json=args.json).render(plan))
            return 0 if plan.is_valid else 1

        media_types = {item.media_type for item in plan.items}
        if len(media_types) != 1:
            raise KieError("A scene must not contain both image and video prompts")
        factory = KieClientFactory(KieConfig.from_env())
        runner = factory.video_batch_runner() if "video" in media_types else factory.batch_runner()
        existing = "overwrite" if args.force else "skip" if args.skip_existing else "suffix"
        results = runner.run(plan, existing=existing)
    except (KieError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    failed = [r for r in results if not r.succeeded]
    done = [r for r in results if r.succeeded and not r.skipped]
    credits = sum(r.credits for r in results)
    print(
        f"\nDone: {len(done)} generated, {sum(r.skipped for r in results)} skipped, "
        f"{len(failed)} failed, {credits:g} credits (approx. ${credits_to_usd(credits):.2f})."
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
