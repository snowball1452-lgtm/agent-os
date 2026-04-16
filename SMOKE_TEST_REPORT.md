# Agent OS Smoke Test Report

**Project:** `/home/ubuntu/agent-os`  
**Date:** 2026-04-16  
**Tester:** Abacus AI Agent  

## Scope
Comprehensive smoke testing for Agent OS boot and core runtime checks:
1. Prerequisites
2. Full startup via `./scripts/start-all.sh`
3. Backend/NATS smoke endpoints
4. Memory write/query/verify round-trip

---

## 1) Prerequisite Checks

### 1.1 NATS binary (`nats-server`)
- Initial check result: **MISSING** (`command -v nats-server` returned not found)
- Blocking message from startup script:
  - `[start-all] ERROR: 'nats-server' binary not found in PATH. Install NATS server first.`

### 1.2 Ports availability (4222, 8222, 8765)
- Before startup, all required ports were free:
  - `4222: available`
  - `8222: available`
  - `8765: available`

### 1.3 Python runtime/dependencies
- Python present: `Python 3.11.6`
- pip present: `pip 26.0.1`
- `python3 -m pip install -r backend/requirements.txt` completed successfully.
- Installed/validated key deps: `fastapi`, `uvicorn`, `pydantic`, `blake3`, `httpx`, `psutil`, `nats-py`, `pyyaml`.
- Non-blocking environment warning observed:
  - `crawl4ai 0.8.5 requires pyOpenSSL>=25.3.0, but you have pyopenssl 24.2.1`

### 1.4 Node/Bun dependencies
- Node present: `v22.14.0`
- npm present: `10.9.2`
- Bun: **not installed** (npm fallback expected by scripts)
- `npm install` in repo root: **success**, 0 vulnerabilities.

---

## 2) System Startup Attempts (`./scripts/start-all.sh`)

## Attempt A (as-is)
- Result: **FAILED immediately** at step 1/4.
- Cause: missing `nats-server` binary.

Log excerpt:
```text
[start-all] [1/4] Ensuring NATS is running
[start-all] ERROR: 'nats-server' binary not found in PATH. Install NATS server first.
```

## Attempt B (after installing NATS for testing)
To continue validation, `nats-server` was installed in the test VM using apt.

- NATS startup: **SUCCESS**
- Backend startup on `:8765`: **SUCCESS**
- TypeScript build (`npm run build`): **SUCCESS**
- Kernel runtime (`npm run start`): **FAILED**

Blocking kernel runtime error:
```text
Error [ERR_MODULE_NOT_FOUND]: Cannot find module '/home/ubuntu/agent-os/dist/interruptible-loop' imported from /home/ubuntu/agent-os/dist/index.js
```

Interpretation:
- Build emits JS, but runtime ESM import resolution fails due extensionless internal imports (e.g. `./interruptible-loop`) under current Node ESM behavior.

---

## 3) Smoke Endpoint Tests
Because full `start-all` failed at kernel stage, backend smoke tests were executed by starting backend stack via `./scripts/start-backend.sh`.

### 3.1 Health endpoint
Command:
```bash
curl -i http://localhost:8765/health
```
Result: **PASS** (`HTTP/1.1 200 OK`)

Response:
```json
{"status":"ok","timestamp":"2026-04-16T03:02:19.709295+00:00"}
```

### 3.2 Memory verification endpoint
Command:
```bash
curl -i -X POST http://localhost:8765/memory/verify
```
Result: **PASS** (`HTTP/1.1 200 OK`)

Initial response:
```json
{"total_memories":0,"verified":0,"corrupted":0,"forest_clean":true,"root_hash":""}
```

### 3.3 Memory write/query round-trip

#### Write
Command:
```bash
curl -i -X POST http://localhost:8765/memory/write \
  -H 'Content-Type: application/json' \
  -d '{"session_id":"smoke-test","content":"smoke memory entry alpha"}'
```
Result: **PASS** (`HTTP/1.1 200 OK`) with generated `address/leaf_hash/root_hash`.

#### Query
Command:
```bash
curl -i -X POST http://localhost:8765/memory/query \
  -H 'Content-Type: application/json' \
  -d '{"session_id":"smoke-test","query":"alpha","top_k":5}'
```
Result: **PASS** (`HTTP/1.1 200 OK`) and returned written record.

### 3.4 NATS monitoring
Command:
```bash
curl -i http://localhost:8222/varz
```
Result: **PASS** (`HTTP/1.1 200 OK`) with NATS server telemetry JSON.

---

## 4) Consolidated Findings

## What works
- Python backend can start and serve `/health`.
- Memory API endpoints `/memory/write` and `/memory/query` function for round-trip.
- NATS server works (client + monitor ports and `/varz` healthy).
- TypeScript compilation (`npm run build`) succeeds.

## What fails
1. **Out-of-the-box startup** fails when `nats-server` binary is absent.
2. **Kernel runtime** fails after successful build due ESM module resolution error:
   - `ERR_MODULE_NOT_FOUND` for `dist/interruptible-loop` imported by `dist/index.js`.

## Potential correctness issue observed
- `POST /memory/verify` with `{"session_id":"smoke-test"}` returned `total_memories: 0` even after successful write/query in that session while returning a non-empty `root_hash`.
- This may indicate session scoping inconsistency in verify logic.

## Missing dependencies/binaries (initial state)
- Required binary missing initially: `nats-server`.
- Optional (non-blocking): `bun` not installed; npm fallback works.

---

## 5) Recommendations

1. **Harden prerequisites check/documentation**
   - Keep `nats-server` as an explicit hard prerequisite in README (already reflected) and optionally add a one-command install section for Debian/Ubuntu/macOS.
   - In CI/dev bootstrap, verify `nats-server` early with actionable remediation.

2. **Fix kernel ESM runtime imports**
   - Update TypeScript/Node ESM strategy so emitted imports are resolvable by Node at runtime.
   - Typical fixes include using `.js` extensions in relative imports for ESM output and/or aligning `tsconfig` (`module`/`moduleResolution`) with NodeNext expectations.
   - Re-test with `npm run build && npm run start` before `start-all`.

3. **Investigate `/memory/verify` session behavior**
   - Validate whether verify is intended to be global vs session-specific.
   - If session-scoped, ensure counters (`total_memories`, `verified`) reflect the selected session.
   - Add regression test for write -> query -> verify(session) consistency.

4. **Add a deterministic smoke-test script**
   - Automate these exact checks in one script (prereq, start, health, write/query/verify, varz) for repeatable validation in CI and local dev.

---

## 6) Final Status

- **Full `start-all` boot:** ❌ Not fully successful (kernel runtime import failure)
- **Backend + memory + NATS smoke checks:** ✅ Successful when backend stack is started
- **Primary blockers to “boots correctly” claim:**
  1. Missing `nats-server` in fresh environment
  2. Kernel runtime ESM import resolution error
