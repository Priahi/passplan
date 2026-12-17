"""MCP initialize, tool listing and both tools, framed on stdio."""

import io
import json
from datetime import timedelta

from tests.support import EPOCH, omm

from passplan.mcp.server import handle_message, read_message, serve_stdio, write_message
from passplan.orbit.elements import parse_elements
from passplan.orbit.propagate import propagate


def test_malformed_json_returns_an_error():
    stdin = io.BytesIO(b"not-json\n")
    stdout = io.BytesIO()
    serve_stdio(stdin, stdout)
    stdout.seek(0)
    response = read_message(stdout)
    assert response["error"]["code"] == -32700


def test_initialize_and_tool_list():
    init = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "passplan"
    assert init["result"]["protocolVersion"]
    listed = handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {tool["name"] for tool in listed["result"]["tools"]}
    assert names == {"opportunities", "explain"}
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_tools_roundtrip_over_stdio(tmp_path):
    catalog_dir = tmp_path / "catalog"
    catalog_dir.mkdir()
    (catalog_dir / "example-optical.yaml").write_text(
        """
id: example-optical
name: Example optical
operator: example
sensor: optical
licence: Synthetic.
licence_url: https://parsariahi.com
source_url: https://parsariahi.com
source_note: Synthetic.
revisit_note: Synthetic.
modality_note: Synthetic.
name_prefixes: []
access:
  model: nadir_swath
  swath_km: 290
  reference_altitude_km: 630
satellites:
  - name: EXAMPLE-OPTICAL
    norad_id: 99001
    status: catalogued
""",
        encoding="utf-8",
    )
    elements = parse_elements(json.dumps([omm()]))
    moment = EPOCH + timedelta(hours=1)
    state = propagate(elements[0], moment)
    arguments = {
        "aoi": {"type": "Point", "coordinates": [state.lon_deg, state.lat_deg]},
        "start": (moment - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": (moment + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elements": json.dumps([omm()]),
        "sensors": ["optical"],
        "min_sun_elevation_deg": -90,
        "step_seconds": 20,
        "catalog_dir": str(catalog_dir),
    }
    request = {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {"name": "opportunities", "arguments": arguments},
    }
    stdin = io.BytesIO()
    write_message(stdin, request)
    stdin.seek(0)
    stdout = io.BytesIO()
    serve_stdio(stdin, stdout)
    stdout.seek(0)
    response = read_message(stdout)
    assert response["id"] == 7
    assert response["result"]["isError"] is False
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["opportunities"]
    explain = handle_message(
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "explain",
                "arguments": {"opportunity": payload["opportunities"][0]},
            },
        }
    )
    assert "Score" in explain["result"]["content"][0]["text"]
