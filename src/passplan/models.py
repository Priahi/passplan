"""Shared records for catalogue entries, geometry samples and opportunities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from passplan.util import isoformat_z


class Sensor(StrEnum):
    OPTICAL = "optical"
    SAR = "sar"
    RF = "rf"


class AccessModel(StrEnum):
    NADIR_SWATH = "nadir_swath"
    SIDE_LOOKING = "side_looking"
    STEERED = "steered"
    ABOVE_HORIZON = "above_horizon"


class PassplanError(Exception):
    """User-facing failure: bad input, unreadable elements, or a refused request."""


@dataclass(frozen=True)
class AccessSpec:
    model: AccessModel
    swath_km: float | None = None
    scene_km: float | None = None
    max_off_nadir_deg: float | None = None
    look_side: str | None = None
    incidence_min_deg: float | None = None
    incidence_max_deg: float | None = None
    incidence_prefer_min_deg: float | None = None
    incidence_prefer_max_deg: float | None = None
    max_squint_deg: float | None = None
    min_elevation_deg: float = 0.0
    reference_altitude_km: float | None = None


@dataclass(frozen=True)
class Satellite:
    name: str
    norad_id: int | None
    cospar_id: str | None
    status: str
    note: str


@dataclass(frozen=True)
class Constellation:
    id: str
    name: str
    operator: str
    sensor: Sensor
    licence: str
    licence_url: str
    source_url: str
    source_note: str
    revisit_note: str
    modality_note: str
    access: AccessSpec
    satellites: tuple[Satellite, ...]
    name_prefixes: tuple[str, ...]


@dataclass(frozen=True)
class Catalog:
    constellations: tuple[Constellation, ...]


@dataclass(frozen=True)
class AOI:
    index: int
    lat: float
    lon: float
    geometry: dict[str, Any]


@dataclass(frozen=True)
class Sample:
    when: datetime
    lat_deg: float
    lon_deg: float
    alt_km: float
    heading_deg: float
    elevation_deg: float
    azimuth_deg: float
    off_nadir_deg: float
    incidence_deg: float
    roll_deg: float
    squint_deg: float
    range_km: float
    cross_track_km: float
    along_track_km: float
    sun_elevation_deg: float

    @property
    def look_side(self) -> str:
        if self.cross_track_km > 1e-3:
            return "right"
        if self.cross_track_km < -1e-3:
            return "left"
        return "along"


@dataclass(frozen=True)
class ScoreTerm:
    name: str
    value: float
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "value": self.value, "detail": self.detail}


@dataclass(frozen=True)
class Opportunity:
    id: str
    satellite: str
    norad_id: int
    constellation_id: str
    sensor: str
    aoi_index: int
    target_lat: float
    target_lon: float
    start: datetime
    end: datetime
    tca: datetime
    off_nadir_deg: float
    incidence_deg: float
    elevation_deg: float
    azimuth_deg: float
    roll_deg: float
    squint_deg: float
    sun_elevation_deg: float
    range_km: float
    cross_track_km: float
    along_track_km: float
    look_side: str
    cloud_probability: float | None
    score: float
    score_terms: tuple[ScoreTerm, ...]
    footprint: tuple[tuple[float, float], ...]
    footprint_role: str
    elements_age_days: float
    elements_epoch: datetime

    def to_dict(self) -> dict[str, Any]:
        ring = [[round(lon, 6), round(lat, 6)] for lon, lat in self.footprint]
        return {
            "id": self.id,
            "satellite": self.satellite,
            "norad_id": self.norad_id,
            "constellation": self.constellation_id,
            "sensor": self.sensor,
            "aoi_index": self.aoi_index,
            "target_lat": self.target_lat,
            "target_lon": self.target_lon,
            "start": isoformat_z(self.start),
            "end": isoformat_z(self.end),
            "tca": isoformat_z(self.tca),
            "off_nadir_deg": self.off_nadir_deg,
            "incidence_deg": self.incidence_deg,
            "elevation_deg": self.elevation_deg,
            "azimuth_deg": self.azimuth_deg,
            "roll_deg": self.roll_deg,
            "squint_deg": self.squint_deg,
            "sun_elevation_deg": self.sun_elevation_deg,
            "range_km": self.range_km,
            "cross_track_km": self.cross_track_km,
            "along_track_km": self.along_track_km,
            "look_side": self.look_side,
            "cloud_probability": self.cloud_probability,
            "score": self.score,
            "score_terms": [term.to_dict() for term in self.score_terms],
            "footprint_role": self.footprint_role,
            "footprint": {"type": "Polygon", "coordinates": [ring]},
            "elements_age_days": self.elements_age_days,
            "elements_epoch": isoformat_z(self.elements_epoch),
        }


@dataclass(frozen=True)
class PlanResult:
    opportunities: tuple[Opportunity, ...]
    notes: tuple[str, ...]
    query: dict[str, Any]
    attribution: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "attribution": list(self.attribution),
            "notes": list(self.notes),
            "opportunities": [item.to_dict() for item in self.opportunities],
        }
