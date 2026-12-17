"""Command line for finding passes and writing them out."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from passplan.catalog.load import load_catalog
from passplan.explain import explain_from_plan, explain_opportunity
from passplan.export.formats import EXPORT_FORMATS, export_document
from passplan.geometry.aoi import load_aois
from passplan.mcp.server import serve_stdio
from passplan.models import Catalog, PassplanError, PlanResult
from passplan.orbit.elements import parse_elements
from passplan.orbit.fetch import celestrak_gp_urls, fetch_element_sets
from passplan.planner import find_opportunities
from passplan.util import parse_time
from passplan.weather.clouds import (
    SeriesCloudProvider,
    load_cloud_file,
    open_meteo_provider,
)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "func", None)
    if handler is None:
        parser.print_help()
        return 2
    try:
        return int(handler(args))
    except PassplanError as exc:
        print(f"passplan: {exc}", file=sys.stderr)
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="passplan",
        description=(
            "Find which optical, SAR and RF satellites can image a place, "
            "and how good the geometry is."
        ),
    )
    sub = parser.add_subparsers(dest="command")

    find = sub.add_parser("find", help="list imaging opportunities")
    find.add_argument("--aoi", required=True, help="GeoJSON point, polygon, feature, or collection")
    find.add_argument("--from", dest="start", required=True, help="window start, UTC; a bare date is 00:00")
    find.add_argument("--to", dest="end", required=True, help="window end, UTC, not included")
    find.add_argument("--elements", help="TLE text or CelesTrak GP JSON file")
    find.add_argument("--fetch", action="store_true", help="download GP elements from CelesTrak")
    find.add_argument("--group", help="CelesTrak group name used with --fetch")
    find.add_argument("--norad", help="comma-separated NORAD ids to fetch or keep")
    find.add_argument("--catalog", help="directory of constellation YAML files")
    find.add_argument("--sensors", help="comma-separated subset: optical,sar,rf")
    find.add_argument("--max-offnadir", type=float, dest="max_off_nadir", help="extra off-nadir cap, degrees")
    find.add_argument("--min-sun", type=float, default=5.0, help="minimum Sun elevation for optical, degrees")
    find.add_argument("--step", type=int, default=15, help="coarse sample step, seconds")
    find.add_argument("--weather-file", help="cloud-cover JSON (Open-Meteo hourly or samples)")
    find.add_argument("--weather", choices=("open-meteo",), help="fetch hourly cloud cover from Open-Meteo")
    find.add_argument("--include-retired", action="store_true", help="keep satellites marked retired")
    find.add_argument("--format", choices=("table", "json"), default="table", help="stdout shape")
    find.add_argument("-o", "--output", help="also write the JSON plan to this path")
    find.set_defaults(func=cmd_find)

    export = sub.add_parser("export", help="write a plan as GeoJSON, CSV, ICS or a request body")
    export.add_argument("--input", required=True, help="JSON plan from passplan find -o")
    export.add_argument("--format", required=True, choices=EXPORT_FORMATS, help="output format")
    export.add_argument("-o", "--output", help="write here instead of stdout")
    export.set_defaults(func=cmd_export)

    explain = sub.add_parser("explain", help="explain one opportunity")
    explain.add_argument("--input", required=True, help="JSON plan from passplan find -o")
    explain.add_argument("--id", help="opportunity id; required when the plan has several")
    explain.set_defaults(func=cmd_explain)

    catalog = sub.add_parser("catalog", help="inspect the bundled catalogue")
    catalog_sub = catalog.add_subparsers(dest="catalog_command", required=True)
    listing = catalog_sub.add_parser("list", help="list constellations")
    listing.add_argument("--catalog", help="directory of constellation YAML files")
    listing.set_defaults(func=cmd_catalog_list)

    fetch = sub.add_parser("fetch-elements", help="download public GP elements from CelesTrak")
    fetch.add_argument("--norad", help="comma-separated NORAD ids; one CelesTrak request each")
    fetch.add_argument("--group", help="CelesTrak group name, for example resource")
    fetch.add_argument("--format", choices=("json", "tle"), default="json", help="element text to write")
    fetch.add_argument("--dry-run", action="store_true", help="print the URL or URLs and do not download")
    fetch.add_argument("-o", "--output", help="write the elements here instead of stdout")
    fetch.set_defaults(func=cmd_fetch)

    mcp = sub.add_parser("mcp", help="Model Context Protocol server")
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    serve = mcp_sub.add_parser("serve", help="serve opportunities and explain on stdio")
    serve.set_defaults(func=cmd_mcp)

    return parser


def cmd_find(args: argparse.Namespace) -> int:
    catalog = load_catalog(Path(args.catalog) if args.catalog else None)
    sensors = _split(args.sensors)
    norad_ids = _norad_list(args.norad) if args.norad else None
    texts: list[str] = []
    if args.elements:
        texts.append(_read_text(args.elements))
    if args.fetch:
        texts.append(_fetch_for_find(args, catalog, sensors, norad_ids))
    if not texts:
        raise PassplanError("pass --elements, or --fetch to download public GP data")
    elements = []
    for text in texts:
        elements.extend(parse_elements(text))
    start = _user_time(args.start)
    end = _user_time(args.end)
    aoi_text = _read_text(args.aoi)
    weather = _weather(args, aoi_text, start, end)
    result = find_opportunities(
        aoi_text,
        start,
        end,
        elements,
        catalog,
        sensors=sensors,
        max_off_nadir_deg=args.max_off_nadir,
        min_sun_elevation_deg=args.min_sun,
        step_seconds=args.step,
        weather=weather,
        include_retired=args.include_retired,
        norad_ids=norad_ids,
    )
    document = result.to_dict()
    if args.output:
        _write_text(args.output, json.dumps(document, indent=2) + "\n")
    if args.format == "json":
        json.dump(document, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        _print_table(result)
    sys.stdout.flush()
    for note in result.notes:
        print(f"note: {note}", file=sys.stderr)
    for credit in result.attribution:
        print(credit, file=sys.stderr)
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    document = _read_json_object(args.input)
    text = export_document(document, args.format)
    if args.output:
        _write_text(args.output, text)
    else:
        sys.stdout.write(text)
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    document = _read_json_object(args.input)
    if args.id:
        text = explain_from_plan(document, args.id)
    else:
        rows = document.get("opportunities")
        if not isinstance(rows, list) or not rows:
            raise PassplanError("plan has no opportunities to explain")
        if len(rows) != 1:
            raise PassplanError("pass --id when the plan has more than one opportunity")
        text = explain_opportunity(rows[0])
    sys.stdout.write(text)
    return 0


def cmd_catalog_list(args: argparse.Namespace) -> int:
    catalog = load_catalog(Path(args.catalog) if args.catalog else None)
    print(f"{'id':<16} {'sensor':<8} {'access':<16} name")
    for constellation in catalog.constellations:
        print(
            f"{constellation.id:<16} {constellation.sensor.value:<8} "
            f"{constellation.access.model.value:<16} {constellation.name}"
        )
        if constellation.satellites:
            for satellite in constellation.satellites:
                norad = "-" if satellite.norad_id is None else str(satellite.norad_id)
                print(f"  {satellite.name:<22} {norad:<8} {satellite.status}")
        if constellation.name_prefixes:
            print(f"  name prefix: {', '.join(constellation.name_prefixes)}")
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    urls = _fetch_urls(args.norad, args.group, args.format)
    if args.dry_run:
        print("\n".join(urls))
        return 0
    text = fetch_element_sets(urls, fmt=args.format)
    if not text.endswith("\n"):
        text += "\n"
    if args.output:
        _write_text(args.output, text)
    else:
        sys.stdout.write(text)
    return 0


def cmd_mcp(_args: argparse.Namespace) -> int:
    serve_stdio()
    return 0


def _fetch_for_find(
    args: argparse.Namespace,
    catalog: Catalog,
    sensors: list[str] | None,
    norad_ids: list[int] | None,
) -> str:
    if args.group:
        urls = celestrak_gp_urls(group=args.group, fmt="json")
    else:
        chosen = list(norad_ids or [])
        if not chosen:
            for constellation in catalog.constellations:
                if sensors is not None and constellation.sensor.value not in sensors:
                    continue
                for satellite in constellation.satellites:
                    if satellite.norad_id is not None and satellite.status != "retired":
                        chosen.append(satellite.norad_id)
        if not chosen:
            raise PassplanError("no NORAD ids to fetch; pass --norad or --group")
        urls = celestrak_gp_urls(norad_ids=chosen, fmt="json")
    return fetch_element_sets(urls, fmt="json")


def _fetch_urls(norad: str | None, group: str | None, fmt: str) -> list[str]:
    if norad and group:
        raise PassplanError("pass either --norad or --group")
    if norad:
        return celestrak_gp_urls(norad_ids=_norad_list(norad), fmt=fmt)
    if group:
        return celestrak_gp_urls(group=group, fmt=fmt)
    raise PassplanError("pass --norad or --group")


def _weather(
    args: argparse.Namespace,
    aoi_text: str,
    start: datetime,
    end: datetime,
) -> SeriesCloudProvider | None:
    if args.weather_file and args.weather:
        raise PassplanError("pass either --weather-file or --weather, not both")
    if args.weather_file:
        return load_cloud_file(Path(args.weather_file))
    if args.weather == "open-meteo":
        target = load_aois(aoi_text)[0]
        return open_meteo_provider(target.lat, target.lon, start, end)
    return None


def _print_table(result: PlanResult) -> None:
    rows = result.opportunities
    if not rows:
        print("no imaging opportunities in this window")
        return
    header = (
        f"{'satellite':<22} {'sensor':<8} {'tca':<20} "
        f"{'off':>6} {'inc':>6} {'sun':>6} {'cloud':>6} {'score':>6}"
    )
    print(header)
    for item in rows:
        cloud = "-" if item.cloud_probability is None else f"{item.cloud_probability:.2f}"
        print(
            f"{item.satellite:<22} {item.sensor:<8} {item.tca.strftime('%Y-%m-%dT%H:%M:%SZ'):<20} "
            f"{item.off_nadir_deg:6.1f} {item.incidence_deg:6.1f} {item.sun_elevation_deg:6.1f} "
            f"{cloud:>6} {item.score:6.2f}"
        )


def _split(value: str | None) -> list[str] | None:
    if not value:
        return None
    parts = [item.strip() for item in value.split(",") if item.strip()]
    if not parts:
        raise PassplanError("sensor list is empty")
    return parts


def _norad_list(value: str) -> list[int]:
    try:
        return [int(item.strip()) for item in value.split(",") if item.strip()]
    except ValueError as exc:
        raise PassplanError("--norad must be a comma-separated list of integers") from exc


def _read_text(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise PassplanError(f"could not read {path}: {detail}") from exc


def _write_text(path: str, text: str) -> None:
    try:
        Path(path).write_text(text, encoding="utf-8")
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise PassplanError(f"could not write {path}: {detail}") from exc


def _read_json_object(path: str) -> dict[str, Any]:
    try:
        payload = json.loads(_read_text(path))
    except json.JSONDecodeError as exc:
        raise PassplanError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise PassplanError(f"{path} must contain a JSON object")
    return payload


def _user_time(value: str) -> datetime:
    try:
        return parse_time(value)
    except ValueError as exc:
        raise PassplanError(f"could not parse timestamp {value!r}") from exc
