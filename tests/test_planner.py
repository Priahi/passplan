"""Pass search against synthetic elements. No network."""

import json
from datetime import timedelta

from tests.support import (
    EPOCH,
    catalog,
    omm,
    optical_constellation,
    rf_constellation,
    sar_constellation,
    steered_sar_constellation,
)

from passplan.geometry.look import ground_range_km, observe, offset_ground
from passplan.models import AccessModel, Sensor
from passplan.orbit.elements import parse_elements
from passplan.orbit.propagate import propagate
from passplan.planner import find_opportunities
from passplan.weather.clouds import SeriesCloudProvider


def _elements(**kwargs):
    return parse_elements(json.dumps([omm(**kwargs)]))


def _point(lat: float, lon: float) -> dict:
    return {"type": "Point", "coordinates": [lon, lat]}


def test_optical_pass_over_the_subsatellite_point_is_near_nadir():
    elements = _elements()
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    assert state is not None
    result = find_opportunities(
        _point(state.lat_deg, state.lon_deg),
        moment - timedelta(minutes=20),
        moment + timedelta(minutes=20),
        elements,
        catalog(optical_constellation()),
        min_sun_elevation_deg=-90,
        step_seconds=20,
    )
    assert result.opportunities
    best = min(result.opportunities, key=lambda item: item.off_nadir_deg)
    assert best.off_nadir_deg < 1.0
    assert abs((best.tca - moment).total_seconds()) < 30
    assert best.sensor == "optical"
    assert best.footprint[0] == best.footprint[-1]
    assert 0.0 <= best.score <= 1.0


def test_same_inputs_produce_the_same_plan():
    elements = _elements()
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    kwargs = dict(
        aoi=_point(state.lat_deg, state.lon_deg),
        start=moment - timedelta(minutes=20),
        end=moment + timedelta(minutes=20),
        elements=elements,
        catalog=catalog(optical_constellation()),
        min_sun_elevation_deg=-90,
        step_seconds=20,
    )
    first = find_opportunities(**kwargs).to_dict()
    second = find_opportunities(**kwargs).to_dict()
    assert first == second


def test_sensor_filter_and_sun_gate():
    optical_elements = _elements(name="EXAMPLE-OPTICAL", norad=99001)
    radio_elements = _elements(name="EXAMPLE-RF", norad=99003)
    elements = optical_elements + radio_elements
    moment = EPOCH + timedelta(hours=1)
    state = propagate(optical_elements[0], moment)
    shared = dict(
        aoi=_point(state.lat_deg, state.lon_deg),
        start=moment - timedelta(minutes=20),
        end=moment + timedelta(minutes=20),
        elements=elements,
        catalog=catalog(optical_constellation(), rf_constellation()),
        step_seconds=20,
        min_sun_elevation_deg=-90,
    )
    optical = find_opportunities(**shared, sensors=["optical"])
    radio = find_opportunities(**shared, sensors=["rf"])
    dark_kwargs = dict(shared)
    dark_kwargs["min_sun_elevation_deg"] = 90
    dark = find_opportunities(**dark_kwargs, sensors=["optical"])
    assert {item.sensor for item in optical.opportunities} == {"optical"}
    assert {item.sensor for item in radio.opportunities} == {"rf"}
    assert dark.opportunities == ()


def test_low_inclination_misses_a_high_latitude_field():
    elements = _elements(inclination=8.0, name="LOW")
    result = find_opportunities(
        _point(70.0, 0.0),
        EPOCH,
        EPOCH + timedelta(hours=3),
        elements,
        catalog(optical_constellation()),
        min_sun_elevation_deg=-90,
        step_seconds=30,
    )
    assert result.opportunities == ()


def test_user_off_nadir_cap_rejects_a_side_look():
    elements = _elements()
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    lat, lon = offset_ground(state.lat_deg, state.lon_deg, state.heading_deg, 0.0, 80.0)
    result = find_opportunities(
        _point(lat, lon),
        moment - timedelta(minutes=15),
        moment + timedelta(minutes=15),
        elements,
        catalog(optical_constellation()),
        max_off_nadir_deg=0.2,
        min_sun_elevation_deg=-90,
        step_seconds=15,
    )
    assert result.opportunities == ()


