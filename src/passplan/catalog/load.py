"""Load one YAML file per constellation."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

import yaml

from passplan.models import (
    AccessModel,
    AccessSpec,
    Catalog,
    Constellation,
    PassplanError,
    Satellite,
    Sensor,
)
from passplan.util import assert_never

_ALLOWED = {
    Sensor.OPTICAL: {AccessModel.NADIR_SWATH, AccessModel.STEERED},
    Sensor.SAR: {AccessModel.SIDE_LOOKING, AccessModel.STEERED},
    Sensor.RF: {AccessModel.ABOVE_HORIZON, AccessModel.STEERED},
}


def packaged_catalog_dir() -> Path:
    root = files("passplan.catalog").joinpath("data")
    return Path(str(root))


def load_catalog(directory: str | Path | None = None) -> Catalog:
    root = packaged_catalog_dir() if directory is None else Path(directory)
    if not root.is_dir():
        raise PassplanError(f"catalogue directory not found: {root}")
    paths = sorted(path for path in root.iterdir() if path.suffix in {".yaml", ".yml"})
    if not paths:
        raise PassplanError(f"no catalogue YAML files in {root}")
    constellations = tuple(_load_file(path) for path in paths)
    _check_unique(constellations)
    return Catalog(constellations)


def _load_file(path: Path) -> Constellation:
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise PassplanError(f"{path.name}: invalid YAML ({exc})") from exc
    if not isinstance(payload, dict):
        raise PassplanError(f"{path.name}: catalogue file must be a mapping")
    try:
        sensor = Sensor(str(payload["sensor"]))
        access_raw = payload["access"]
        if not isinstance(access_raw, dict):
            raise PassplanError("access must be a mapping")
        model = AccessModel(str(access_raw["model"]))
        access = AccessSpec(
            model=model,
            swath_km=_optional_float(access_raw, "swath_km"),
            scene_km=_optional_float(access_raw, "scene_km"),
            max_off_nadir_deg=_optional_float(access_raw, "max_off_nadir_deg"),
            look_side=_optional_side(access_raw.get("look_side")),
            incidence_min_deg=_optional_float(access_raw, "incidence_min_deg"),
            incidence_max_deg=_optional_float(access_raw, "incidence_max_deg"),
            incidence_prefer_min_deg=_optional_float(access_raw, "incidence_prefer_min_deg"),
            incidence_prefer_max_deg=_optional_float(access_raw, "incidence_prefer_max_deg"),
            max_squint_deg=_optional_float(access_raw, "max_squint_deg"),
            min_elevation_deg=float(access_raw.get("min_elevation_deg", 0.0)),
            reference_altitude_km=_optional_float(access_raw, "reference_altitude_km"),
        )
        satellites = tuple(_satellite(item) for item in payload.get("satellites") or [])
        prefixes = tuple(str(item).upper() for item in payload.get("name_prefixes") or [])
        constellation = Constellation(
            id=str(payload["id"]),
            name=str(payload["name"]),
            operator=str(payload["operator"]),
            sensor=sensor,
            licence=str(payload["licence"]),
            licence_url=str(payload["licence_url"]),
            source_url=str(payload["source_url"]),
            source_note=str(payload["source_note"]).strip(),
            revisit_note=str(payload["revisit_note"]).strip(),
            modality_note=str(payload["modality_note"]).strip(),
            access=access,
            satellites=satellites,
            name_prefixes=prefixes,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PassplanError(f"{path.name}: {exc}") from exc
    _validate(path.name, constellation)
    return constellation


def _satellite(item: object) -> Satellite:
    if not isinstance(item, dict):
        raise PassplanError("each satellite entry must be a mapping")
    norad = item.get("norad_id")
    return Satellite(
        name=str(item["name"]),
        norad_id=None if norad is None else int(norad),
        cospar_id=None if item.get("cospar_id") is None else str(item["cospar_id"]),
        status=str(item.get("status", "catalogued")),
        note=str(item.get("note", "")).strip(),
    )


def _optional_float(payload: dict[str, object], key: str) -> float | None:
    if key not in payload or payload[key] is None:
        return None
    value = payload[key]
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise PassplanError(f"{key} must be a number")
    return float(value)


def _optional_side(value: object) -> str | None:
    if value is None:
        return None
    side = str(value)
    if side not in {"right", "left"}:
        raise PassplanError("look_side must be right or left")
    return side


def _validate(filename: str, constellation: Constellation) -> None:
    access = constellation.access
    if constellation.sensor not in _ALLOWED:
        assert_never(constellation.sensor)
    if access.model not in _ALLOWED[constellation.sensor]:
        raise PassplanError(
            f"{filename}: {constellation.sensor.value} does not use access model {access.model.value}"
        )
    if not constellation.source_url.startswith("https://"):
        raise PassplanError(f"{filename}: source_url must be an https link")
    if not constellation.licence_url.startswith("https://"):
        raise PassplanError(f"{filename}: licence_url must be an https link")
    if access.model is AccessModel.NADIR_SWATH and (access.swath_km is None or access.swath_km <= 0):
        raise PassplanError(f"{filename}: nadir_swath requires swath_km")
    if access.model is AccessModel.SIDE_LOOKING:
        if access.look_side is None:
            raise PassplanError(f"{filename}: side_looking requires look_side")
        _require_incidence(filename, access)
    if access.model is AccessModel.STEERED and constellation.sensor is Sensor.SAR:
        _require_incidence(filename, access)
    if (
        access.model is AccessModel.STEERED
        and constellation.sensor is Sensor.OPTICAL
        and access.max_off_nadir_deg is None
    ):
        raise PassplanError(f"{filename}: steered optical requires max_off_nadir_deg")
    if access.model is AccessModel.STEERED and (access.scene_km is None or access.scene_km <= 0):
        raise PassplanError(f"{filename}: steered access requires scene_km")
    _check_incidence_order(filename, access)
    for prefix in constellation.name_prefixes:
        if not prefix:
            raise PassplanError(f"{filename}: empty name prefix")
    for satellite in constellation.satellites:
        if satellite.status not in {"catalogued", "retired"}:
            raise PassplanError(f"{filename}: status for {satellite.name} must be catalogued or retired")


def _require_incidence(filename: str, access: AccessSpec) -> None:
    if access.incidence_min_deg is None or access.incidence_max_deg is None:
        raise PassplanError(f"{filename}: SAR access requires incidence_min_deg and incidence_max_deg")


def _check_incidence_order(filename: str, access: AccessSpec) -> None:
    if access.incidence_min_deg is None or access.incidence_max_deg is None:
        return
    if access.incidence_min_deg >= access.incidence_max_deg:
        raise PassplanError(f"{filename}: incidence range is empty")
    prefer_min = access.incidence_prefer_min_deg
    prefer_max = access.incidence_prefer_max_deg
    if prefer_min is None and prefer_max is None:
        return
    if prefer_min is None or prefer_max is None:
        raise PassplanError(f"{filename}: set both preferred incidence bounds or neither")
    if prefer_min > prefer_max:
        raise PassplanError(f"{filename}: preferred incidence range is empty")
    if prefer_min < access.incidence_min_deg or prefer_max > access.incidence_max_deg:
        raise PassplanError(f"{filename}: preferred incidence range must sit inside the access range")


def _check_unique(constellations: tuple[Constellation, ...]) -> None:
    ids: set[str] = set()
    norads: set[int] = set()
    prefixes: dict[str, str] = {}
    for constellation in constellations:
        if constellation.id in ids:
            raise PassplanError(f"duplicate constellation id {constellation.id}")
        ids.add(constellation.id)
        for satellite in constellation.satellites:
            if satellite.norad_id is None:
                continue
            if satellite.norad_id in norads:
                raise PassplanError(f"duplicate NORAD id {satellite.norad_id}")
            norads.add(satellite.norad_id)
        for prefix in constellation.name_prefixes:
            previous = prefixes.get(prefix)
            if previous is not None:
                raise PassplanError(f"name prefix {prefix} is used by {previous} and {constellation.id}")
            prefixes[prefix] = constellation.id
