# Plugins

Lege hier eigene FastMCP-Tools als `.py` Dateien ab.

Beispiel:

```python
@mcp.tool()
def hello() -> str:
    return "hello from plugin"
```

Danach:
- `reload_plugins()` aufrufen, oder
- Container neu starten
