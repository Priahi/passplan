"""stdio MCP server with two tools: opportunities and explain.

The framing is Content-Length, as in the Model Context Protocol. A single
JSON line is also accepted so a caller can poke the server without a header.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, BinaryIO

from passplan import __version__
from passplan.catalog.load import load_catalog
from passplan.explain import explain_from_plan, explain_opportunity
from passplan.models import PassplanError
from passplan.planner import find_opportunities
from passplan.util import parse_time
from passplan.weather.clouds import SeriesCloudProvider, parse_cloud_document

PROTOCOL_VERSION = "2024-11-05"


def serve_stdio(stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> None:
    incoming = stdin if stdin is not None else sys.stdin.buffer
    outgoing = stdout if stdout is not None else sys.stdout.buffer
    while True:
        try:
            message = read_message(incoming)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            write_message(outgoing, _error(None, -32700, f"could not read message: {exc}"))
            continue
        if message is None:
            return
        response = handle_message(message)
        if response is not None:
            write_message(outgoing, response)


def handle_message(message: Any) -> dict[str, Any] | None:
    if not isinstance(message, dict):
        return _error(None, -32600, "request must be a JSON object")
    method = message.get("method")
    msg_id = message.get("id")
    if method in {"notifications/initialized", "notifications/cancelled"} or (
        method is not None and str(method).startswith("notifications/")
    ):
        return None
    if msg_id is None and method is None:
        return None
    raw_params = message.get("params")
    params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
    if method == "initialize":
        return _result(
            msg_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "passplan", "version": __version__},
            },
        )
    if method == "ping":
        return _result(msg_id, {})
    if method == "tools/list":
        return _result(msg_id, {"tools": _tool_definitions()})
    if method == "tools/call":
        return _result(msg_id, _call_tool(params))
    return _error(msg_id, -32601, f"unknown method {method!r}")


def read_message(stream: BinaryIO) -> Any | None:
    line = stream.readline()
    if line == b"":
        return None
    if line.lower().startswith(b"content-length:"):
        length = int(line.split(b":", 1)[1].strip())
        while True:
            header = stream.readline()
            if header in (b"\r\n", b"\n", b""):
                break
        body = stream.read(length)
        return json.loads(body.decode("utf-8"))
    return json.loads(line.decode("utf-8"))


def write_message(stream: BinaryIO, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode("utf-8")
    stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    stream.flush()


def _call_tool(params: dict[str, Any]) -> dict[str, Any]:
    name = params.get("name")
    raw_arguments = params.get("arguments")
    arguments: dict[str, Any] = raw_arguments if isinstance(raw_arguments, dict) else {}
    try:
        if name == "opportunities":
            text = json.dumps(_opportunities(arguments), indent=2)
        elif name == "explain":
            text = _explain(arguments)
        else:
            return _tool_error(f"unknown tool {name!r}")
    except (PassplanError, KeyError, TypeError, ValueError) as exc:
        return _tool_error(str(exc))
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _opportunities(arguments: dict[str, Any]) -> dict[str, Any]:
    if "aoi" not in arguments or "elements" not in arguments:
        raise PassplanError("opportunities requires aoi and elements")
    weather = None
    if arguments.get("weather"):
        samples, attribution = parse_cloud_document(arguments["weather"])
        weather = SeriesCloudProvider(samples, attribution)
    catalog = None
    catalog_dir = arguments.get("catalog_dir")
    if catalog_dir:
        catalog = load_catalog(Path(str(catalog_dir)))
    result = find_opportunities(
        arguments["aoi"],
        parse_time(str(arguments["start"])),
        parse_time(str(arguments["end"])),
        str(arguments["elements"]),
        catalog,
        sensors=arguments.get("sensors"),
        max_off_nadir_deg=arguments.get("max_off_nadir_deg"),
        min_sun_elevation_deg=float(arguments.get("min_sun_elevation_deg", 5.0)),
        step_seconds=int(arguments.get("step_seconds", 15)),
        weather=weather,
        include_retired=bool(arguments.get("include_retired", False)),
    )
    return result.to_dict()


def _explain(arguments: dict[str, Any]) -> str:
    if isinstance(arguments.get("opportunity"), dict):
        return explain_opportunity(arguments["opportunity"])
    if isinstance(arguments.get("result"), dict) and arguments.get("id"):
        return explain_from_plan(arguments["result"], str(arguments["id"]))
    raise PassplanError("explain requires opportunity, or result and id")


def _tool_definitions() -> list[dict[str, Any]]:
    return [
        {
            "name": "opportunities",
            "description": (
                "List imaging-opportunity windows for an AOI. Elements are TLE text "
                "or CelesTrak GP JSON. The call does not use the network."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "aoi": {"type": "object"},
                    "start": {"type": "string"},
                    "end": {"type": "string"},
                    "elements": {"type": "string"},
                    "sensors": {"type": "array", "items": {"type": "string"}},
                    "max_off_nadir_deg": {"type": "number"},
                    "min_sun_elevation_deg": {"type": "number"},
                    "step_seconds": {"type": "integer"},
                    "catalog_dir": {"type": "string"},
                    "weather": {"type": "object"},
                    "include_retired": {"type": "boolean"},
                },
                "required": ["aoi", "start", "end", "elements"],
            },
        },
        {
            "name": "explain",
            "description": "Explain the score terms and limits of one opportunity.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "opportunity": {"type": "object"},
                    "result": {"type": "object"},
                    "id": {"type": "string"},
                },
            },
        },
    ]


def _result(msg_id: object, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}
