"""MCP server for Proxmox VE management."""

import json
import os
import pathlib
import importlib.util
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote

import requests
from fastmcp import FastMCP

mcp = FastMCP("proxmox-mcp")
MCP_HOST = os.getenv("MCP_HOST", "0.0.0.0")
MCP_PORT = int(os.getenv("MCP_PORT", "8787"))
PVE_HOST = os.getenv("PVE_HOST", "")
PVE_TOKEN_ID = os.getenv("PVE_TOKEN_ID", "")
PVE_TOKEN_SECRET = os.getenv("PVE_TOKEN_SECRET", "")
PVE_VERIFY_SSL = os.getenv("PVE_VERIFY_SSL", "true").lower() in {"1", "true", "yes"}
PVE_TIMEOUT = int(os.getenv("PVE_TIMEOUT", "20"))
PVE_WORKERS = max(2, int(os.getenv("PVE_WORKERS", "6")))
PVE_ALLOWED_NODES = {x.strip() for x in os.getenv("PVE_ALLOWED_NODES", "").split(",") if x.strip()}
PVE_ALLOWED_VMIDS = {int(x.strip()) for x in os.getenv("PVE_ALLOWED_VMIDS", "").split(",") if x.strip().isdigit()}

SCOPE = pathlib.Path("/app")
ALLOWED = [SCOPE / "server.py", SCOPE / "plugins"]
_loaded_plugins: set[str] = set()
_session = requests.Session()


def _is_configured() -> tuple[bool, str]:
    if not PVE_HOST:
        return False, "PVE_HOST fehlt"
    if not PVE_TOKEN_ID:
        return False, "PVE_TOKEN_ID fehlt"
    if not PVE_TOKEN_SECRET:
        return False, "PVE_TOKEN_SECRET fehlt"
    return True, ""


def _api(path: str, method: str = "GET", data: dict | None = None) -> dict:
    ok, msg = _is_configured()
    if not ok:
        raise RuntimeError(msg)
    url = f"https://{PVE_HOST}:8006/api2/json{path}"
    headers = {"Authorization": f"PVEAPIToken={PVE_TOKEN_ID}={PVE_TOKEN_SECRET}"}
    resp = _session.request(
        method=method.upper(),
        url=url,
        headers=headers,
        data=data,
        timeout=PVE_TIMEOUT,
        verify=PVE_VERIFY_SSL,
    )
    resp.raise_for_status()
    payload = resp.json()
    return payload.get("data", payload)


def _to_json(data) -> str:
    return json.dumps(data, ensure_ascii=True, indent=2)


def _in_scope(path: str) -> pathlib.Path:
    full = (SCOPE / path.lstrip("/")).resolve()
    if not any(str(full).startswith(str(a.resolve())) for a in ALLOWED):
        raise ValueError(f"Pfad außerhalb Scope: {full}")
    return full


def _check_node(node: str) -> None:
    if PVE_ALLOWED_NODES and node not in PVE_ALLOWED_NODES:
        raise ValueError(f"Node nicht freigegeben: {node}")


def _check_vmid(vmid: int) -> None:
    if PVE_ALLOWED_VMIDS and vmid not in PVE_ALLOWED_VMIDS:
        raise ValueError(f"VMID nicht freigegeben: {vmid}")


@mcp.tool()
def ping() -> str:
    """Health check."""
    return "pong von Proxmox-MCP"


