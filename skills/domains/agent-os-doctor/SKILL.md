---
name: agent-os-doctor
description: Diagnose and repair Agent OS when the kernel misbehaves — wrong model responding, memory bridge disconnected, config edits that don't stick, parallel kernel processes, NATS queue starvation. Thin binding over the live-system-debugging primitive optimized for Agent OS architecture.
version: 1.0.0
category: domains
tags: [agent-os, devops, debugging, self-healing]
---

# Agent OS Doctor

This skill is a **domain binding**, not a method. The method lives in `primitives/live-system-debugging`. That primitive provides the five-phase investigative discipline; this skill provides Agent OS-specific paths, patterns, and decision matrices.

## Prerequisites

Load the primitive first:
```
View skill: live-system-debugging
```

Then apply its five phases using the bindings below.

## Bindings for `live-system-debugging`

### PROCESS_PATTERN
```bash
# TypeScript Kernel
node.*dist/index.js
node.*src/index.ts
ts-node.*src/index.ts

# Python Backend
python.*backend/pythonserver.py
python.*backend/sovereign_memory.py
python.*backend/self_healing.py

# Rust Compute Layer
agent-core
./rust/agent-core/target/*/agent-core

# NATS Server
nats-server

# Flutter UI (if running)
flutter.*run
dart.*lib/main.dart
```

### CONFIG_PATHS
Check all, mtime-sort to find the live one:
```
/home/ubuntu/agent-os/memory_config.yaml
/home/ubuntu/agent-os/package.json (model_router config)
/home/ubuntu/agent-os/backend/requirements.txt (provider versions)
/home/ubuntu/agent-os/.env (if it exists)
$HOME/.agent-os/config.yaml (user-specific override)
```

### ARTIFACT_GLOB
Ground truth for what Agent OS actually did:
```
/home/ubuntu/agent-os/backend/audit_log.json (Stewardship audit trail)
/home/ubuntu/agent-os/backend/swarm_health.log (NATS task queue status)
/home/ubuntu/agent-os/backend/ghidra_reports/*.json (Self-healing scan results)
/tmp/agent-os-kernel.log (Kernel debug output)
```

### AUTO_SPAWNERS
Things that can resurrect Agent OS processes:
```bash
# systemd units (if deployed as service)
systemctl list-units | grep agent-os

# cron jobs
crontab -l | grep agent-os

# Shell startup scripts
grep -r "agent-os" ~/.bashrc ~/.zshrc ~/.profile

# PM2 / Forever (if using Node process manager)
pm2 list | grep agent-os
forever list | grep agent-os
```

### STATE_STORES
Data that survives restart:
```
/home/ubuntu/agent-os/backend/sovereign_memory/ (Blake3-addressed memory)
/home/ubuntu/agent-os/backend/audit_log.json (SHA256 audit chain)
/home/ubuntu/agent-os/backend/trash/ (Stewardship soft-delete storage)
```

## Agent OS-Specific Decision Matrix (Phase 2 supplement)

Reading the latest audit log entry from `backend/audit_log.json`:

| `model` field | `memory_status` | `nats_status` | Likely Cause |
|---|---|---|---|
| `null` or missing | any | any | Model router not initialized. Check `backend/model_router.py` import in `pythonserver.py` |
| Provider mismatch | any | any | `NVIDIA_API_KEY` / `OLLAMA_API_KEY` / `ANTHROPIC_API_KEY` missing from backend process env |
| Correct | `"disconnected"` | any | Sovereign Bridge not running or health check failing. Check port 8765 |
| Correct | `"connected"` | `"stalled"` | NATS queue has tasks but no workers. Check `backend/swarm.py` worker threads |
| Correct | `"connected"` | `"healthy"` | System is healthy. Bug is elsewhere |

## Provider Quick Reference

Agent OS supports 3 provider families via `backend/providers.py`:

| Provider | Env Var Required | Base URL | Notes |
|---|---|---|---|
| `nvidia-nim` | `NVIDIA_API_KEY` | `https://integrate.api.nvidia.com/v1` | 100+ models |
| `ollama-cloud` | `OLLAMA_API_KEY` | `https://ollama.com/v1` | Hosted Ollama |
| `anthropic` | `ANTHROPIC_API_KEY` | `https://api.anthropic.com/v1` | Claude models |

**Common trap:** The backend reads env vars at process start. If you `export NVIDIA_API_KEY=...` in your shell but don't restart the backend, the backend doesn't see it.

Verify backend's actual env:
```bash
ps aux | grep pythonserver.py  # Get PID
cat /proc/<PID>/environ | tr '\0' '\n' | grep API_KEY
```

## Agent OS-Specific Phase 3 Order

