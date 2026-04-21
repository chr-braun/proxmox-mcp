# proxmox-mcp

MCP server for **Proxmox VE** monitoring and VM/LXC actions.

## Deutsch

### Features (v1)
- Cluster/Nodes lesen: `pve_cluster_status`, `pve_nodes`, `pve_node_status`
- Workloads lesen: `pve_vms`, `pve_lxcs`
- Storage/Tasks: `pve_storage`, `pve_tasks`, `pve_task_log`
- Aktionen mit Schutz (`confirm=true`):
  - `pve_vm_start`, `pve_vm_stop`, `pve_vm_reboot`
  - `pve_lxc_start`, `pve_lxc_stop`
- Self-Management:
  - `read_file`, `write_file`, `list_files`, `reload_plugins`

### Installation
```bash
APP=/mnt/user/appdata/proxmox-mcp
git clone https://github.com/chr-braun/proxmox-mcp "$APP"
cd "$APP"
docker compose up -d --build
```

### Konfiguration
Setze in `docker-compose.yml`:
- `PVE_HOST`
- `PVE_TOKEN_ID` (z. B. `root@pam!cursor`)
- `PVE_TOKEN_SECRET`
- `PVE_VERIFY_SSL` (`true`/`false`)

### Cursor mcp.json
```json
{
  "mcpServers": {
    "proxmox-mcp": {
      "url": "http://<unraid-ip>:8790/mcp"
    }
  }
}
```

## English

### Features (v1)
- Cluster/node read tools: `pve_cluster_status`, `pve_nodes`, `pve_node_status`
- Workload read tools: `pve_vms`, `pve_lxcs`
- Storage/tasks: `pve_storage`, `pve_tasks`, `pve_task_log`
- Guarded actions (`confirm=true`):
  - `pve_vm_start`, `pve_vm_stop`, `pve_vm_reboot`
  - `pve_lxc_start`, `pve_lxc_stop`
- Self-management:
  - `read_file`, `write_file`, `list_files`, `reload_plugins`

### Install
```bash
APP=/mnt/user/appdata/proxmox-mcp
git clone https://github.com/chr-braun/proxmox-mcp "$APP"
cd "$APP"
docker compose up -d --build
```

### Configure
Set in `docker-compose.yml`:
- `PVE_HOST`
- `PVE_TOKEN_ID` (e.g. `root@pam!cursor`)
- `PVE_TOKEN_SECRET`
- `PVE_VERIFY_SSL` (`true`/`false`)

### Cursor mcp.json
```json
{
  "mcpServers": {
    "proxmox-mcp": {
      "url": "http://<unraid-ip>:8790/mcp"
    }
  }
}
```