@mcp.tool()
def pve_cluster_status() -> str:
    """Cluster status overview."""
    try:
        return _to_json(_api("/cluster/status"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_nodes() -> str:
    """List Proxmox nodes."""
    try:
        return _to_json(_api("/nodes"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_node_status(node: str) -> str:
    """Detailed node status."""
    try:
        return _to_json(_api(f"/nodes/{node}/status"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_storage(node: str) -> str:
    """Storage list for a node."""
    try:
        return _to_json(_api(f"/nodes/{node}/storage"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_tasks(node: str, limit: int = 20) -> str:
    """Recent node tasks."""
    try:
        tasks = _api(f"/nodes/{node}/tasks")
        return _to_json(tasks[: max(1, limit)])
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_task_log(node: str, upid: str, limit: int = 200) -> str:
    """Task log by UPID."""
    try:
        log = _api(f"/nodes/{node}/tasks/{upid}/log")
        return _to_json(log[: max(1, limit)])
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vms(node: str | None = None) -> str:
    """List QEMU VMs, for one node or all nodes."""
    try:
        if node:
            return _to_json(_api(f"/nodes/{node}/qemu"))
        nodes = _api("/nodes")
        entries = []

        def _fetch(n):
            return n["node"], _api(f"/nodes/{n['node']}/qemu")

        with ThreadPoolExecutor(max_workers=min(PVE_WORKERS, max(1, len(nodes)))) as executor:
            futures = [executor.submit(_fetch, n) for n in nodes]
            for fut in as_completed(futures):
                try:
                    name, data = fut.result()
                    for vm in data:
                        vm["_node"] = name
                    entries.extend(data)
                except Exception:
                    continue
        return _to_json(sorted(entries, key=lambda x: (x.get("_node", ""), x.get("vmid", 0))))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxcs(node: str | None = None) -> str:
    """List LXCs, for one node or all nodes."""
    try:
        if node:
            return _to_json(_api(f"/nodes/{node}/lxc"))
        nodes = _api("/nodes")
        entries = []

        def _fetch(n):
            return n["node"], _api(f"/nodes/{n['node']}/lxc")

        with ThreadPoolExecutor(max_workers=min(PVE_WORKERS, max(1, len(nodes)))) as executor:
            futures = [executor.submit(_fetch, n) for n in nodes]
            for fut in as_completed(futures):
                try:
                    name, data = fut.result()
                    for c in data:
                        c["_node"] = name
                    entries.extend(data)
                except Exception:
                    continue
        return _to_json(sorted(entries, key=lambda x: (x.get("_node", ""), x.get("vmid", 0))))
    except Exception as e:
        return f"Fehler: {e}"


def _action(path: str, confirm: bool) -> str:
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        return _to_json(_api(path, method="POST"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_start(node: str, vmid: int, confirm: bool = False) -> str:
    """Start VM."""
    try:
        _check_node(node)
        _check_vmid(vmid)
    except Exception as e:
        return f"Fehler: {e}"
    return _action(f"/nodes/{node}/qemu/{vmid}/status/start", confirm)


@mcp.tool()
def pve_vm_stop(node: str, vmid: int, confirm: bool = False) -> str:
    """Stop VM."""
    try:
        _check_node(node)
        _check_vmid(vmid)
    except Exception as e:
        return f"Fehler: {e}"
    return _action(f"/nodes/{node}/qemu/{vmid}/status/stop", confirm)


@mcp.tool()
def pve_vm_reboot(node: str, vmid: int, confirm: bool = False) -> str:
    """Reboot VM."""
    try:
        _check_node(node)
        _check_vmid(vmid)
    except Exception as e:
        return f"Fehler: {e}"
    return _action(f"/nodes/{node}/qemu/{vmid}/status/reboot", confirm)


@mcp.tool()
def pve_lxc_start(node: str, vmid: int, confirm: bool = False) -> str:
    """Start LXC."""
    try:
        _check_node(node)
        _check_vmid(vmid)
    except Exception as e:
        return f"Fehler: {e}"
    return _action(f"/nodes/{node}/lxc/{vmid}/status/start", confirm)


@mcp.tool()
def pve_lxc_stop(node: str, vmid: int, confirm: bool = False) -> str:
    """Stop LXC."""
    try:
        _check_node(node)
        _check_vmid(vmid)
    except Exception as e:
        return f"Fehler: {e}"
    return _action(f"/nodes/{node}/lxc/{vmid}/status/stop", confirm)


@mcp.tool()
def pve_next_vmid() -> str:
    """Returns next free VMID."""
    try:
        return _to_json({"vmid": int(_api("/cluster/nextid"))})
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_create(node: str, vmid: int, name: str, options: dict | None = None, confirm: bool = False) -> str:
    """Create a QEMU VM. options maps to Proxmox API parameters."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        payload = {"vmid": vmid, "name": name}
        if options:
            payload.update(options)
        return _to_json(_api(f"/nodes/{node}/qemu", method="POST", data=payload))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxc_create(node: str, vmid: int, hostname: str, options: dict | None = None, confirm: bool = False) -> str:
    """Create an LXC container. options maps to Proxmox API parameters."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        payload = {"vmid": vmid, "hostname": hostname}
        if options:
            payload.update(options)
        return _to_json(_api(f"/nodes/{node}/lxc", method="POST", data=payload))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_config_get(node: str, vmid: int, current: bool = True) -> str:
    """Get VM config."""
    try:
        _check_node(node)
        _check_vmid(vmid)
        suffix = "?current=1" if current else ""
        return _to_json(_api(f"/nodes/{node}/qemu/{vmid}/config{suffix}"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_config_set(node: str, vmid: int, changes: dict, confirm: bool = False) -> str:
    """Update VM config with arbitrary key/value changes."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/qemu/{vmid}/config", method="PUT", data=changes or {}))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxc_config_get(node: str, vmid: int, current: bool = True) -> str:
    """Get LXC config."""
    try:
        _check_node(node)
        _check_vmid(vmid)
        suffix = "?current=1" if current else ""
        return _to_json(_api(f"/nodes/{node}/lxc/{vmid}/config{suffix}"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxc_config_set(node: str, vmid: int, changes: dict, confirm: bool = False) -> str:
    """Update LXC config with arbitrary key/value changes."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/lxc/{vmid}/config", method="PUT", data=changes or {}))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_snapshot_list(node: str, vmid: int) -> str:
    """List VM snapshots."""
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/qemu/{vmid}/snapshot"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_snapshot_create(node: str, vmid: int, snapname: str, description: str = "", include_ram: bool = False, confirm: bool = False) -> str:
    """Create VM snapshot."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        payload = {"snapname": snapname, "description": description, "vmstate": 1 if include_ram else 0}
        return _to_json(_api(f"/nodes/{node}/qemu/{vmid}/snapshot", method="POST", data=payload))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_snapshot_rollback(node: str, vmid: int, snapname: str, confirm: bool = False) -> str:
    """Rollback VM to snapshot."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/qemu/{vmid}/snapshot/{snapname}/rollback", method="POST"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_vm_snapshot_delete(node: str, vmid: int, snapname: str, confirm: bool = False) -> str:
    """Delete VM snapshot."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/qemu/{vmid}/snapshot/{snapname}", method="DELETE"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxc_snapshot_list(node: str, vmid: int) -> str:
    """List LXC snapshots."""
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/lxc/{vmid}/snapshot"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxc_snapshot_create(node: str, vmid: int, snapname: str, description: str = "", confirm: bool = False) -> str:
    """Create LXC snapshot."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        payload = {"snapname": snapname, "description": description}
        return _to_json(_api(f"/nodes/{node}/lxc/{vmid}/snapshot", method="POST", data=payload))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxc_snapshot_rollback(node: str, vmid: int, snapname: str, confirm: bool = False) -> str:
    """Rollback LXC to snapshot."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/lxc/{vmid}/snapshot/{snapname}/rollback", method="POST"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_lxc_snapshot_delete(node: str, vmid: int, snapname: str, confirm: bool = False) -> str:
    """Delete LXC snapshot."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        _check_vmid(vmid)
        return _to_json(_api(f"/nodes/{node}/lxc/{vmid}/snapshot/{snapname}", method="DELETE"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_backup_start(node: str, vmids: str, storage: str, mode: str = "snapshot", compress: str = "zstd", notes: str = "", confirm: bool = False) -> str:
    """Start vzdump backup. vmids example: '100,101'."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        payload = {
            "vmid": vmids,
            "storage": storage,
            "mode": mode,
            "compress": compress,
        }
        if notes:
            payload["notes-template"] = notes
        return _to_json(_api(f"/nodes/{node}/vzdump", method="POST", data=payload))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_storage_content(node: str, storage: str, content: str = "images,rootdir,backup,iso,vztmpl,snippets") -> str:
    """List storage content."""
    try:
        _check_node(node)
        return _to_json(_api(f"/nodes/{node}/storage/{storage}/content?content={content}"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def pve_storage_content_delete(node: str, storage: str, volid: str, confirm: bool = False) -> str:
    """Delete a storage volume/content by volid."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    try:
        _check_node(node)
        encoded = quote(volid, safe="")
        return _to_json(_api(f"/nodes/{node}/storage/{storage}/content/{encoded}", method="DELETE"))
    except Exception as e:
        return f"Fehler: {e}"


@mcp.tool()
def read_file(path: str) -> str:
    """Read a file under /app (server.py or plugins/**)."""
    return _in_scope(path).read_text()


@mcp.tool()
def write_file(path: str, content: str, confirm: bool = False) -> str:
    """Write a file under /app. Requires confirm=True."""
    if not confirm:
        return "Abgebrochen. confirm=true nötig."
    f = _in_scope(path)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content)
    return f"OK: {f} ({len(content)} bytes). Für neue Plugin-Tools optional: reload_plugins()"


@mcp.tool()
def list_files(subdir: str = "") -> str:
    """List files under /app/<subdir>."""
    base = _in_scope(subdir) if subdir else SCOPE
    return "\n".join(sorted(str(p.relative_to(SCOPE)) for p in base.rglob("*") if p.is_file()))


def _load_plugins(additive_only: bool = True) -> str:
    loaded = []
    failed = []
    for pf in sorted((SCOPE / "plugins").glob("*.py")):
        plugin_key = str(pf.resolve())
        if additive_only and plugin_key in _loaded_plugins:
            continue
        spec = importlib.util.spec_from_file_location(pf.stem, pf)
        mod = importlib.util.module_from_spec(spec)
        mod.mcp = mcp
        try:
            spec.loader.exec_module(mod)
            _loaded_plugins.add(plugin_key)
            loaded.append(pf.name)
        except Exception as e:
            failed.append(f"{pf.name}: {e}")
    msg = []
    if loaded:
        msg.append(f"geladen: {', '.join(loaded)}")
    if failed:
        msg.append(f"fehler: {' | '.join(failed)}")
    return " | ".join(msg) if msg else "keine neuen Plugins"


@mcp.tool()
def reload_plugins() -> str:
    """Loads newly added plugin files without restarting the container."""
    return _load_plugins(additive_only=True)


_load_plugins(additive_only=False)

if __name__ == "__main__":
    mcp.run(transport="http", host=MCP_HOST, port=MCP_PORT)
