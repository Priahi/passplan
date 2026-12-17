"""Builders for synthetic element sets used by the tests."""

from __future__ import annotations

from datetime import UTC, datetime

from passplan.models import (
    AccessModel,
    AccessSpec,
    Catalog,
    Constellation,
    Satellite,
    Sensor,
)

EPOCH = datetime(2026, 6, 1, tzinfo=UTC)


def omm(
    *,
    name: str = "EXAMPLE-OPTICAL",
    norad: int = 99001,
    inclination: float = 97.4,
    raan: float = 20.0,
    mean_anomaly: float = 15.0,
    mean_motion: float = 14.8,
    epoch: str = "2026-06-01T00:00:00.000000",
) -> dict[str, object]:
    return {
        "OBJECT_NAME": name,
        "OBJECT_ID": "2026-001A",
        "EPOCH": epoch,
        "MEAN_MOTION": mean_motion,
        "ECCENTRICITY": 0.0001,
        "INCLINATION": inclination,
        "RA_OF_ASC_NODE": raan,
        "ARG_OF_PERICENTER": 0.0,
        "MEAN_ANOMALY": mean_anomaly,
        "NORAD_CAT_ID": norad,
        "BSTAR": 0.0,
        "MEAN_MOTION_DOT": 0.0,
        "MEAN_MOTION_DDOT": 0.0,
        "CLASSIFICATION_TYPE": "U",
        "EPHEMERIS_TYPE": 0,
        "ELEMENT_SET_NO": 1,
        "REV_AT_EPOCH": 1,
    }


def constellation(
    *,
    cid: str,
    sensor: Sensor,
    access: AccessSpec,
    norad: int,
    name: str,
    status: str = "catalogued",
    prefixes: tuple[str, ...] = (),
) -> Constellation:
    return Constellation(
        id=cid,
        name=name,
        operator="example",
        sensor=sensor,
        licence="Synthetic example. Not a real satellite.",
        licence_url="https://parsariahi.com",
        source_url="https://parsariahi.com",
        source_note="Synthetic constellation used by tests.",
        revisit_note="Not a real repeat cycle.",
        modality_note="Synthetic.",
        access=access,
        satellites=(
            Satellite(name=name, norad_id=norad, cospar_id="2026-001A", status=status, note="synthetic"),
        ),
        name_prefixes=prefixes,
    )


def optical_constellation(norad: int = 99001, name: str = "EXAMPLE-OPTICAL", swath_km: float = 290) -> Constellation:
    return constellation(
        cid="example-optical",
        sensor=Sensor.OPTICAL,
        access=AccessSpec(
            model=AccessModel.NADIR_SWATH,
            swath_km=swath_km,
            reference_altitude_km=630,
        ),
        norad=norad,
        name=name,
    )


def sar_constellation(norad: int = 99002, name: str = "EXAMPLE-SAR") -> Constellation:
    return constellation(
        cid="example-sar",
        sensor=Sensor.SAR,
        access=AccessSpec(
            model=AccessModel.SIDE_LOOKING,
            look_side="right",
            swath_km=250,
            incidence_min_deg=29.1,
            incidence_max_deg=46.0,
            max_squint_deg=0.6,
            reference_altitude_km=630,
        ),
        norad=norad,
        name=name,
    )


def steered_sar_constellation(norad: int = 99004, name: str = "EXAMPLE-STEERED-SAR") -> Constellation:
    return constellation(
        cid="example-steered-sar",
        sensor=Sensor.SAR,
        access=AccessSpec(
            model=AccessModel.STEERED,
            scene_km=5,
            incidence_min_deg=10,
            incidence_max_deg=50,
            incidence_prefer_min_deg=20,
            incidence_prefer_max_deg=40,
            max_squint_deg=45,
        ),
        norad=norad,
        name=name,
    )


def rf_constellation(norad: int = 99003, name: str = "EXAMPLE-RF", prefixes: tuple[str, ...] = ()) -> Constellation:
    return constellation(
        cid="example-rf",
        sensor=Sensor.RF,
        access=AccessSpec(model=AccessModel.ABOVE_HORIZON, min_elevation_deg=0),
        norad=norad,
        name=name,
        prefixes=prefixes,
    )


def catalog(*constellations: Constellation) -> Catalog:
    return Catalog(constellations)
