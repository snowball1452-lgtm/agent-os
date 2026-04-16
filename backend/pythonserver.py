import logging
from datetime import datetime, timezone
from typing import Optional, List

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from sovereign_memory_prod import SovereignMemoryProd
from self_healing import SelfHealingEngine
from swarm import SwarmOrchestrator
from self_healing_patch import patch_self_healing
from swarm_health_checks import add_swarm_checks

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class WriteRequest(BaseModel):
    content: str
    embedding: Optional[List[float]] = None
    sigma: float = 0.5
    modality: str = "text"
    source: str = "api"
    session_id: Optional[str] = None


class QueryRequest(BaseModel):
    query_text: str = ""
    query_embedding: Optional[List[float]] = None
    query_sigma: float = 1.0
    top_k: int = 5
    min_relevance: float = 0.01
    session_id: Optional[str] = None


class ProveRequest(BaseModel):
    address: str
    session_id: Optional[str] = None


class VerifyRequest(BaseModel):
    session_id: Optional[str] = None


app = FastAPI(title="Sovereign Memory API", version="2.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

_memory_instances: dict[str, SovereignMemoryProd] = {}
_healing_engine = SelfHealingEngine()
patch_self_healing(_healing_engine)
_swarm = SwarmOrchestrator()


def get_memory(session_id: str = None) -> SovereignMemoryProd:
    sid = session_id or "default"
    if sid not in _memory_instances:
        _memory_instances[sid] = SovereignMemoryProd(session_id=sid)
    return _memory_instances[sid]


add_swarm_checks(_healing_engine, memory=get_memory("default"))


@app.on_event("startup")
async def startup():
    try:
        await _swarm.connect()
    except Exception as e:
        logger.warning(f"Swarm connect failed (continuing degraded): {e}")


@app.on_event("shutdown")
async def shutdown():
    await _swarm.close()


@app.post("/memory/write")
async def write_memory(request: WriteRequest):
    try:
        mem = get_memory(request.session_id)
        address = mem.write(request.content, request.embedding, request.sigma, request.modality, request.source)
        leaf_hash = mem._leaf_cache[address].leaf_hash if address in mem._leaf_cache else ""
        return {
            "address": address,
            "leaf_hash": leaf_hash,
            "root_hash": mem.root_hash() or "",
            "session_id": mem.session_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/memory/query")
async def query_memory(request: QueryRequest):
    try:
        mem = get_memory(request.session_id)
        return mem.query(
            query_text=request.query_text,
            query_embedding=request.query_embedding,
            query_sigma=request.query_sigma,
            top_k=request.top_k,
            min_relevance=request.min_relevance,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/memory/prove")
async def prove_memory(request: ProveRequest):
    try:
        mem = get_memory(request.session_id)
        proof = mem.prove(request.address)
        return proof.__dict__
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/memory/prove/{address}")
async def prove_memory_get(address: str, session_id: Optional[str] = None):
    try:
        mem = get_memory(session_id)
        proof = mem.prove(address)
        return {
            "address": proof.address,
            "leaf_hash": proof.leaf_hash,
            "root_hash": proof.root_hash,
            "valid": proof.valid,
            "failure_reason": proof.failure_reason,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/memory/verify")
async def verify_all(request: VerifyRequest):
    return get_memory(request.session_id).verify_all()


@app.get("/memory/status")
async def memory_status(session_id: Optional[str] = None):
    stats = get_memory(session_id).stats()
    return {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat(), "total_memories": stats["total_memories"], "sessions": list(_memory_instances.keys())}


@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.post("/healing/check")
async def run_health_check():
    result = await _healing_engine.run_health_check()
    return {"score": result.score, "overall_status": result.overall_status, "checks": [c.__dict__ for c in result.checks]}


@app.post("/swarm/decompose")
async def swarm_decompose(query: str):
    job = await _swarm.decompose(query)
    return {"job_id": job.id, "status": job.status, "plan": [t.__dict__ for t in job.tasks]}


@app.get("/swarm/job/{job_id}")
async def swarm_job_status(job_id: str):
    job = _swarm.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "id": job.id,
        "query": job.goal,
        "status": job.status,
        "tasks": [t.__dict__ for t in job.tasks],
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8765, log_level="info")