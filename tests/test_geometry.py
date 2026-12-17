"""Look angles and footprints."""

import math
from datetime import UTC, datetime

from passplan.earth import geodetic_to_ecef
from passplan.geometry.footprint import planning_footprint
from passplan.geometry.look import (
    ground_range_km,
    off_nadir_for_ground_range,
    offset_ground,
    sample_from_state,
)
from passplan.models import AccessModel, AccessSpec
from passplan.orbit.propagate import State


def _state(lat: float, lon: float, alt_km: float, heading: float) -> State:
    position = geodetic_to_ecef(lat, lon, alt_km)
    return State(
        when=datetime(2026, 6, 1, tzinfo=UTC),
        r_ecef_km=position,
        v_ecef_km_s=(0.0, 0.0, 0.0),
        lat_deg=lat,
        lon_deg=lon,
        alt_km=alt_km,
        heading_deg=heading,
    )


def test_overhead_target_has_zero_off_nadir_and_ninety_elevation():
    state = _state(12.0, 40.0, 700.0, 10.0)
    sample = sample_from_state(state, 12.0, 40.0)
    assert sample.off_nadir_deg < 0.05
    assert abs(sample.squint_deg) < 0.01
    assert sample.elevation_deg > 89.9
    assert abs(sample.elevation_deg + sample.incidence_deg - 90.0) < 1e-6
    assert abs(sample.roll_deg) < 0.05


def test_right_offset_is_positive_cross_track():
    state = _state(0.0, 0.0, 600.0, 0.0)
    lat, lon = offset_ground(0.0, 0.0, 0.0, 0.0, 80.0)
    sample = sample_from_state(state, lat, lon)
    assert sample.cross_track_km > 70.0
    assert sample.look_side == "right"
    assert sample.off_nadir_deg > 5.0
    assert sample.incidence_deg > sample.off_nadir_deg


def test_spherical_ground_range_grows_with_incidence():
    assert ground_range_km(0.0, 693.0) == 0.0
    near = ground_range_km(29.1, 693.0)
    far = ground_range_km(46.0, 693.0)
    span = far - near
    assert 200.0 < span < 320.0
    edge = off_nadir_for_ground_range(145.0, 786.0)
    assert 9.0 < edge < 12.0


def test_swath_footprint_is_a_closed_ring():
    state = _state(5.0, 5.0, 700.0, 90.0)
    sample = sample_from_state(state, 5.0, 5.0)
    access = AccessSpec(model=AccessModel.NADIR_SWATH, swath_km=100.0)
    role, ring = planning_footprint(sample, access, 5.0, 5.0)
    assert role == "swath"
    assert ring[0] == ring[-1]
    assert len(ring) == 5
    assert all(math.isfinite(lon) and math.isfinite(lat) for lon, lat in ring)
