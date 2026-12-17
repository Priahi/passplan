"""AOI centroids and offline cloud series."""

import json

import pytest

from passplan.geometry.aoi import load_aois
from passplan.models import PassplanError
from passplan.util import parse_time
from passplan.weather.clouds import interpolate, load_cloud_file, parse_cloud_document


def test_polygon_centroid_is_the_middle_of_a_square():
    geojson = {
        "type": "Polygon",
        "coordinates": [[[0.0, 0.0], [0.02, 0.0], [0.02, 0.02], [0.0, 0.02], [0.0, 0.0]]],
    }
    targets = load_aois(geojson)
    assert len(targets) == 1
    assert abs(targets[0].lat - 0.01) < 1e-4
    assert abs(targets[0].lon - 0.01) < 1e-4


def test_feature_collection_keeps_each_feature():
    payload = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [10.0, 20.0]}},
            {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [-10.0, -20.0]}},
        ],
    }
    targets = load_aois(payload)
    assert [target.lat for target in targets] == [20.0, -20.0]
    assert [target.index for target in targets] == [0, 1]


def test_bad_coordinate_is_rejected():
    with pytest.raises(PassplanError):
        load_aois({"type": "Point", "coordinates": [200.0, 0.0]})


def test_open_meteo_body_interpolates_and_does_not_extrapolate(tmp_path):
    payload = {
        "hourly": {
            "time": ["2026-06-01T00:00", "2026-06-01T02:00"],
            "cloud_cover": [0, 100],
        }
    }
    samples, attribution = parse_cloud_document(payload)
    assert attribution is not None
    assert "Open-Meteo" in attribution
    midway = parse_time("2026-06-01T01:00:00Z")
    assert interpolate(samples, midway) == pytest.approx(0.5)
    assert interpolate(samples, parse_time("2026-06-02T00:00:00Z")) is None
    path = tmp_path / "clouds.json"
    path.write_text(
        json.dumps(
            {
                "attribution": "fixture",
                "samples": [
                    {"time": "2026-06-01T00:00:00Z", "cloud_cover_percent": 20},
                    {"time": "2026-06-01T06:00:00Z", "cloud_cover_percent": 40},
                ],
            }
        ),
        encoding="utf-8",
    )
    provider = load_cloud_file(path)
    assert provider.probability(parse_time("2026-06-01T03:00:00Z"), 0.0, 0.0) == pytest.approx(0.3)
    assert provider.attribution() == "fixture"
