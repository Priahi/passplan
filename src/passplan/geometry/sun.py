"""Solar elevation from a low-precision NOAA / Meeus solar position.

Accurate to a fraction of a degree, which is the tolerance of a daylight gate.
It uses the same GMST series as the orbit frame so local solar time stays
consistent with the satellite clock.
"""

from __future__ import annotations

import math
from datetime import datetime

from passplan.earth import gmst_rad, julian_day


def sun_radec(moment: datetime) -> tuple[float, float]:
    """Return right ascension and declination of the Sun in radians."""
    days = julian_day(moment) - 2451545.0
    mean_longitude = math.radians((280.460 + 0.9856474 * days) % 360.0)
    mean_anomaly = math.radians((357.528 + 0.9856003 * days) % 360.0)
    ecliptic = (
        mean_longitude
        + math.radians(1.915) * math.sin(mean_anomaly)
        + math.radians(0.020) * math.sin(2.0 * mean_anomaly)
    )
    obliquity = math.radians(23.439 - 0.0000004 * days)
    right_ascension = math.atan2(math.cos(obliquity) * math.sin(ecliptic), math.cos(ecliptic))
    declination = math.asin(math.sin(obliquity) * math.sin(ecliptic))
    return right_ascension, declination


def sun_elevation_deg(moment: datetime, lat_deg: float, lon_deg: float) -> float:
    right_ascension, declination = sun_radec(moment)
    hour_angle = gmst_rad(moment) + math.radians(lon_deg) - right_ascension
    lat = math.radians(lat_deg)
    sine_elevation = (
        math.sin(lat) * math.sin(declination)
        + math.cos(lat) * math.cos(declination) * math.cos(hour_angle)
    )
    sine_elevation = max(-1.0, min(1.0, sine_elevation))
    return math.degrees(math.asin(sine_elevation))
