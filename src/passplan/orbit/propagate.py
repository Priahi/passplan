"""SGP4 propagation into an Earth-fixed state."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from sgp4.api import jday

from passplan.earth import as_utc, ecef_to_enu, ecef_to_geodetic, teme_to_ecef
from passplan.orbit.elements import ElementSet


@dataclass(frozen=True)
class State:
    when: datetime
    r_ecef_km: tuple[float, float, float]
    v_ecef_km_s: tuple[float, float, float]
    lat_deg: float
    lon_deg: float
    alt_km: float
    heading_deg: float


def propagate(elements: ElementSet, moment: datetime) -> State | None:
    """Propagate one element set. Returns None when SGP4 reports an error."""
    moment = as_utc(moment)
    whole, fraction = jday(
        moment.year,
        moment.month,
        moment.day,
        moment.hour,
        moment.minute,
        moment.second + moment.microsecond / 1_000_000,
    )
    error, position, velocity = elements.satrec.sgp4(whole, fraction)
    if error != 0:
        return None
    r_ecef, v_ecef = teme_to_ecef(
        (position[0], position[1], position[2]),
        (velocity[0], velocity[1], velocity[2]),
        moment,
    )
    lat, lon, alt = ecef_to_geodetic(r_ecef)
    east, north, _up = ecef_to_enu(lat, lon, v_ecef)
    horizontal = math.hypot(east, north)
    if horizontal < 1e-6:
        heading = 0.0
    else:
        heading = math.degrees(math.atan2(east, north)) % 360.0
    return State(
        when=moment,
        r_ecef_km=r_ecef,
        v_ecef_km_s=v_ecef,
        lat_deg=lat,
        lon_deg=lon,
        alt_km=alt,
        heading_deg=heading,
    )
