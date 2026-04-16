# Swarm Decomposer — Refactor & Test Results

**Date:** 2026-04-16  
**Status:** ✅ ALL TESTS PASSED

---

### Problem

The swarm decomposer in `backend/swarm.py` was hardcoded to use the Anthropic Claude Opus API.
Since `ANTHROPIC_API_KEY` is not configured, decomposition always failed with:

```
RuntimeError: ANTHROPIC_API_KEY is not configured
```

### Solution

#### 1. Created `backend/ai_client.py` — Unified OpenAI-Compatible AI Caller

A single async function `call_ai()` that works with any OpenAI-compatible API:
- **Inputs:** `base_url`, `api_key`, `model`, `system_prompt`, `user_message`, `max_tokens`
- **Features:**
  - Retry logic with exponential backoff + jitter (up to 5 attempts)
  - Handles rate limits (429), server errors (5xx), timeouts, network errors
  - Non-retryable 4xx errors fail fast
  - Supports both OpenAI-style `choices[0].message.content` and DeepSeek-style `reasoning` field
  - Follows HTTP redirects (`follow_redirects=True`)

#### 2. Updated `backend/swarm.py` — ModelRouter Integration

- Removed hardcoded Anthropic API call from `_call_ai()`
- Added `_resolve_decompose_provider()` — walks a fallback chain to find the first available provider
- Added `_call_ai_routed()` — uses the resolved provider via `ai_client.call_ai()`
- Automatic `/v1` path normalization for OpenAI-compatible endpoints
- JSON parsing with regex fallback preserved

**Decomposer Fallback Chain:**
```
1. NVIDIA meta/llama-3.3-70b-instruct  (fast, reliable JSON)
2. NVIDIA meta/llama-3.1-405b-instruct (stronger, slower)
3. Ollama deepseek-v3.2:cloud          (Ollama cloud)
4. Anthropic claude-sonnet-4-5          (needs API key)
```

#### 3. Fixed `.env`

- Changed `OLLAMA_URL` from `https://api.ollama.com` to `https://ollama.com` (api.ollama.com returns 301 redirect)

---

### Test Results

#### Test 1: HTTP API Decomposition
```bash
POST /swarm/decompose?query=Build+a+Python+script+that+scrapes+HackerNews+top+stories
```

**Result:** ✅ SUCCESS (7.9 seconds)
- Provider: `nvidia/meta/llama-3.3-70b-instruct`
- Status: `decomposed`
- Tasks generated: 5

```json
{
  "job_id": "job_ae5cea469bb0",
  "status": "decomposed",
  "plan": [
    {"id": "task-1", "type": "research", "description": "Research HackerNews API..."},
    {"id": "task-2", "type": "code", "description": "Write Python code to send GET request..."},
    {"id": "task-3", "type": "code", "description": "Write Python code to parse JSON response..."},
    {"id": "task-4", "type": "analyze", "description": "Analyze parsed JSON data..."},
    {"id": "task-5", "type": "write", "description": "Write extracted information to CSV..."}
  ]
}
```

#### Test 2: NATS Publishing
```python
# Direct Python test: decompose + publish to NATS
job = await swarm.decompose('Build a Python script that scrapes HackerNews top stories')
await swarm.publish_tasks(job)
```

**Result:** ✅ SUCCESS
- 5 tasks decomposed and published to NATS JetStream
- Each task routed via ModelRouter to appropriate provider
- Job status: `published`

#### Backend Logs (successful run)
```
INFO:swarm:[swarm] decomposer resolved to nvidia/meta/llama-3.3-70b-instruct (class=openai)
INFO:swarm:[swarm.ai] calling nvidia/meta/llama-3.3-70b-instruct via openai-compatible API
INFO:ai_client:[ai_client] attempt=1/5 model=meta/llama-3.3-70b-instruct
INFO:httpx:HTTP Request: POST https://integrate.api.nvidia.com/v1/chat/completions "HTTP/1.1 200 OK"
INFO:ai_client:[ai_client] success on attempt=1, response length=1364
INFO:swarm:[swarm.ai] JSON parse succeeded via regex fallback
```

---

### Files Changed

| File | Change |
|------|--------|
| `backend/ai_client.py` | **NEW** — Unified async OpenAI-compatible AI caller |
| `backend/swarm.py` | Replaced hardcoded Anthropic with ModelRouter fallback chain |
| `.env` | Fixed `OLLAMA_URL` to `https://ollama.com` |

### Observations

- **NVIDIA NIM** (`meta/llama-3.3-70b-instruct`) is the fastest and most reliable provider for structured JSON output (~6-8s)
- **Ollama Cloud** (`deepseek-v3.2:cloud`) times out on large completions (>90s) — works for small requests
- **DeepSeek on NVIDIA** (`deepseek-ai/deepseek-v3.2`) also times out — model seems to have high latency
- JSON regex fallback is triggered because the model wraps JSON in markdown code blocks — the regex extraction handles this correctly
