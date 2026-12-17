"""CLI smoke without the network."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from tests.support import EPOCH, omm

from passplan.cli import main
from passplan.orbit.elements import parse_elements
from passplan.orbit.propagate import propagate

ROOT = Path(__file__).resolve().parents[1]


def test_find_export_explain_and_dry_run(tmp_path: Path, capsys):
    elements = parse_elements(json.dumps([omm()]))
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    aoi = tmp_path / "field.geojson"
    aoi.write_text(
        json.dumps({"type": "Point", "coordinates": [state.lon_deg, state.lat_deg]}),
        encoding="utf-8",
    )
    elements_path = tmp_path / "elements.json"
    elements_path.write_text(json.dumps([omm()]), encoding="utf-8")
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "example-optical.yaml").write_text(
        """
id: example-optical
name: Example optical
operator: example
sensor: optical
licence: Synthetic.
licence_url: https://parsariahi.com
source_url: https://parsariahi.com
source_note: Synthetic.
revisit_note: Synthetic.
modality_note: Synthetic.
name_prefixes: []
access:
  model: nadir_swath
  swath_km: 290
  reference_altitude_km: 630
satellites:
  - name: EXAMPLE-OPTICAL
    norad_id: 99001
    status: catalogued
""",
        encoding="utf-8",
    )
    plan_path = tmp_path / "plan.json"
    start = (moment - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (moment + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert (
        main(
            [
                "find",
                "--aoi",
                str(aoi),
                "--from",
                start,
                "--to",
                end,
                "--elements",
                str(elements_path),
                "--catalog",
                str(catalog),
                "--min-sun",
                "-90",
                "--step",
                "20",
                "--format",
                "json",
                "-o",
                str(plan_path),
            ]
        )
        == 0
    )
    document = json.loads(plan_path.read_text(encoding="utf-8"))
    assert document["opportunities"]
    capsys.readouterr()
    geojson_path = tmp_path / "out.geojson"
    assert main(["export", "--input", str(plan_path), "--format", "geojson", "-o", str(geojson_path)]) == 0
    assert json.loads(geojson_path.read_text(encoding="utf-8"))["type"] == "FeatureCollection"
    assert main(["explain", "--input", str(plan_path)]) == 0
    explained = capsys.readouterr().out
    assert "Score" in explained
    assert main(["fetch-elements", "--norad", "62261", "--dry-run"]) == 0
    assert "CATNR=62261" in capsys.readouterr().out
    assert main(["fetch-elements", "--norad", "62261,40697", "--dry-run"]) == 0
    urls = capsys.readouterr().out
    assert "CATNR=62261&FORMAT=json" in urls
    assert "CATNR=40697&FORMAT=json" in urls
    assert "62261,40697" not in urls
    assert (
        main(
            [
                "find",
                "--aoi",
                "missing.geojson",
                "--from",
                "2026-06-01",
                "--to",
                "2026-06-02",
                "--elements",
                "no-such.json",
            ]
        )
        == 2
    )
    assert "could not read" in capsys.readouterr().err
    assert (
        main(
            [
                "find",
                "--aoi",
                str(ROOT / "examples" / "field.geojson"),
                "--from",
                "not-a-time",
                "--to",
                "2026-06-02",
                "--elements",
                str(ROOT / "examples" / "elements.json"),
                "--catalog",
                str(ROOT / "examples" / "catalog"),
            ]
        )
        == 2
    )
    assert "timestamp" in capsys.readouterr().err
    assert main(["catalog", "list"]) == 0
    assert "sentinel-2" in capsys.readouterr().out
    with pytest.raises(SystemExit) as caught:
        main(["find"])
    assert caught.value.code == 2
