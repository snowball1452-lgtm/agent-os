---
name: hermes-doctor
description: Diagnose and repair Hermes Agent installations — wrong model responding, 401 loops, config edits that don't stick, parallel gateway processes, UWP/MSIX redirect corruption. Thin binding over live-system-debugging primitive for Hermes ecosystem.
version: 2.0.0
category: domains
tags: [hermes, devops, debugging, gateway]
---

# Hermes Doctor

Domain binding for Hermes Agent. Load the primitive:
```
View skill: live-system-debugging
```

## Bindings for `live-system-debugging`

### PROCESS_PATTERN
```
hermes_cli.main gateway
hermes_cli.main --profile
python.exe.*hermes_cli
python3.*hermes_cli
```

### CONFIG_PATHS
```
$HERMES_HOME/config.yaml
~/.hermes/config.yaml
$LOCALAPPDATA/hermes/config.yaml (Windows real path)
$LOCALAPPDATA/Packages/*/LocalCache/Local/hermes/config.yaml (UWP redirect)
./config.yaml (gateway working directory)
.env files alongside any of the above
```

### ARTIFACT_GLOB
```
sessions/request_dump_*.json (most recent = ground truth)
```
Read fields: `url`, `model`, `headers.Authorization`

### AUTO_SPAWNERS (Windows)
```
Scheduled Task: Hermes_Gateway
Scheduled Task: Hermes Watchtower
*.ps1 in shell:startup referencing hermes
Windows Service: Hermes (if installed)
```

### STATE_STORES
```
state.db (sqlite sessions, messages, jobs)
sessions/ directory
~/.hermes/memory/ and any SOUL.md, memories/ beneath it
```

## Hermes Decision Matrix (Phase 2)

| `url` | `model` | `Authorization` | Cause |
|---|---|---|---|
| `openrouter.ai/...` | `claude-*` | `Bearer ` (empty) | Config not read. Phase 0 + check UWP redirect |
| `ollama.com/v1/...` | any | `Bearer ` (empty) | `OLLAMA_API_KEY` not in process env |
| `localhost:11434/...` | any | n/a | Provider is plain `ollama` (local). Expected if intended |
| Matches config `base_url` | Wrong model | n/a | Config read, but not the one you edited. Phase 0 |
| `openrouter.ai/...` | `claude-opus-4.6` | Valid | Healthy |

## Provider Notes

- `ollama` = custom-endpoint for **local** server (default `http://localhost:11434`), no API key
- `ollama-cloud` = hosted Ollama, requires `OLLAMA_API_KEY` in gateway process env, base URL `https://ollama.com/v1`

## Phase 3 Order (Hermes-specific)

```powershell
# 1. Disable spawners
schtasks /Change /TN "Hermes_Gateway" /DISABLE
schtasks /Change /TN "Hermes Watchtower" /DISABLE

# 2. Remove startup scripts
# Rename or delete .ps1 files in shell:startup

# 3. Stop gracefully
hermes gateway stop

# 4. Kill stragglers
Get-Process python | Where { $_.CommandLine -match 'hermes_cli' } | Stop-Process -Force

# 5. Wait 30s, confirm zero PIDs
Start-Sleep -Seconds 30
Get-Process python | Where { $_.CommandLine -match 'hermes_cli' }  # Should be empty

# 6. Start single instance
hermes gateway start

# 7. Verify exactly one
Get-Process python | Where { $_.CommandLine -match 'hermes_cli.main' }  # Exactly 1 row
```

## Phase 4 Notes (Data Migration)

**UWP/MSIX redirect trap:**

The path `$LOCALAPPDATA\hermes\` may secretly write to `$LOCALAPPDATA\Packages\<package>\LocalCache\...`. Deleting the package deletes the data.

Before moving SOUL.md, memories/, or skills/:
1. Sentinel-verify destination (Phase 0)
2. Use `Get-Item` and inspect `.Target` / `.LinkType` to detect reparse points
3. Only after verification: perform the move

## Verification (Phase 5)

```bash
hermes chat -q "ping" --no-stream
```

Read newest `sessions/request_dump_*.json`. Should match "Healthy" row in decision matrix.

## Integration with Agent OS

If you're running Hermes alongside Agent OS:
- Agent OS can invoke `hermes-doctor` when it needs to diagnose a Hermes deployment
- Shared primitives (`live-system-debugging`, `safe-destructive-operation`) ensure consistent investigative discipline
- Audit trails from both systems can be correlated via timestamps
