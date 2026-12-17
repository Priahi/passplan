"""Score terms stay inside 0–1 and follow the sensor rules."""

from datetime import UTC, datetime

from passplan.models import AccessModel, AccessSpec, Sample, Sensor
from passplan.scoring.score import score_sample


def _sample(**overrides) -> Sample:
    base = dict(
        when=datetime(2026, 6, 1, tzinfo=UTC),
        lat_deg=0.0,
        lon_deg=0.0,
        alt_km=600.0,
        heading_deg=0.0,
        elevation_deg=60.0,
        azimuth_deg=10.0,
        off_nadir_deg=5.0,
        incidence_deg=30.0,
        roll_deg=5.0,
        squint_deg=0.0,
        range_km=700.0,
        cross_track_km=40.0,
        along_track_km=0.0,
        sun_elevation_deg=40.0,
    )
    base.update(overrides)
    return Sample(**base)


def test_optical_score_falls_as_off_nadir_grows():
    access = AccessSpec(model=AccessModel.NADIR_SWATH, swath_km=290, reference_altitude_km=786)
    near, _terms = score_sample(
        _sample(off_nadir_deg=1.0),
        Sensor.OPTICAL,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5.0,
        cloud_probability=None,
    )
    far, _terms = score_sample(
        _sample(off_nadir_deg=10.0),
        Sensor.OPTICAL,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5.0,
        cloud_probability=None,
    )
    assert 0.0 <= far < near <= 1.0


def test_cloud_lowers_the_score_and_unknown_cloud_is_omitted():
    access = AccessSpec(model=AccessModel.STEERED, scene_km=5.5, max_off_nadir_deg=45)
    clear, clear_terms = score_sample(
        _sample(),
        Sensor.OPTICAL,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5.0,
        cloud_probability=0.0,
    )
    cloudy, cloudy_terms = score_sample(
        _sample(),
        Sensor.OPTICAL,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5.0,
        cloud_probability=0.9,
    )
    unknown, unknown_terms = score_sample(
        _sample(),
        Sensor.OPTICAL,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5.0,
        cloud_probability=None,
    )
    assert cloudy < clear
    assert all(0.0 <= term.value <= 1.0 for term in cloudy_terms)
    assert "cloud" not in {term.name for term in unknown_terms}
    assert unknown != cloudy


def test_sar_prefers_the_performant_incidence_band():
    access = AccessSpec(
        model=AccessModel.STEERED,
        scene_km=5,
        incidence_min_deg=5,
        incidence_max_deg=45,
        incidence_prefer_min_deg=20,
        incidence_prefer_max_deg=40,
    )
    mid, _terms = score_sample(
        _sample(incidence_deg=30),
        Sensor.SAR,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5,
        cloud_probability=None,
    )
    edge, terms = score_sample(
        _sample(incidence_deg=5),
        Sensor.SAR,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5,
        cloud_probability=None,
    )
    assert mid == 1.0
    assert edge == 0.0
    assert terms[0].name == "incidence"
    assert "off_nadir" not in {term.name for term in terms}


def test_rf_score_follows_elevation():
    access = AccessSpec(model=AccessModel.ABOVE_HORIZON)
    low, _terms = score_sample(
        _sample(elevation_deg=10),
        Sensor.RF,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5,
        cloud_probability=None,
    )
    high, _terms = score_sample(
        _sample(elevation_deg=80),
        Sensor.RF,
        access,
        user_max_off_nadir_deg=None,
        min_sun_elevation_deg=5,
        cloud_probability=None,
    )
    assert high > low
