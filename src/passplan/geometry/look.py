"""Off-nadir, incidence, roll and the along-track / cross-track offset of a target."""

from __future__ import annotations

import math
from datetime import datetime

from passplan.earth import (
    angle_deg,
    dot,
    ecef_to_enu,
    enu_between,
    enu_to_ecef_delta,
    geodetic_to_ecef,
    move_enu,
    subtract,
    unit,
)
from passplan.geometry.sun import sun_elevation_deg
from passplan.models import Sample
from passplan.orbit.elements import ElementSet
from passplan.orbit.propagate import State, propagate


def ground_range_km(incidence_deg: float, altitude_km: float, radius_km: float = 6378.137) -> float:
    """Spherical ground range from the subsatellite point to a given incidence angle.

    Incidence is the angle at the target between the local vertical and the line
    of sight. It exceeds the off-nadir angle by the Earth-central angle.
    """
    if incidence_deg <= 0.0 or altitude_km <= 0.0:
        return 0.0
    incidence = math.radians(incidence_deg)
    sine_off_nadir = math.sin(incidence) * radius_km / (radius_km + altitude_km)
    sine_off_nadir = max(-1.0, min(1.0, sine_off_nadir))
    off_nadir = math.asin(sine_off_nadir)
    return radius_km * (incidence - off_nadir)


def off_nadir_for_ground_range(ground_km: float, altitude_km: float, radius_km: float = 6378.137) -> float:
    """Off-nadir angle, in degrees, of a ground point `ground_km` from nadir."""
    if ground_km <= 0.0:
        return 0.0
    central = ground_km / radius_km
    tangent = (radius_km * math.sin(central)) / (
        radius_km + altitude_km - radius_km * math.cos(central)
    )
    return math.degrees(math.atan(tangent))


def offset_ground(
    lat_deg: float,
    lon_deg: float,
    heading_deg: float,
    along_km: float,
    cross_km: float,
) -> tuple[float, float]:
    """Move along the ground track (`along_km` forward) and to its right (`cross_km`)."""
    heading = math.radians(heading_deg)
    east = along_km * math.sin(heading) + cross_km * math.cos(heading)
    north = along_km * math.cos(heading) - cross_km * math.sin(heading)
    return move_enu(lat_deg, lon_deg, east, north)


def observe(
    elements: ElementSet,
    moment: datetime,
    target_lat: float,
    target_lon: float,
) -> Sample | None:
    state = propagate(elements, moment)
    if state is None:
        return None
    return sample_from_state(state, target_lat, target_lon)


def sample_from_state(state: State, target_lat: float, target_lon: float) -> Sample:
    satellite = state.r_ecef_km
    target = geodetic_to_ecef(target_lat, target_lon, 0.0)
    subsatellite = geodetic_to_ecef(state.lat_deg, state.lon_deg, 0.0)
    nadir = subtract(subsatellite, satellite)
    look = subtract(target, satellite)
    off_nadir = angle_deg(nadir, look)

    line_of_sight = subtract(satellite, target)
    east, north, up = ecef_to_enu(target_lat, target_lon, line_of_sight)
    slant = math.hypot(east, north, up)
    if slant == 0.0:
        slant = 1e-9
    elevation = math.degrees(math.asin(max(-1.0, min(1.0, up / slant))))
    azimuth = math.degrees(math.atan2(east, north)) % 360.0
    incidence = math.degrees(math.acos(max(-1.0, min(1.0, up / slant))))

    ground_east, ground_north, _ground_up = enu_between(
        state.lat_deg, state.lon_deg, target_lat, target_lon
    )
    heading = math.radians(state.heading_deg)
    along = ground_north * math.cos(heading) + ground_east * math.sin(heading)
    cross = ground_east * math.cos(heading) - ground_north * math.sin(heading)
    # A target within a kilometre of the subsatellite point is overhead. The
    # squint angle is undefined there and a tiny east/north residual would
    # otherwise point in a random direction.
    if math.hypot(along, cross) < 1.0:
        squint = 0.0
    else:
        squint = math.degrees(math.atan2(along, abs(cross)))

    right_east = math.cos(heading)
    right_north = -math.sin(heading)
    right = unit(enu_to_ecef_delta(state.lat_deg, state.lon_deg, right_east, right_north, 0.0))
    roll = math.degrees(math.atan2(dot(look, right), dot(look, unit(nadir))))

    return Sample(
        when=state.when,
        lat_deg=state.lat_deg,
        lon_deg=state.lon_deg,
        alt_km=state.alt_km,
        heading_deg=state.heading_deg,
        elevation_deg=elevation,
        azimuth_deg=azimuth,
        off_nadir_deg=off_nadir,
        incidence_deg=incidence,
        roll_deg=roll,
        squint_deg=squint,
        range_km=slant,
        cross_track_km=cross,
        along_track_km=along,
        sun_elevation_deg=sun_elevation_deg(state.when, target_lat, target_lon),
    )
