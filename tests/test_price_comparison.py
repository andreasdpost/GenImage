from pathlib import Path

from genimage.cli import main
from genimage.scene import SceneParser
from genimage.services import PriceComparison

SCENE = """## Settings
media_type: video
duration: 8
aspect_ratio: 16:9

# Prompt: One

A dog runs.
"""


def _scene(tmp_path: Path):
    path = tmp_path / "scene.md"
    path.write_text(SCENE, encoding="utf-8")
    return path, SceneParser().parse_file(path)


def test_compare_sorts_by_price_and_marks_impossible(tmp_path: Path) -> None:
    _, scene = _scene(tmp_path)
    media, rows = PriceComparison().compare(scene, tmp_path / "out")
    assert media == "video"
    priced = [r for r in rows if r.credits is not None]
    assert [r.credits for r in priced] == sorted(r.credits for r in priced)
    assert priced[0].model == "veo3_lite"
    grok = [r for r in rows if r.model.startswith("grok")]
    assert grok and all(r.credits is None and "not possible" in r.note for r in grok)


def test_cli_compare_prices(tmp_path: Path, capsys) -> None:
    path, _ = _scene(tmp_path)
    assert main([str(path), "--compare-prices", "--out", str(tmp_path / "out")]) == 0
    assert "Price comparison" in capsys.readouterr().out


