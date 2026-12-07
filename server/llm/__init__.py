"""server/llm — the LLM interface (V1.0.4).

Claude, ChatGPT or any other assistant reads a driver's own Garage16 data with a personal key:
lap lists, one lap as a compact table, two laps compared corner by corner, a session's stints, a
leaderboard. Two doors to the same tools:

  * REST under /api/v1/llm/... (an OpenAPI description for GPT actions and scripts),
  * MCP (Model Context Protocol, JSON-RPC over HTTP) at /api/v1/llm/mcp — Claude Desktop, Claude
    Code, claude.ai connectors and other MCP clients.

Light on the connection by design: nothing is pushed, an assistant asks for what it needs; numbers are
pre-computed on the server (corner table, sector deltas, where time is lost) instead of raw 50 Hz
samples; channel tables are resampled on a distance grid (20 m by default, at most 600 rows),
rounded per unit and sent as CSV text; responses above 1 KB are gzip-compressed when the client
accepts it. See access.py for who may use it, digest.py for the data, mcp.py for the protocol.
"""
