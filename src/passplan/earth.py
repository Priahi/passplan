"""WGS84 geometry and the GMST rotation from SGP4 TEME into ECEF.

Polar motion, nutation and DUT1 are not applied. The result is a planning
frame for imaging windows, not a precision geolocation.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

from sgp4.api import jday

WGS84_A_KM = 6378.137
WGS84_F = 1.0 / 298.257223563
WGS84_B_KM = WGS84_A_KM * (1.0 - WGS84_F)
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)
EARTH_ROTATION_RAD_S = 7.2921150e-5
MEAN_EARTH_RADIUS_KM = 6371.0

Vec3 = tuple[float, float, float]


def julian_day(moment: datetime) -> float:
    moment = as_utc(moment)
    whole, fraction = jday(
        moment.year,
        moment.month,
        moment.day,
        moment.hour,
        moment.minute,
        moment.second + moment.microsecond / 1_000_000,
    )
    return whole + fraction


def gmst_rad(moment: datetime) -> float:
    """Greenwich mean sidereal time in radians.

    The series is the one published with the SGP4 revisit (Vallado et al.,
    AIAA 2006-6753).
    """
    centuries = (julian_day(moment) - 2451545.0) / 36525.0
    seconds = (
        67310.54841
        + (876600.0 * 3600.0 + 8640184.812866) * centuries
        + 0.093104 * centuries * centuries
        - 6.2e-6 * centuries * centuries * centuries
    )
    seconds = seconds % 86400.0
    if seconds < 0.0:
        seconds += 86400.0
    return seconds * (2.0 * math.pi / 86400.0)


def rotz(theta_rad: float, vector: Vec3) -> Vec3:
    cosine = math.cos(theta_rad)
    sine = math.sin(theta_rad)
    x, y, z = vector
    return (cosine * x + sine * y, -sine * x + cosine * y, z)


def teme_to_ecef(position_km: Vec3, velocity_km_s: Vec3, moment: datetime) -> tuple[Vec3, Vec3]:
    """Rotate TEME state into Earth-fixed coordinates and remove Earth rotation."""
    theta = gmst_rad(moment)
    r_ecef = rotz(theta, position_km)
    v_rotated = rotz(theta, velocity_km_s)
    v_ecef = (
        v_rotated[0] + EARTH_ROTATION_RAD_S * r_ecef[1],
        v_rotated[1] - EARTH_ROTATION_RAD_S * r_ecef[0],
        v_rotated[2],
    )
    return r_ecef, v_ecef


def geodetic_to_ecef(lat_deg: float, lon_deg: float, alt_km: float) -> Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sine_lat = math.sin(lat)
    cosine_lat = math.cos(lat)
    normal = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * sine_lat * sine_lat)
    cosine_lon = math.cos(lon)
    sine_lon = math.sin(lon)
    return (
        (normal + alt_km) * cosine_lat * cosine_lon,
        (normal + alt_km) * cosine_lat * sine_lon,
        (normal * (1.0 - WGS84_E2) + alt_km) * sine_lat,
    )


def ecef_to_geodetic(position_km: Vec3) -> tuple[float, float, float]:
    """Bowring's closed form. Returns latitude degrees, longitude degrees, altitude km."""
    x, y, z = position_km
    lon = math.atan2(y, x)
    horizontal = math.hypot(x, y)
    if horizontal < 1e-12:
        lat = math.copysign(math.pi / 2.0, z)
        altitude = abs(z) - WGS84_B_KM
        return math.degrees(lat), wrap_longitude(math.degrees(lon)), altitude
    second_ecc_sq = (WGS84_A_KM**2 - WGS84_B_KM**2) / WGS84_B_KM**2
    theta = math.atan2(z * WGS84_A_KM, horizontal * WGS84_B_KM)
    sine_theta = math.sin(theta)
    cosine_theta = math.cos(theta)
    lat = math.atan2(
        z + second_ecc_sq * WGS84_B_KM * sine_theta**3,
        horizontal - WGS84_E2 * WGS84_A_KM * cosine_theta**3,
    )
    sine_lat = math.sin(lat)
    cosine_lat = math.cos(lat)
    normal = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * sine_lat * sine_lat)
    if abs(cosine_lat) < 1e-12:
        altitude = abs(z) - WGS84_B_KM
    else:
        altitude = horizontal / cosine_lat - normal
    return math.degrees(lat), wrap_longitude(math.degrees(lon)), altitude


def ecef_to_enu(lat_deg: float, lon_deg: float, vector: Vec3) -> Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sine_lat, cosine_lat = math.sin(lat), math.cos(lat)
    sine_lon, cosine_lon = math.sin(lon), math.cos(lon)
    x, y, z = vector
    east = -sine_lon * x + cosine_lon * y
    north = -sine_lat * cosine_lon * x - sine_lat * sine_lon * y + cosine_lat * z
    up = cosine_lat * cosine_lon * x + cosine_lat * sine_lon * y + sine_lat * z
    return (east, north, up)


def enu_to_ecef_delta(lat_deg: float, lon_deg: float, east: float, north: float, up: float) -> Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sine_lat, cosine_lat = math.sin(lat), math.cos(lat)
    sine_lon, cosine_lon = math.sin(lon), math.cos(lon)
    return (
        -sine_lon * east - sine_lat * cosine_lon * north + cosine_lat * cosine_lon * up,
        cosine_lon * east - sine_lat * sine_lon * north + cosine_lat * sine_lon * up,
        cosine_lat * north + sine_lat * up,
    )


def enu_between(lat1: float, lon1: float, lat2: float, lon2: float) -> Vec3:
    """East, north, up displacement in kilometres from point 1 to point 2 on the ellipsoid."""
    origin = geodetic_to_ecef(lat1, lon1, 0.0)
    destination = geodetic_to_ecef(lat2, lon2, 0.0)
    delta = (
        destination[0] - origin[0],
        destination[1] - origin[1],
        destination[2] - origin[2],
    )
    return ecef_to_enu(lat1, lon1, delta)


def move_enu(lat_deg: float, lon_deg: float, east_km: float, north_km: float) -> tuple[float, float]:
    base = geodetic_to_ecef(lat_deg, lon_deg, 0.0)
    delta = enu_to_ecef_delta(lat_deg, lon_deg, east_km, north_km, 0.0)
    lat, lon, _altitude = ecef_to_geodetic(
        (base[0] + delta[0], base[1] + delta[1], base[2] + delta[2])
    )
    return lat, lon


def wrap_longitude(lon_deg: float) -> float:
    wrapped = (lon_deg + 180.0) % 360.0 - 180.0
    if wrapped == -180.0:
        return 180.0
    return wrapped


def as_utc(moment: datetime) -> datetime:
    if moment.tzinfo is None or moment.tzinfo.utcoffset(moment) is None:
        raise ValueError("datetime must be timezone-aware")
    return moment.astimezone(UTC)


def dot(left: Vec3, right: Vec3) -> float:
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def norm(vector: Vec3) -> float:
    return math.sqrt(dot(vector, vector))


def subtract(left: Vec3, right: Vec3) -> Vec3:
    return (left[0] - right[0], left[1] - right[1], left[2] - right[2])


def unit(vector: Vec3) -> Vec3:
    length = norm(vector)
    if length == 0.0:
        raise ValueError("zero-length vector")
    return (vector[0] / length, vector[1] / length, vector[2] / length)


def angle_deg(left: Vec3, right: Vec3) -> float:
    cosine = dot(left, right) / (norm(left) * norm(right))
    cosine = max(-1.0, min(1.0, cosine))
    return math.degrees(math.acos(cosine))


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
