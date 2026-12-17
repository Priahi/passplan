"""Read a GeoJSON point or polygon into one or more target centroids."""

from __future__ import annotations

import json
import math
from typing import Any

from passplan.earth import wrap_longitude
from passplan.models import AOI, PassplanError


def load_aois(source: str | dict[str, Any]) -> list[AOI]:
    if isinstance(source, str):
        try:
            payload = json.loads(source)
        except json.JSONDecodeError as exc:
            raise PassplanError(f"AOI GeoJSON is not valid JSON: {exc}") from exc
    else:
        payload = source
    if not isinstance(payload, dict):
        raise PassplanError("AOI GeoJSON must be an object")
    geometries = _geometries(payload)
    if not geometries:
        raise PassplanError("AOI GeoJSON has no geometry")
    targets: list[AOI] = []
    for index, geometry in enumerate(geometries):
        lat, lon = _centroid(geometry)
        targets.append(AOI(index=index, lat=lat, lon=lon, geometry=geometry))
    return targets


def _geometries(payload: dict[str, Any]) -> list[dict[str, Any]]:
    kind = payload.get("type")
    if kind == "FeatureCollection":
        features = payload.get("features")
        if not isinstance(features, list) or not features:
            raise PassplanError("FeatureCollection has no features")
        found: list[dict[str, Any]] = []
        for feature in features:
            if not isinstance(feature, dict) or not isinstance(feature.get("geometry"), dict):
                raise PassplanError("each feature needs a geometry object")
            found.append(feature["geometry"])
        return found
    if kind == "Feature":
        geometry = payload.get("geometry")
        if not isinstance(geometry, dict):
            raise PassplanError("Feature has no geometry")
        return [geometry]
    if kind in {"Point", "Polygon", "MultiPolygon"}:
        return [payload]
    raise PassplanError(f"unsupported GeoJSON type {kind!r}; use Point or Polygon")


def _centroid(geometry: dict[str, Any]) -> tuple[float, float]:
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if kind == "Point":
        lon, lat = _lon_lat(coordinates)
        return lat, lon
    if kind == "Polygon":
        if not isinstance(coordinates, list) or not coordinates:
            raise PassplanError("Polygon has no rings")
        return _ring_centroid(coordinates[0])
    if kind == "MultiPolygon":
        if not isinstance(coordinates, list) or not coordinates or not coordinates[0]:
            raise PassplanError("MultiPolygon has no polygons")
        return _ring_centroid(coordinates[0][0])
    raise PassplanError(f"unsupported geometry type {kind!r}")


def _ring_centroid(ring: object) -> tuple[float, float]:
    if not isinstance(ring, list) or len(ring) < 4:
        raise PassplanError("a polygon ring needs at least four positions")
    points = [_lon_lat(position) for position in ring]
    if points[0] == points[-1]:
        points = points[:-1]
    if len(points) < 3:
        raise PassplanError("a polygon ring needs at least three distinct positions")
    unwrapped = _unwrap([lon for lon, _lat in points])
    lats = [lat for _lon, lat in points]
    lat0 = sum(lats) / len(lats)
    lon0 = sum(unwrapped) / len(unwrapped)
    scale = 111.32 * math.cos(math.radians(lat0))
    if abs(scale) < 1e-6:
        scale = 1e-6
    xs = [(lon - lon0) * scale for lon in unwrapped]
    ys = [(lat - lat0) * 111.32 for lat in lats]
    area = 0.0
    cx = 0.0
    cy = 0.0
    count = len(xs)
    for index in range(count):
        nxt = (index + 1) % count
        cross = xs[index] * ys[nxt] - xs[nxt] * ys[index]
        area += cross
        cx += (xs[index] + xs[nxt]) * cross
        cy += (ys[index] + ys[nxt]) * cross
    if abs(area) < 1e-12:
        return lat0, wrap_longitude(lon0)
    area *= 0.5
    cx /= 6.0 * area
    cy /= 6.0 * area
    lat = lat0 + cy / 111.32
    lon = lon0 + cx / scale
    _check_lat_lon(lat, wrap_longitude(lon))
    return lat, wrap_longitude(lon)


def _lon_lat(position: object) -> tuple[float, float]:
    if not isinstance(position, (list, tuple)) or len(position) < 2:
        raise PassplanError("each position needs longitude and latitude")
    try:
        lon = float(position[0])
        lat = float(position[1])
    except (TypeError, ValueError) as exc:
        raise PassplanError("coordinates must be numbers") from exc
    _check_lat_lon(lat, lon)
    return lon, lat


def _check_lat_lon(lat: float, lon: float) -> None:
    if not math.isfinite(lat) or not math.isfinite(lon):
        raise PassplanError("coordinates must be finite")
    if lat < -90.0 or lat > 90.0 or lon < -180.0 or lon > 180.0:
        raise PassplanError(f"coordinate out of range: lon {lon}, lat {lat}")


def _unwrap(longitudes: list[float]) -> list[float]:
    unwrapped = [longitudes[0]]
    for lon in longitudes[1:]:
        while lon - unwrapped[-1] > 180.0:
            lon -= 360.0
        while lon - unwrapped[-1] < -180.0:
            lon += 360.0
        unwrapped.append(lon)
    return unwrapped