1. **Stop NATS workers** (they'll respawn tasks otherwise):
   ```python
   # In backend directory
   python3 -c "from swarm import SwarmManager; SwarmManager().stop_all_workers()"
   ```

2. **Stop NATS server**:
   ```bash
   pkill nats-server
   # Verify it's actually dead
   ps aux | grep nats-server  # Should be empty
   ```

3. **Stop Python backend**:
   ```bash
   pkill -f pythonserver.py
   # Verify all Python processes are gone
   ps aux | grep "pythonserver\|sovereign_memory\|self_healing"
   ```

4. **Stop TypeScript kernel**:
   ```bash
   pkill -f "dist/index.js"
   # Or if running in dev mode
   pkill -f "ts-node src/index.ts"
   ```

5. **Wait 10 seconds** for any watchdogs to trigger. If anything respawns, you missed an `AUTO_SPAWNER`.

6. **Start in order** (dependencies matter):
   ```bash
   cd /home/ubuntu/agent-os
   ./scripts/start-all.sh
   # This script starts in correct order:
   # 1. NATS server
   # 2. Sovereign Memory bridge
   # 3. Python backend (with swarm workers)
   # 4. TypeScript kernel
   ```

7. **Verify exactly one of each process**:
   ```bash
   ps aux | grep nats-server | grep -v grep | wc -l  # Should be 1
   ps aux | grep pythonserver | grep -v grep | wc -l  # Should be 1
   ps aux | grep "dist/index.js" | grep -v grep | wc -l  # Should be 1
   ```

## Agent OS-Specific Phase 4 Notes (Safe Data Operations)

Agent OS has **three data stores** with different safety properties:

### 1. Sovereign Memory (Content-Addressed)
- **Location:** `backend/sovereign_memory/`
- **Safety:** Immutable. Blake3 hashes prevent silent corruption
- **Backup:** Copy the entire directory. Verify with Merkle proof:
  ```python
  from sovereign_memory import SovereignMemory
  sm = SovereignMemory()
  proof = sm.get_proof(content_hash)
  assert proof.verify(), "Backup corrupted"
  ```

### 2. Audit Log (SHA256 Chain)
- **Location:** `backend/audit_log.json`
- **Safety:** Append-only chain. Each entry hashes the previous
- **Backup:** Copy the file. Verify chain:
  ```python
  from stewardship import Stewardship
  s = Stewardship()
  assert s.verify_chain(), "Audit chain broken"
  ```

### 3. Trash (Soft-Delete)
- **Location:** `backend/trash/`
- **Safety:** Files moved here before deletion, with retention period
- **Restore:** Run `python3 -c "from stewardship import Stewardship; Stewardship().restore('<item_hash>')"`

**Before any destructive operation on Agent OS:**
1. Sentinel-verify the backup destination (Phase 0 of `safe-destructive-operation` primitive)
2. Back up all three data stores to sentinel-verified paths
3. Test restore from backup before proceeding

## Integration with Ghidra Self-Healing

When Ghidra flags code issues, Agent OS Doctor provides the investigation workflow:

```python
# In backend/self_healing.py
def investigate_ghidra_flag(flag_report):
    """
    When Ghidra flags a file, use agent-os-doctor to investigate.
    
    Example flag_report:
    {
        "file": "backend/swarm.py",
        "issue": "cyclomatic_complexity",
        "score": 42,
        "threshold": 10
    }
    """
    # Phase 1: Inventory
    # - Is this file actually being imported?
    # - What processes are using it?
    # - When was it last modified?
    
    # Phase 2: Trace from artifact
    # - Does the audit log show errors from this function?
    # - Is swarm_health.log showing stalls?
    
    # Phase 3: Isolate
    # - Stop swarm workers
    # - Test with a simple task
    # - Observe if complexity causes issues
    
    # Phase 4: Apply fix safely
    # - Backup the file (with sentinel verification)
    # - Refactor to reduce complexity
    # - Use code-change-under-uncertainty primitive
    
    # Phase 5: Verify fix
    # - Re-run Ghidra
    # - Confirm complexity score dropped
    # - Confirm swarm still healthy
```

This closes the loop:
**Ghidra (detect) → Agent OS Doctor (investigate) → Self-Healing (fix) → Ghidra (verify)**

## Verification (Phase 5 binding)

Trigger a full Agent OS cycle:

```bash
# 1. Submit a task to the kernel
curl -X POST http://localhost:3000/task \
  -H "Content-Type: application/json" \
  -d '{"type": "research", "query": "test", "reasoning_level": "L1"}'

# 2. Check the audit log for success
tail -n 1 /home/ubuntu/agent-os/backend/audit_log.json | jq '.'

# 3. Verify memory round-trip
curl http://localhost:8765/health | jq '.status'  # Should be "healthy"

# 4. Verify NATS queue is processing
curl http://localhost:4222/varz | jq '.in_msgs'  # Should be > 0
```

All four checks should pass. If any fail, return to Phase 2 and trace from the failing artifact.

## Common Issues & Quick Fixes

### Issue: "Model router returns null"
**Cause:** Backend can't reach provider APIs or missing API keys  
**Fix:** 
```bash
# Check backend env
ps aux | grep pythonserver | grep -v grep  # Get PID
cat /proc/<PID>/environ | tr '\0' '\n' | grep API_KEY
# If missing, add to .env and restart backend
```

### Issue: "Memory bridge health check fails"
**Cause:** Sovereign Memory process crashed or port conflict  
**Fix:**
```bash
# Check if process is running
ps aux | grep sovereign_memory
# Check if port 8765 is bound
netstat -tlnp | grep 8765
# Restart if needed
cd /home/ubuntu/agent-os/backend
python3 sovereign_memory.py &
```

### Issue: "NATS queue stalled"
**Cause:** Worker threads died but queue still has tasks  
**Fix:**
```bash
# Check worker status
ps aux | grep "swarm.py worker"
# Restart workers
cd /home/ubuntu/agent-os/backend
python3 swarm.py --worker-mode &
```

### Issue: "Ghidra keeps flagging the same file"
**Cause:** Fix didn't actually reduce complexity, or file wasn't reloaded  
**Fix:**
```bash
# Verify the file you edited is the file being executed
# (Use Phase 0 sentinel verification)
echo "# SENTINEL" >> backend/suspicious_file.py
# Restart backend and check if SENTINEL comment is in the loaded version
```

## Sibling Skills

- `hermes-doctor` — Same primitive, Hermes Gateway bindings
- `openclaw-doctor` — Same primitive, OpenClaw bindings
- `reverse-engineering` — Use this when Ghidra flags patterns you don't recognize
- `code-change-under-uncertainty` — Use this when fixing Ghidra-flagged code
- `safe-destructive-operation` — Use this before any data migration or deletion
