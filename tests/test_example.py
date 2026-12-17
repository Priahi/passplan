"""The committed offline example keeps producing the README passes."""

import json
from pathlib import Path

from passplan import find_opportunities, load_catalog, load_cloud_file
from passplan.util import parse_time

ROOT = Path(__file__).resolve().parents[1]


def test_readme_example_lists_optical_sar_and_rf():
    catalog = load_catalog(str(ROOT / "examples" / "catalog"))
    weather = load_cloud_file(ROOT / "examples" / "clouds.json")
    result = find_opportunities(
        (ROOT / "examples" / "field.geojson").read_text(encoding="utf-8"),
        parse_time("2026-06-01T00:00:00Z"),
        parse_time("2026-06-01T06:00:00Z"),
        (ROOT / "examples" / "elements.json").read_text(encoding="utf-8"),
        catalog,
        weather=weather,
        step_seconds=15,
    )
    by_sensor = {item.sensor: item for item in result.opportunities}
    assert set(by_sensor) == {"optical", "sar", "rf"}
    assert by_sensor["optical"].off_nadir_deg < 1.0
    assert by_sensor["optical"].sun_elevation_deg > 30.0
    assert 20.0 <= by_sensor["sar"].incidence_deg <= 40.0
    assert by_sensor["rf"].elevation_deg > 80.0
    assert result.attribution
    assert result.notes == ()
    # The table in the README is generated from this plan. Keep the ids stable.
    assert {item.id for item in result.opportunities} == {
        "99001-20260601T005000Z",
        "99002-20260601T004951Z",
        "99003-20260601T005000Z",
    }
    json.dumps(result.to_dict())
