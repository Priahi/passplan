"""Search a time window for imaging opportunities.

Fixed swaths (nadir pushbroom and side-looking SAR) are judged at closest
approach, when the target is broadside. Steered sensors and line-of-sight RF
passes are the whole interval where the published angle limits hold.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from passplan.catalog.load import load_catalog
from passplan.earth import UTC
from passplan.geometry.aoi import load_aois
from passplan.geometry.footprint import planning_footprint
from passplan.geometry.look import observe
from passplan.models import (
    AOI,
    AccessModel,
    AccessSpec,
    Catalog,
    Constellation,
    Opportunity,
    PassplanError,
    PlanResult,
    Sample,
    Satellite,
    Sensor,
)
from passplan.orbit.elements import ElementSet, parse_elements
from passplan.scoring.score import incidence_quality, score_sample
from passplan.util import assert_never, isoformat_z
from passplan.weather.clouds import SeriesCloudProvider

BROADSIDE_GATE_KM = 20.0
MAX_WINDOW = timedelta(days=31)
DEFAULT_STEP_SECONDS = 15
DEFAULT_MIN_SUN_ELEVATION_DEG = 5.0


@dataclass(frozen=True)
class Vehicle:
    name: str
    norad_id: int
    constellation: Constellation
    status: str
    elements: ElementSet


def find_opportunities(
    aoi: str | dict[str, Any] | Sequence[AOI],
    start: datetime,
    end: datetime,
    elements: str | Sequence[ElementSet],
    catalog: Catalog | None = None,
    *,
    sensors: Iterable[str] | None = None,
    max_off_nadir_deg: float | None = None,
    min_sun_elevation_deg: float = DEFAULT_MIN_SUN_ELEVATION_DEG,
    step_seconds: int = DEFAULT_STEP_SECONDS,
    weather: SeriesCloudProvider | None = None,
    include_retired: bool = False,
    norad_ids: Iterable[int] | None = None,
) -> PlanResult:
    """Return scored opportunities for each AOI centroid in `[start, end)`."""
    start = _aware(start)
    end = _aware(end)
    if end <= start:
        raise PassplanError("end must be after start")
    if end - start > MAX_WINDOW:
        raise PassplanError("search window must be 31 days or shorter")
    if step_seconds < 1:
        raise PassplanError("step must be at least 1 second")
    if max_off_nadir_deg is not None and max_off_nadir_deg <= 0:
        raise PassplanError("max off-nadir must be positive")
    sensor_filter = _parse_sensors(sensors)
    norad_filter = None if norad_ids is None else {int(item) for item in norad_ids}
    targets = _targets(aoi)
    loaded = parse_elements(elements) if isinstance(elements, str) else list(elements)
    if not loaded:
        raise PassplanError("no orbital elements")
    active_catalog = catalog if catalog is not None else load_catalog()
    vehicles, notes = match_vehicles(
        active_catalog,
        loaded,
        sensor_filter,
        include_retired=include_retired,
        norad_filter=norad_filter,
    )
    notes.extend(_age_notes(vehicles, start))
    found: list[Opportunity] = []
    for vehicle in vehicles:
        for target in targets:
            found.extend(
                _search_vehicle(
                    vehicle,
                    target,
                    start,
                    end,
                    step_seconds,
                    max_off_nadir_deg,
                    min_sun_elevation_deg,
                    weather,
                )
            )
    found.sort(key=lambda item: (-item.score, item.range_km, item.tca, item.norad_id, item.aoi_index))
    attribution: list[str] = []
    if weather is not None:
        credit = weather.attribution()
        if credit:
            attribution.append(credit)
    query = {
        "start": isoformat_z(start),
        "end": isoformat_z(end),
        "sensors": None if sensor_filter is None else sorted(item.value for item in sensor_filter),
        "max_off_nadir_deg": max_off_nadir_deg,
        "min_sun_elevation_deg": min_sun_elevation_deg,
        "step_seconds": step_seconds,
        "include_retired": include_retired,
        "aois": [target.geometry for target in targets],
    }
    return PlanResult(
        opportunities=tuple(_unique_ids(found)),
        notes=tuple(notes),
        query=query,
        attribution=tuple(attribution),
    )


def match_vehicles(
    catalog: Catalog,
    elements: Sequence[ElementSet],
    sensors: frozenset[Sensor] | None,
    *,
    include_retired: bool,
    norad_filter: set[int] | None,
) -> tuple[list[Vehicle], list[str]]:
    by_norad: dict[int, tuple[Constellation, Satellite]] = {}
    for constellation in catalog.constellations:
        for satellite in constellation.satellites:
            if satellite.norad_id is not None:
                by_norad[satellite.norad_id] = (constellation, satellite)
    notes: list[str] = []
    vehicles: list[Vehicle] = []
    matched_constellations: set[str] = set()
    present_norads = {item.norad_id for item in elements}
    for element in elements:
        if norad_filter is not None and element.norad_id not in norad_filter:
            continue
        explicit = by_norad.get(element.norad_id)
        if explicit is not None:
            constellation, satellite = explicit
            if sensors is not None and constellation.sensor not in sensors:
                continue
            if satellite.status == "retired" and not include_retired:
                notes.append(f"skipped {satellite.name} ({element.norad_id}): retired")
                continue
            vehicles.append(
                Vehicle(satellite.name, element.norad_id, constellation, satellite.status, element)
            )
            matched_constellations.add(constellation.id)
            continue
        matches = [
            constellation
            for constellation in catalog.constellations
            if any(element.name.upper().startswith(prefix) for prefix in constellation.name_prefixes)
        ]
        if sensors is not None:
            matches = [constellation for constellation in matches if constellation.sensor in sensors]
        if len(matches) == 1:
            constellation = matches[0]
            vehicles.append(Vehicle(element.name, element.norad_id, constellation, "catalogued", element))
            matched_constellations.add(constellation.id)
        elif len(matches) > 1:
            notes.append(f"{element.name} ({element.norad_id}) matched more than one constellation; skipped")
        else:
            notes.append(f"no catalogue entry for {element.name} ({element.norad_id})")
    for constellation in catalog.constellations:
        if sensors is not None and constellation.sensor not in sensors:
            continue
        for satellite in constellation.satellites:
            if satellite.norad_id is None or satellite.status == "retired":
                continue
            if norad_filter is not None and satellite.norad_id not in norad_filter:
                continue
            if satellite.norad_id not in present_norads:
                notes.append(f"no elements for {satellite.name} ({satellite.norad_id})")
        if constellation.name_prefixes and constellation.id not in matched_constellations:
            joined = ", ".join(constellation.name_prefixes)
            notes.append(f"no elements matched {constellation.id} name prefix {joined}")
    return vehicles, notes


def _search_vehicle(
    vehicle: Vehicle,
    target: AOI,
    start: datetime,
    end: datetime,
    step_seconds: int,
    user_max: float | None,
    min_sun: float,
    weather: SeriesCloudProvider | None,
) -> list[Opportunity]:
    samples = _sample_grid(vehicle.elements, target, start, end, step_seconds)
    if samples is None or len(samples) < 1:
        return []
    access = vehicle.constellation.access
    sensor = vehicle.constellation.sensor
    if access.model in {AccessModel.NADIR_SWATH, AccessModel.SIDE_LOOKING}:
        instants = _broadside_instants(
            vehicle, target, samples, start, end, step_seconds, user_max, min_sun
        )
    elif access.model in {AccessModel.STEERED, AccessModel.ABOVE_HORIZON}:
        instants = _steered_intervals(
            vehicle, target, samples, start, end, step_seconds, user_max, min_sun
        )
    else:
        assert_never(access.model)
    opportunities: list[Opportunity] = []
    for best, window_start, window_end in instants:
        cloud = None if weather is None else weather.probability(best.when, target.lat, target.lon)
        score, terms = score_sample(
            best,
            sensor,
            access,
            user_max_off_nadir_deg=user_max,
            min_sun_elevation_deg=min_sun,
            cloud_probability=cloud,
        )
        role, ring = planning_footprint(best, access, target.lat, target.lon)
        if window_end <= window_start:
            window_end = window_start + timedelta(seconds=1)
        age_days = (best.when - vehicle.elements.epoch).total_seconds() / 86400.0
        identifier = f"{vehicle.norad_id}-{best.when.strftime('%Y%m%dT%H%M%SZ')}"
        opportunities.append(
            Opportunity(
                id=identifier,
                satellite=vehicle.name,
                norad_id=vehicle.norad_id,
                constellation_id=vehicle.constellation.id,
                sensor=sensor.value,
                aoi_index=target.index,
                target_lat=target.lat,
                target_lon=target.lon,
                start=window_start,
                end=window_end,
                tca=best.when,
                off_nadir_deg=best.off_nadir_deg,
                incidence_deg=best.incidence_deg,
                elevation_deg=best.elevation_deg,
                azimuth_deg=best.azimuth_deg,
                roll_deg=best.roll_deg,
                squint_deg=best.squint_deg,
                sun_elevation_deg=best.sun_elevation_deg,
                range_km=best.range_km,
                cross_track_km=best.cross_track_km,
                along_track_km=best.along_track_km,
                look_side=best.look_side,
                cloud_probability=cloud,
                score=score,
                score_terms=terms,
                footprint=ring,
                footprint_role=role,
                elements_age_days=age_days,
                elements_epoch=vehicle.elements.epoch,
            )
        )
    return opportunities


def _broadside_instants(
    vehicle: Vehicle,
    target: AOI,
    samples: list[Sample],
    start: datetime,
    end: datetime,
    step_seconds: int,
    user_max: float | None,
    min_sun: float,
) -> list[tuple[Sample, datetime, datetime]]:
    found: list[tuple[Sample, datetime, datetime]] = []
    seen: list[datetime] = []
    access = vehicle.constellation.access
    sensor = vehicle.constellation.sensor
    for index in _range_minima(samples):
        refined = _refine_minimum_range(
            vehicle.elements, target, samples[index].when, step_seconds, start, end
        )
        if refined is None:
            continue
        if not _geometry_ok(refined, access, sensor, user_max, min_sun, apply_squint=False):
            continue
        if any(abs((refined.when - previous).total_seconds()) < 2 for previous in seen):
            continue
        seen.append(refined.when)
        window_start = _walk(
            vehicle.elements,
            target,
            refined.when,
            -1,
            step_seconds,
            start,
            end,
            lambda sample: _in_broadside(sample, access, sensor, user_max, min_sun),
        )
        window_end = _walk(
            vehicle.elements,
            target,
            refined.when,
            1,
            step_seconds,
            start,
            end,
            lambda sample: _in_broadside(sample, access, sensor, user_max, min_sun),
        ) + timedelta(seconds=1)
        found.append((refined, window_start, window_end))
    return found


def _steered_intervals(
    vehicle: Vehicle,
    target: AOI,
    samples: list[Sample],
    start: datetime,
    end: datetime,
    step_seconds: int,
    user_max: float | None,
    min_sun: float,
) -> list[tuple[Sample, datetime, datetime]]:
    access = vehicle.constellation.access
    sensor = vehicle.constellation.sensor
    visible = [
        index
        for index, sample in enumerate(samples)
        if _geometry_ok(sample, access, sensor, user_max, min_sun, apply_squint=True)
    ]
    found: list[tuple[Sample, datetime, datetime]] = []
    for group in _contiguous(visible):
        best = min(
            (samples[index] for index in group),
            key=lambda sample: _geometry_rank(sample, sensor, access),
        )
        refined = _refine_best(
            vehicle.elements,
            target,
            best.when,
            step_seconds,
            start,
            end,
            sensor,
            access,
            user_max,
            min_sun,
        )
        if refined is None:
            continue
        first = samples[group[0]].when
        last = samples[group[-1]].when
        window_start = _walk(
            vehicle.elements,
            target,
            first,
            -1,
            step_seconds,
            start,
            end,
            lambda sample: _geometry_ok(sample, access, sensor, user_max, min_sun, apply_squint=True),
        )
        window_end = _walk(
            vehicle.elements,
            target,
            last,
            1,
            step_seconds,
            start,
            end,
            lambda sample: _geometry_ok(sample, access, sensor, user_max, min_sun, apply_squint=True),
        ) + timedelta(seconds=1)
        found.append((refined, window_start, window_end))
    return found


def _sample_grid(
    elements: ElementSet,
    target: AOI,
    start: datetime,
    end: datetime,
    step_seconds: int,
) -> list[Sample] | None:
    samples: list[Sample] = []
    moment = start
    step = timedelta(seconds=step_seconds)
    while moment < end:
        sample = observe(elements, moment, target.lat, target.lon)
        if sample is None:
            return None
        samples.append(sample)
        moment += step
    return samples


def _range_minima(samples: list[Sample]) -> list[int]:
    found: list[int] = []
    for index in range(1, len(samples) - 1):
        current = samples[index]
        if current.elevation_deg <= 0.0:
            continue
        if (
            current.range_km <= samples[index - 1].range_km
            and current.range_km < samples[index + 1].range_km
        ):
            found.append(index)
    return found


def _refine_minimum_range(
    elements: ElementSet,
    target: AOI,
    center: datetime,
    step_seconds: int,
    start: datetime,
    end: datetime,
) -> Sample | None:
    best: Sample | None = None
    moment = max(start, center - timedelta(seconds=step_seconds))
    stop = min(end, center + timedelta(seconds=step_seconds) + timedelta(seconds=1))
    while moment < stop and moment < end:
        sample = observe(elements, moment, target.lat, target.lon)
        if sample is not None and (best is None or sample.range_km < best.range_km):
            best = sample
        moment += timedelta(seconds=1)
    return best


def _refine_best(
    elements: ElementSet,
    target: AOI,
    center: datetime,
    step_seconds: int,
    start: datetime,
    end: datetime,
    sensor: Sensor,
    access: AccessSpec,
    user_max: float | None,
    min_sun: float,
) -> Sample | None:
    best: Sample | None = None
    moment = max(start, center - timedelta(seconds=step_seconds))
    stop = min(end, center + timedelta(seconds=step_seconds) + timedelta(seconds=1))
    while moment < stop and moment < end:
        sample = observe(elements, moment, target.lat, target.lon)
        moment += timedelta(seconds=1)
        if sample is None or not _geometry_ok(sample, access, sensor, user_max, min_sun, apply_squint=True):
            continue
        rank = _geometry_rank(sample, sensor, access)
        if best is None or rank < _geometry_rank(best, sensor, access):
            best = sample
    return best


def _walk(
    elements: ElementSet,
    target: AOI,
    origin: datetime,
    direction: int,
    limit_steps: int,
    start: datetime,
    end: datetime,
    predicate: Callable[[Sample], bool],
) -> datetime:
    last = origin
    for _step in range(limit_steps):
        nxt = last + timedelta(seconds=direction)
        if nxt < start or nxt >= end:
            break
        sample = observe(elements, nxt, target.lat, target.lon)
        if sample is None or not predicate(sample):
            break
        last = nxt
    return last


def _geometry_ok(
    sample: Sample,
    access: AccessSpec,
    sensor: Sensor,
    user_max: float | None,
    min_sun: float,
    *,
    apply_squint: bool,
) -> bool:
    if access.min_elevation_deg <= 0.0:
        if sample.elevation_deg <= 0.0:
            return False
    elif sample.elevation_deg < access.min_elevation_deg:
        return False
    if user_max is not None and sample.off_nadir_deg > user_max:
        return False
    if sensor is Sensor.OPTICAL and sample.sun_elevation_deg < min_sun:
        return False
    model = access.model
    if model is AccessModel.NADIR_SWATH:
        half = (access.swath_km or 0.0) / 2.0
        return abs(sample.cross_track_km) <= half
    if model is AccessModel.SIDE_LOOKING:
        if not _on_look_side(sample, access) or not _incidence_inside(sample, access):
            return False
        if apply_squint and _squint_rejected(sample, access):
            return False
        return True
    if model is AccessModel.STEERED:
        if access.max_off_nadir_deg is not None and sample.off_nadir_deg > access.max_off_nadir_deg:
            return False
        if access.incidence_min_deg is not None and not _incidence_inside(sample, access):
            return False
        if apply_squint and _squint_rejected(sample, access):
            return False
        return True
    if model is AccessModel.ABOVE_HORIZON:
        return True
    assert_never(model)


def _in_broadside(
    sample: Sample,
    access: AccessSpec,
    sensor: Sensor,
    user_max: float | None,
    min_sun: float,
) -> bool:
    return _geometry_ok(
        sample, access, sensor, user_max, min_sun, apply_squint=True
    ) and abs(sample.along_track_km) <= BROADSIDE_GATE_KM


def _on_look_side(sample: Sample, access: AccessSpec) -> bool:
    if access.look_side == "right":
        return sample.cross_track_km > 0.0
    if access.look_side == "left":
        return sample.cross_track_km < 0.0
    return False


def _incidence_inside(sample: Sample, access: AccessSpec) -> bool:
    if access.incidence_min_deg is None or access.incidence_max_deg is None:
        return False
    return access.incidence_min_deg <= sample.incidence_deg <= access.incidence_max_deg


def _squint_rejected(sample: Sample, access: AccessSpec) -> bool:
    return access.max_squint_deg is not None and abs(sample.squint_deg) > access.max_squint_deg


def _geometry_rank(sample: Sample, sensor: Sensor, access: AccessSpec) -> tuple[float, float]:
    if sensor is Sensor.OPTICAL:
        return (sample.off_nadir_deg, -sample.elevation_deg)
    if sensor is Sensor.SAR:
        return (-incidence_quality(sample.incidence_deg, access), sample.range_km)
    if sensor is Sensor.RF:
        return (-sample.elevation_deg, sample.range_km)
    assert_never(sensor)


def _contiguous(indexes: list[int]) -> list[list[int]]:
    if not indexes:
        return []
    groups: list[list[int]] = [[indexes[0]]]
    for index in indexes[1:]:
        if index == groups[-1][-1] + 1:
            groups[-1].append(index)
        else:
            groups.append([index])
    return groups


def _age_notes(vehicles: Sequence[Vehicle], start: datetime) -> list[str]:
    notes: list[str] = []
    for vehicle in vehicles:
        age_days = (start - vehicle.elements.epoch).total_seconds() / 86400.0
        if abs(age_days) > 14.0:
            notes.append(
                f"elements for {vehicle.name} ({vehicle.norad_id}) are {age_days:.1f} days from the "
                "search start; SGP4 windows drift as a TLE ages"
            )
    return notes


def _unique_ids(opportunities: list[Opportunity]) -> list[Opportunity]:
    seen: dict[str, int] = {}
    unique: list[Opportunity] = []
    for opportunity in opportunities:
        count = seen.get(opportunity.id, 0) + 1
        seen[opportunity.id] = count
        if count == 1:
            unique.append(opportunity)
            continue
        unique.append(replace(opportunity, id=f"{opportunity.id}-{count}"))
    return unique


def _parse_sensors(sensors: Iterable[str] | None) -> frozenset[Sensor] | None:
    if sensors is None:
        return None
    found: list[Sensor] = []
    for item in sensors:
        if isinstance(item, Sensor):
            found.append(item)
            continue
        try:
            found.append(Sensor(str(item)))
        except ValueError as exc:
            raise PassplanError("unknown sensor; use optical, sar or rf") from exc
    if not found:
        raise PassplanError("sensor list is empty")
    return frozenset(found)


def _aware(moment: datetime) -> datetime:
    if moment.tzinfo is None or moment.tzinfo.utcoffset(moment) is None:
        raise PassplanError("timestamps must be timezone-aware")
    return moment.astimezone(UTC)


def _targets(aoi: str | dict[str, Any] | Sequence[AOI]) -> list[AOI]:
    if isinstance(aoi, (str, dict)):
        return load_aois(aoi)
    targets = list(aoi)
    if not targets or any(not isinstance(item, AOI) for item in targets):
        raise PassplanError("AOI sequence must contain AOI records")
    return targets
