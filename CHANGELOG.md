# Changelog

## 0.1.0 - 2026-12-17

First public release.

- Rank optical, SAR, and RF imaging opportunities from TLE and OMM element sets.
- Keep passes inside the published swath, incidence, squint, and off-nadir limits.
- Score each pass from geometry, Sun elevation, and cloud cover when a forecast is available.
- Download GP elements from CelesTrak, one catalog number per request.
- Read hourly cloud cover from Open-Meteo or from a JSON file.
- Export GeoJSON, CSV, ICS, and local feasibility bodies for ICEYE, Umbra, and the Sensor Tasking API.
- Serve `opportunities` and `explain` on stdio as an MCP server.
