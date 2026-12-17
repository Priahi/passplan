"""Solar elevation gate inputs."""

from datetime import UTC, datetime, timedelta

from passplan.geometry.sun import sun_elevation_deg


def test_equinox_has_a_high_noon_and_a_night_on_the_equator():
    day = datetime(2026, 3, 20, tzinfo=UTC)
    elevations = [sun_elevation_deg(day + timedelta(hours=hour), 0.0, 0.0) for hour in range(24)]
    assert max(elevations) > 80.0
    assert min(elevations) < 0.0


def test_december_polar_night_is_below_the_horizon():
    day = datetime(2026, 12, 21, tzinfo=UTC)
    elevations = [sun_elevation_deg(day + timedelta(hours=hour), 80.0, 0.0) for hour in range(24)]
    assert max(elevations) < 0.0


def test_sun_is_deterministic():
    moment = datetime(2026, 6, 1, 12, tzinfo=UTC)
    assert sun_elevation_deg(moment, 35.0, -100.0) == sun_elevation_deg(moment, 35.0, -100.0)
