"""Geodesy and the GMST frame tie."""

from datetime import UTC, datetime
from math import atan2, degrees

from passplan.earth import (
    ecef_to_enu,
    ecef_to_geodetic,
    enu_between,
    geodetic_to_ecef,
    gmst_rad,
    julian_day,
    move_enu,
    rotz,
    teme_to_ecef,
)


def test_julian_day_at_j2000():
    moment = datetime(2000, 1, 1, 12, tzinfo=UTC)
    assert abs(julian_day(moment) - 2451545.0) < 1e-6


def test_gmst_at_j2000_matches_vallado_series():
    moment = datetime(2000, 1, 1, 12, tzinfo=UTC)
    degrees = gmst_rad(moment) * 180.0 / 3.141592653589793
    assert abs(degrees - 280.460618) < 1e-3


def test_teme_x_axis_moves_west_as_gmst_grows():
    position = (7000.0, 0.0, 0.0)
    velocity = (0.0, 7.5, 0.0)
    moment = datetime(2000, 1, 1, 12, tzinfo=UTC)
    r_ecef, _v = teme_to_ecef(position, velocity, moment)
    longitude = degrees(atan2(r_ecef[1], r_ecef[0]))
    expected = -degrees(gmst_rad(moment))
    while expected <= -180:
        expected += 360
    while longitude - expected > 180:
        longitude -= 360
    while expected - longitude > 180:
        expected -= 360
    assert abs(longitude - expected) < 1e-6


def test_geodetic_roundtrip_mid_latitude():
    lat, lon, alt = 48.2, -123.4, 0.715
    x, y, z = geodetic_to_ecef(lat, lon, alt)
    lat2, lon2, alt2 = ecef_to_geodetic((x, y, z))
    assert abs(lat2 - lat) < 1e-8
    assert abs(lon2 - lon) < 1e-8
    assert abs(alt2 - alt) < 1e-6


def test_geodetic_roundtrip_at_the_pole():
    x, y, z = geodetic_to_ecef(90.0, 0.0, 0.4)
    lat, _lon, alt = ecef_to_geodetic((x, y, z))
    assert abs(lat - 90.0) < 1e-8
    assert abs(alt - 0.4) < 1e-4


def test_east_offset_roundtrip():
    lat, lon = move_enu(10.0, 20.0, 25.0, -4.0)
    east, north, _up = enu_between(10.0, 20.0, lat, lon)
    assert abs(east - 25.0) < 0.05
    assert abs(north - (-4.0)) < 0.05


def test_rotz_identity():
    assert rotz(0.0, (1.0, 2.0, 3.0)) == (1.0, 2.0, 3.0)


def test_enu_of_local_up_is_up():
    lat, lon = -33.0, 151.0
    point = geodetic_to_ecef(lat, lon, 0.0)
    higher = geodetic_to_ecef(lat, lon, 1.0)
    east, north, up = ecef_to_enu(lat, lon, (higher[0] - point[0], higher[1] - point[1], higher[2] - point[2]))
    assert abs(up - 1.0) < 1e-6
    assert abs(east) < 1e-6
    assert abs(north) < 1e-6
