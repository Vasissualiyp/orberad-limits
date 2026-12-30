# For other plugins

Service `limits.windows`, version 1.0 (`api.services.require("limits.windows", ">=1,<2")`). It never raises.

- `snapshot(local=False)` -> `{"tools": [{"id", "label", "host", "as_of", "stale", "source", "error", "reached", "windows":
  [{"id": "five_hour"|"seven_day"|"month", "label", "used_percent", "resets_at", "reset"}]}], "missing": [tool ids]}`
- `hold(kind)` -> `None`, or `{"reason": str, "until": epoch}` while a window of that tool is used up.
- `line()` -> the short text of all tools, for a status line or a message.

Node ops: `limits.windows` (`{"host", "limits"}` of that machine) and `limits.usage` (payload `{"since": epoch}`).
