"""MCP (Model Context Protocol) over Streamable HTTP — the small part of it an assistant needs.

Stateless and dependency-free: every POST carries one JSON-RPC message and gets one JSON answer
(`application/json`, no SSE stream, no session id). That is allowed by the transport (a server may
answer a request with a single JSON object) and costs the NAS nothing between calls: no open
connection waits for server pushes, so GET answers 405.

Methods: initialize, ping, tools/list, tools/call; notifications (initialized, cancelled) get 202.
Tool errors (a lap that does not exist, a wrong channel) come back as a result with isError=true, so
the assistant can read them and try again; protocol errors as JSON-RPC errors.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from server.core.models import Driver
from server.llm import digest

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
LATEST = PROTOCOL_VERSIONS[0]

INSTRUCTIONS = (
    "Garage16 holds the user's laps from Le Mans Ultimate (LMU): lap times, sectors, validity and "
    "telemetry. Start with garage16_overview, then list_laps for lap ids. For coaching, compare_laps "
    "against reference='garage16_best' (fastest lap on Garage16 in the same car) or 'my_best' and read "
    "the corner table and delta_by_segment; for set-up work use setup_data (one lap or a stint); fetch "
    "lap_telemetry only for the stretch you need (mode='minmax' keeps peaks) "
    "(start_m/end_m) — it is the largest answer. Lap times are seconds, distances metres from the "
    "start/finish line, speeds km/h, pedals %. Positive delta = lap A slower. Invalid, waiting, not scored and measured laps can be analysed too; "
    "counts=false marks them: never call such a time a best."
)


def _int(props: dict, name: str, desc: str, minimum: int = 1, maximum: Optional[int] = None) -> None:
    schema: Dict[str, Any] = {"type": "integer", "description": desc, "minimum": minimum}
    if maximum is not None:
        schema["maximum"] = maximum
    props[name] = schema


def _tool(name: str, description: str, properties: dict, required=(), handler: Callable = None) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": list(required),
                        "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
        "_handler": handler,
    }


def _tools() -> Dict[str, dict]:
    p_lap: dict = {}
    _int(p_lap, "lap_id", "Lap id (from list_laps).")

    p_list: dict = {
        "track": {"type": "string", "description": "Part of the track name, e.g. 'spa' or 'le mans'."},
        "car": {"type": "string", "description": "Part of the car model, e.g. '499p' or 'gt3'."},
        "valid_only": {"type": "boolean", "description": "Only valid laps (the column scoring says which of them count)."},
        "validity": {"type": "string", "enum": ["all", "valid", "invalid"], "description": "All laps (default), only valid or only invalid ones."},
    }
    _int(p_list, "limit", "How many (default 20, max 100).", 1, 100)
    _int(p_list, "before_id", "Paging: laps older than this id (next_before_id of the previous call).")

    p_tel = dict(p_lap)
    p_tel.update({
        "channels": {"type": "array", "items": {"type": "string"},
                     "description": "Channel keys (list_channels). Default: speed, throttle, brake, steering, gear, rpm, lat_g, long_g. "
                                    "pos_x, pos_y (height), pos_z: the car's world position in metres, for lines and maps. "
                                    "The answer's position.mirrored says whether to negate pos_x when drawing (x right, z up)."},
        "step_m": {"type": "number", "minimum": 1, "maximum": 20, "description": "Distance between rows in metres (1–20, default 20)."},
        "start_m": {"type": "number", "minimum": 0, "description": "Only this stretch: first metre."},
        "end_m": {"type": "number", "minimum": 0, "description": "Only this stretch: last metre."},
    })
    _int(p_tel, "max_rows", "Upper bound for rows (default and max 600).", 20, 600)
    p_tel["mode"] = {"type": "string", "enum": ["sample", "minmax"],
                     "description": "minmax: also <key>_min/<key>_max per row from the raw 50 Hz samples (peaks between rows kept)."}

    p_setup: dict = {"lap_ids": {"type": "array", "items": {"type": "integer", "minimum": 1}, "minItems": 1, "maxItems": 20,
                                 "description": "One lap or a stint (up to 20 laps, same track and car)."}}

    p_cmp: dict = {}
    _int(p_cmp, "lap_a", "The lap to judge.")
    _int(p_cmp, "lap_b", "The lap to compare with (or use reference).")
    p_cmp.update({
        "reference": {"type": "string", "enum": list(digest.REFERENCE_KINDS),
                      "description": "Instead of lap_b: fastest lap on Garage16, in your teams, or your own best."},
        "scope": {"type": "string", "enum": ["model", "class"], "description": "Reference in the same car model (default) or class."},
        "segment_m": {"type": "number", "minimum": 25, "maximum": 1000, "description": "Length of delta_by_segment pieces (default 100)."},
    })

    p_board: dict = {
        "track": {"type": "string", "description": "Track name or part of it."},
        "car_class": {"type": "string", "description": "Hypercar, LMP2, LMP3, GTE, GT3, NASCAR …"},
        "car": {"type": "string", "description": "Exact car model, instead of car_class."},
    }
    _int(p_board, "limit", "Entries (default 10, max 50).", 1, 50)

    tools = [
        _tool("garage16_overview", "Who you are on Garage16 and what you have driven: per track and car the lap "
              "count and best lap that counts (with its id).", {}, (), lambda db, d, a: digest.overview(db, d)),
        _tool("list_laps", "Your laps, newest first, with times, sectors, validity and why a lap does not count (invalid, in review, not scored, measured time).", p_list, (),
              lambda db, d, a: digest.list_laps(db, d, **a)),
        _tool("lap_summary", "One lap: times, conditions, why it is (in)valid, per-lap figures (fuel, tyres, "
              "top speed …) and the channels its telemetry holds.", p_lap, ("lap_id",),
              lambda db, d, a: digest.lap_summary(db, d, a["lap_id"])),
        _tool("lap_telemetry", "One lap's telemetry as CSV on a distance grid (dist_m, time_s, then the channels). "
              "Largest answer — ask for a stretch with start_m/end_m when you can.", p_tel, ("lap_id",),
              lambda db, d, a: digest.lap_telemetry(db, d, a.pop("lap_id"), **a)),
        _tool("compare_laps", "Lap A vs lap B or a reference: sector deltas, a corner table (entry/minimum/exit "
              "speed, brake and throttle points, coasting) for both laps, the biggest gain and loss, and the "
              "delta along the lap.", p_cmp, ("lap_a",),
              lambda db, d, a: digest.compare_laps(db, d, a.pop("lap_a"), **a)),
        _tool("setup_data", "Setup figures from EVERY sample (50 Hz, time-weighted) of one lap or a stint: tyre "
              "temperatures inner/middle/outer (overall and in corners) with spread, pressures, dynamic camber, loads, "
              "wear per lap; brake temperatures, lock-ups and wheelspin; ride height (min/p1/p5, above 200 / below "
              "120 km/h), suspension travel, damper velocity histograms (bump/rebound, low/high speed); front−rear "
              "slip balance per corner in entry/mid/exit; engine temperatures; the settings LMU reports (brake bias, "
              "ARB, TC, ABS, engine map). session_note = the driver's own set-up name and text for the session "
              "(set-up diary), null when there is none. Data only, no advice.", p_setup, ("lap_ids",),
              lambda db, d, a: digest.setup_data(db, d, a["lap_ids"])),
        _tool("stint_session", "The session a lap belongs to: stints, pit stops, tyre sets, fuel and every "
              "lap's figures, and session_note (the driver's set-up name and text, null when none).", p_lap, ("lap_id",), lambda db, d, a: digest.stint_session(db, d, a["lap_id"])),
        _tool("leaderboard", "Public leaderboard of a track: best valid lap per driver, by class or car model.",
              p_board, ("track",), lambda db, d, a: digest.leaderboard(db, **a)),
        _tool("list_tracks", "Tracks and classes with valid laps on this server.", {}, (),
              lambda db, d, a: digest.tracks(db)),
        _tool("list_channels", "Every telemetry channel key with label and unit.", {}, (),
              lambda db, d, a: digest.channels()),
    ]
    return {t["name"]: t for t in tools}


TOOLS = _tools()


def tool_list() -> list:
    return [{k: v for k, v in tool.items() if not k.startswith("_")} for tool in TOOLS.values()]


def call_tool(db: Session, driver: Driver, name: str, arguments: Optional[dict]) -> dict:
    """Runs a tool; returns the MCP CallToolResult."""
    tool = TOOLS.get(name)
    if tool is None:
        raise KeyError(name)
    args = dict(arguments or {})
    allowed = set(tool["inputSchema"]["properties"])
    unknown = [k for k in args if k not in allowed]
    missing = [k for k in tool["inputSchema"]["required"] if args.get(k) is None]
    if unknown or missing:
        text = (f"Unknown argument(s): {', '.join(unknown)}. " if unknown else "") + \
               (f"Missing: {', '.join(missing)}." if missing else "")
        return {"content": [{"type": "text", "text": text.strip()}], "isError": True}
    args = {k: v for k, v in args.items() if v is not None}
    try:
        data = tool["_handler"](db, driver, args)
    except HTTPException as exc:
        return {"content": [{"type": "text", "text": str(exc.detail)}], "isError": True}
    except (TypeError, ValueError) as exc:
        return {"content": [{"type": "text", "text": f"Bad arguments: {exc}"}], "isError": True}
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)
    return {"content": [{"type": "text", "text": text}]}


def _error(msg_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle(db: Session, driver: Driver, message: Any, server_version: str) -> Optional[dict]:
    """One JSON-RPC message -> the answer, or None for a notification / response (HTTP 202)."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, -32600, "Invalid Request: expected one JSON-RPC 2.0 object (no batches).")
    method = message.get("method")
    if "id" not in message or message.get("id") is None:
        return None     # notification (notifications/initialized, notifications/cancelled) or a response
    msg_id = message["id"]
    params = message.get("params") or {}
    if not isinstance(method, str):
        return _error(msg_id, -32600, "Invalid Request: method missing.")
    if method == "initialize":
        asked = params.get("protocolVersion") if isinstance(params, dict) else None
        version = asked if asked in PROTOCOL_VERSIONS else LATEST
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "garage16", "title": "Garage16 (Le Mans Ultimate telemetry)", "version": server_version},
            "instructions": INSTRUCTIONS,
        }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": tool_list()}}
    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return _error(msg_id, -32602, "Invalid params: name is required.")
        arguments = params.get("arguments")
        if arguments is not None and not isinstance(arguments, dict):
            return _error(msg_id, -32602, "Invalid params: arguments must be an object.")
        try:
            result = call_tool(db, driver, params["name"], arguments)
        except KeyError:
            return _error(msg_id, -32602, f"Unknown tool: {params['name']}")
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}
    if method in ("resources/list", "prompts/list"):
        key = "resources" if method.startswith("resources") else "prompts"
        return {"jsonrpc": "2.0", "id": msg_id, "result": {key: []}}
    return _error(msg_id, -32601, f"Method not found: {method}")
