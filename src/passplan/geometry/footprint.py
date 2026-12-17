"""Planning footprints.

These polygons are the swath patch or the steered scene around the opportunity.
They are not a radiometric sensor mask and they ignore terrain.
"""

from __future__ import annotations

from passplan.geometry.look import ground_range_km, offset_ground
from passplan.models import AccessModel, AccessSpec, Sample
from passplan.util import assert_never

# Length of the drawn strip for a pushbroom or side-looking swath. It is a map
# segment around closest approach, not a published product length.
SWATH_SEGMENT_KM = 30.0
RF_MARKER_KM = 10.0


def planning_footprint(
    sample: Sample,
    access: AccessSpec,
    target_lat: float,
    target_lon: float,
) -> tuple[str, tuple[tuple[float, float], ...]]:
    model = access.model
    if model is AccessModel.STEERED:
        side = access.scene_km if access.scene_km is not None else 10.0
        ring = _aligned_square(target_lat, target_lon, sample.heading_deg, side)
        return "scene", ring
    if model is AccessModel.NADIR_SWATH:
        half = (access.swath_km or 0.0) / 2.0
        ring = _track_rectangle(
            sample.lat_deg,
            sample.lon_deg,
            sample.heading_deg,
            along_half_km=SWATH_SEGMENT_KM / 2.0,
            cross_near_km=-half,
            cross_far_km=half,
        )
        return "swath", ring
    if model is AccessModel.SIDE_LOOKING:
        near = ground_range_km(access.incidence_min_deg or 0.0, sample.alt_km)
        far = ground_range_km(access.incidence_max_deg or 0.0, sample.alt_km)
        sign = -1.0 if access.look_side == "left" else 1.0
        ring = _track_rectangle(
            sample.lat_deg,
            sample.lon_deg,
            sample.heading_deg,
            along_half_km=SWATH_SEGMENT_KM / 2.0,
            cross_near_km=sign * near,
            cross_far_km=sign * far,
        )
        return "swath", ring
    if model is AccessModel.ABOVE_HORIZON:
        ring = _aligned_square(target_lat, target_lon, sample.heading_deg, RF_MARKER_KM)
        return "marker", ring
    assert_never(model)


def _aligned_square(lat: float, lon: float, heading_deg: float, side_km: float) -> tuple[tuple[float, float], ...]:
    half = side_km / 2.0
    return _track_rectangle(
        lat,
        lon,
        heading_deg,
        along_half_km=half,
        cross_near_km=-half,
        cross_far_km=half,
    )


def _track_rectangle(
    lat: float,
    lon: float,
    heading_deg: float,
    *,
    along_half_km: float,
    cross_near_km: float,
    cross_far_km: float,
) -> tuple[tuple[float, float], ...]:
    corners = (
        (-along_half_km, cross_near_km),
        (along_half_km, cross_near_km),
        (along_half_km, cross_far_km),
        (-along_half_km, cross_far_km),
    )
    ring: list[tuple[float, float]] = []
    for along, cross in corners:
        point_lat, point_lon = offset_ground(lat, lon, heading_deg, along, cross)
        ring.append((point_lon, point_lat))
    ring.append(ring[0])
    return tuple(ring)
