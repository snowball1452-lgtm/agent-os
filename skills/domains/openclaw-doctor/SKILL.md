---
name: openclaw-doctor
description: Diagnose and repair OpenClaw agent installations — wrong model, channel auth failures, SOUL.md edits that don't stick, parallel agent processes, container-overlay redirect corruption. Thin binding over live-system-debugging primitive for OpenClaw ecosystem.
version: 1.0.0
category: domains
tags: [openclaw, devops, debugging]
---

# OpenClaw Doctor

Domain binding for OpenClaw. Load the primitive:
```
View skill: live-system-debugging
```

## Bindings for `live-system-debugging`

### PROCESS_PATTERN
```
node.*openclaw
openclaw start
openclaw heartbeat
```

### CONFIG_PATHS
```
$OPENCLAW_HOME/SOUL.md
$OPENCLAW_HOME/SKILL.md
$OPENCLAW_HOME/AGENTS.md
$OPENCLAW_HOME/.env
~/.openclaw/config.json
```
Plus container overlay paths if running under NanoClaw / Docker.

### ARTIFACT_GLOB
```
$OPENCLAW_HOME/sessions/*/heartbeat.log
$OPENCLAW_HOME/sessions/*/last-prompt.json
```

### AUTO_SPAWNERS
```
openclaw heartbeat cron / systemd timer
pm2 / forever / systemd unit wrapping openclaw start
Docker restart policies (--restart=always)
```

### STATE_STORES
```
$OPENCLAW_HOME/memory/
$OPENCLAW_HOME/sessions/
$OPENCLAW_HOME/state.sqlite
```

## OpenClaw-Specific Note

**Container isolation (NanoClaw, ZeptoClaw)** makes Phase 0 *more* important, not less.

An edit on the host doesn't reach the container unless the volume mount is correct.

**Sentinel-write from inside the container:**
```bash
docker exec openclaw-container /bin/sh -c 'echo SENTINEL > /openclaw/config.test'
docker exec openclaw-container cat /openclaw/config.test  # Should show SENTINEL
```

Not from the host. The host might be writing to an unmounted path.

## Verification (Phase 5)

Trigger a heartbeat cycle:
```bash
openclaw heartbeat --once
```

Read the newest `last-prompt.json` and confirm it reflects your edited SOUL.md.

## Integration with Agent OS

OpenClaw can run as a task **within** Agent OS's NATS swarm:
- Agent OS submits `openclaw heartbeat` tasks to the queue
- `openclaw-doctor` diagnoses failures
- Shared primitives ensure investigative discipline across both systems