def test_side_looking_sar_accepts_the_right_hand_swath_only():
    elements = _elements(name="EXAMPLE-SAR", norad=99002)
    moment = EPOCH + timedelta(minutes=40)
    state = propagate(elements[0], moment)
    assert state is not None
    distance = ground_range_km(36.0, state.alt_km)
    right_lat, right_lon = offset_ground(state.lat_deg, state.lon_deg, state.heading_deg, 0.0, distance)
    left_lat, left_lon = offset_ground(state.lat_deg, state.lon_deg, state.heading_deg, 0.0, -distance)
    window = dict(
        start=moment - timedelta(minutes=12),
        end=moment + timedelta(minutes=12),
        elements=elements,
        catalog=catalog(sar_constellation()),
        step_seconds=10,
        min_sun_elevation_deg=-90,
    )
    right = find_opportunities(_point(right_lat, right_lon), **window)
    left = find_opportunities(_point(left_lat, left_lon), **window)
    assert right.opportunities
    assert 29.1 <= right.opportunities[0].incidence_deg <= 46.0
    assert right.opportunities[0].look_side == "right"
    assert left.opportunities == ()


def test_steered_sar_scores_a_moderate_look_and_cloud_changes_rank():
    elements = _elements(name="EXAMPLE-STEERED-SAR", norad=99004)
    moment = EPOCH + timedelta(minutes=50)
    state = propagate(elements[0], moment)
    lat, lon = offset_ground(state.lat_deg, state.lon_deg, state.heading_deg, 0.0, 180.0)
    sample = observe(elements[0], moment, lat, lon)
    assert sample is not None
    assert sample.incidence_deg > 10.0
    base = dict(
        aoi=_point(lat, lon),
        start=moment - timedelta(minutes=8),
        end=moment + timedelta(minutes=8),
        elements=elements,
        catalog=catalog(steered_sar_constellation()),
        step_seconds=10,
        min_sun_elevation_deg=-90,
    )
    clear = find_opportunities(**base, weather=_constant_cloud(moment, 0.0))
    cloudy = find_opportunities(**base, weather=_constant_cloud(moment, 0.85))
    assert clear.opportunities
    assert cloudy.opportunities
    assert cloudy.opportunities[0].score < clear.opportunities[0].score
    assert clear.opportunities[0].sensor == "sar"


def test_retired_satellite_is_skipped_unless_requested():
    elements = _elements()
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    retired = optical_constellation()
    satellite = retired.satellites[0]
    retired = type(retired)(
        **{
            **retired.__dict__,
            "satellites": (type(satellite)(**{**satellite.__dict__, "status": "retired"}),),
        }
    )
    kwargs = dict(
        aoi=_point(state.lat_deg, state.lon_deg),
        start=moment - timedelta(minutes=15),
        end=moment + timedelta(minutes=15),
        elements=elements,
        catalog=catalog(retired),
        min_sun_elevation_deg=-90,
        step_seconds=20,
    )
    hidden = find_opportunities(**kwargs)
    shown = find_opportunities(**kwargs, include_retired=True)
    assert hidden.opportunities == ()
    assert any("retired" in note for note in hidden.notes)
    assert shown.opportunities


def test_prefix_match_picks_up_an_unnamed_norad():
    elements = _elements(name="EXAMPLE-RF-7", norad=99007)
    radio = rf_constellation(norad=1, name="ignored", prefixes=("EXAMPLE-RF",))
    # Drop the explicit satellite so only the prefix can match.
    radio = type(radio)(**{**radio.__dict__, "satellites": ()})
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    result = find_opportunities(
        _point(state.lat_deg, state.lon_deg),
        moment - timedelta(minutes=10),
        moment + timedelta(minutes=10),
        elements,
        catalog(radio),
        step_seconds=20,
    )
    assert result.opportunities
    assert result.opportunities[0].constellation_id == "example-rf"
    assert result.opportunities[0].norad_id == 99007


def _constant_cloud(moment, probability: float) -> SeriesCloudProvider:
    return SeriesCloudProvider(
        (
            (moment - timedelta(hours=2), probability),
            (moment + timedelta(hours=2), probability),
        ),
        "fixture",
    )


def test_access_models_are_all_represented():
    assert {item.value for item in AccessModel} == {
        "nadir_swath",
        "side_looking",
        "steered",
        "above_horizon",
    }
    assert {item.value for item in Sensor} == {"optical", "sar", "rf"}
