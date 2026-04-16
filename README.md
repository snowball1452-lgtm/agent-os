# Agent OS

Production-oriented monorepo combining:
- **TypeScript kernel** (interruptible agent loop + intent engine + tool orchestration)
- **Python sovereign memory backend** (Gaussian retrieval + Merkle-style integrity + swarm orchestration)
- **Rust compute layer** (FFI-ready `agent-core`)
- **Flutter UI shell**

## Project Structure

```text
agent-os/
├── src/
│   ├── interruptible-loop.ts
│   ├── intent-engine.ts
│   ├── tools.ts
│   ├── skills.ts
│   ├── prompt.ts
│   ├── rust-bridge.ts
│   ├── types.ts
│   ├── index.ts
│   └── integrations/
│       ├── sovereign-bridge.ts
│       ├── witness-gate.ts
│       ├── swarm-signals.ts
│       └── prompt-sigma-patch.ts
├── rust/
│   └── agent-core/
├── lib/
│   ├── main.dart
│   ├── ui/app.dart
│   └── sovereign/
├── backend/
│   ├── sovereign_memory_prod.py
│   ├── pythonserver.py
│   ├── self_healing.py
│   ├── sovereign_cognitive_cell.py
│   ├── swarm.py
│   ├── cognitive_patches.py
│   ├── self_healing_patch.py
│   ├── swarm_health_checks.py
│   └── integrations/wraith_1_*.py
├── package.json
├── tsconfig.json
├── Cargo.toml
├── pubspec.yaml
├── .env.example
└── start-*.sh
```

## What Was Integrated

### Uploaded core architecture
- Consolidated all uploaded DeepSeek TypeScript fragments into runnable files in `src/`
- Added `src/index.ts` CLI entrypoint
- Added `src/integrations/*` wiring for sovereign memory, witness gating, sigma-aware prompt memories, and signal bridge

### Sovereign memory backend
- Mapped Python backend into `backend/`
- Added API compatibility for both:
  - `POST /memory/prove`
  - `GET /memory/prove/{address}`
- Added `requirements.txt`

### Skill integration (8 files)
Integrated and wired these skill patches:
- `backend/swarm.py`
- `backend/cognitive_patches.py`
- `backend/self_healing_patch.py`
- `backend/swarm_health_checks.py`
- `src/integrations/sovereign-bridge.ts`
- `src/integrations/prompt-sigma-patch.ts`
- `src/integrations/swarm-signals.ts`
- `src/integrations/witness-gate.ts`

Runtime hooks applied in `backend/pythonserver.py`:
- `patch_self_healing(_healing_engine)`
- `add_swarm_checks(_healing_engine, memory=...)`

### Flutter/Dart
- Added UI shell and sovereign client files under `lib/`
- Added test scaffold in `test/integration_test.dart`

### Rust layer
- Added FFI-compatible minimal `agent-core` cdylib in `rust/agent-core`

## Prerequisites

- Python 3.10+
- Node 18+ (or Bun 1.0+)
- Flutter 3.22+
- Rust stable (for `agent-core` build)
- NATS server binary available in `PATH` (`nats-server`)

## Environment

Copy and edit:

```bash
cp .env.example .env
```

Key variables:
- `ANTHROPIC_API_KEY`
- `SOVEREIGN_MEMORY_URL` (default: `http://localhost:8765`)
- `NATS_URL`
- `OLLAMA_URL`

## Setup

### 1) Backend
```bash
./start-backend.sh
```

### 2) Kernel
```bash
./start-kernel.sh
```

### 3) UI
```bash
./start-ui.sh
```

### 4) All (backend + kernel)
```bash
./start-all.sh
```

### NATS startup behavior (native binary)

- `scripts/start-backend.sh` and `scripts/start-all.sh` now use native NATS startup:
  - `nats-server -js -p 4222 -m 8222 &`
- Both scripts run a health check before proceeding:
  - `curl -fsS http://localhost:8222/varz`
- If NATS is already healthy, scripts reuse the existing instance.
- If NATS does not become healthy, startup exits with an error.

## API Smoke Checks

```bash
curl -s http://localhost:8765/health
curl -s -X POST http://localhost:8765/memory/verify
```

## TypeScript Build Check

```bash
npm install
npm run check
```

## Python Syntax Check

```bash
python3 -m py_compile backend/pythonserver.py backend/sovereign_memory_prod.py backend/self_healing.py backend/sovereign_cognitive_cell.py backend/swarm.py backend/cognitive_patches.py backend/self_healing_patch.py backend/swarm_health_checks.py
```

## Notes

- `backend/integrations/wraith_1_*.py` were preserved from uploads as integration patch artifacts.
- Some advanced swarm functionality needs external services (Anthropic API + NATS) to be fully active.
- This VM project is persistent during session but runtime processes are still VM-lifecycle bound.