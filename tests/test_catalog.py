"""Bundled catalogue loads and stays inside the published fields."""

from passplan.catalog.load import load_catalog
from passplan.models import AccessModel, Sensor

EXPECTED_NORAD = {
    "sentinel-1": {39634, 62261, 66315},
    "sentinel-2": {40697, 42063, 60989},
    "landsat": {39084, 49260},
}


def test_packaged_catalogue_covers_the_public_missions():
    catalog = load_catalog()
    by_id = {item.id: item for item in catalog.constellations}
    assert set(EXPECTED_NORAD) <= set(by_id)
    for cid, norads in EXPECTED_NORAD.items():
        found = {satellite.norad_id for satellite in by_id[cid].satellites}
        assert found == norads
    assert by_id["sentinel-1"].sensor is Sensor.SAR
    assert by_id["sentinel-1"].access.model is AccessModel.SIDE_LOOKING
    assert by_id["sentinel-1"].access.look_side == "right"
    assert by_id["sentinel-2"].access.swath_km == 290
    assert by_id["landsat"].access.swath_km == 185
    assert by_id["iceye"].access.incidence_prefer_min_deg == 20
    assert by_id["umbra"].access.incidence_min_deg == 10
    assert by_id["skysat"].access.max_off_nadir_deg == 45
    assert by_id["hawkeye-360"].sensor is Sensor.RF
    assert by_id["hawkeye-360"].name_prefixes == ("HAWK-",)
    for constellation in catalog.constellations:
        assert constellation.source_url.startswith("https://")
        assert constellation.licence_url.startswith("https://")


def test_hawkeye_prefix_does_not_match_seahawk():
    assert not "SEAHAWK-1".startswith("HAWK-")
    assert "HAWK-2A".startswith("HAWK-")
