import json
import math
import time
from pathlib import Path
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Optional, List, Dict

import blake3


def b3(data: bytes) -> str:
    return blake3.blake3(data).hexdigest()


def b3_json(obj) -> str:
    return b3(json.dumps(obj, sort_keys=True, default=str).encode())


@dataclass
class GaussianMemory:
    address: str
    content: str
    embedding: List[float]
    sigma: float
    modality: str
    source: str
    timestamp: str
    leaf_hash: str
    prior_leaf_hash: str

    @classmethod
    def create(cls, content: str, embedding: List[float], sigma: float, modality: str, source: str, prior_leaf_hash: str):
        address = b3(content.encode())
        timestamp = datetime.now(timezone.utc).isoformat()
        payload = {
            "address": address,
            "content": content,
            "embedding": embedding,
            "sigma": sigma,
            "modality": modality,
            "source": source,
            "timestamp": timestamp,
            "prior_leaf_hash": prior_leaf_hash,
        }
        leaf_hash = b3_json(payload)
        return cls(**payload, leaf_hash=leaf_hash)

    def relevance(self, query_emb: List[float], query_sigma: float = 1.0) -> float:
        if not self.embedding or not query_emb or len(self.embedding) != len(query_emb):
            return 0.0
        combined_sigma = math.sqrt(self.sigma**2 + query_sigma**2)
        dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(self.embedding, query_emb)))
        return math.exp(-0.5 * (dist / max(combined_sigma, 1e-10)) ** 2)

    def verify(self) -> bool:
        payload = {
            "address": self.address,
            "content": self.content,
            "embedding": self.embedding,
            "sigma": self.sigma,
            "modality": self.modality,
            "source": self.source,
            "timestamp": self.timestamp,
            "prior_leaf_hash": self.prior_leaf_hash,
        }
        return b3_json(payload) == self.leaf_hash


@dataclass
class MerkleProof:
    address: str
    leaf_hash: str
    branch_hash: str
    root_hash: str
    root_sealed_at: str
    valid: bool
    failure_reason: str = ""


class SovereignMemoryProd:
    STORE_DIR = Path(".sovereign_memory_prod")

    def __init__(self, session_id: Optional[str] = None):
        self.session_id = session_id or f"session_{int(time.time())}"
        self.STORE_DIR.mkdir(parents=True, exist_ok=True)
        (self.STORE_DIR / "leaves").mkdir(exist_ok=True)
        (self.STORE_DIR / "roots").mkdir(exist_ok=True)
        self._leaf_cache: Dict[str, GaussianMemory] = {}
        self._last_leaf_hash = "genesis"
        self._load_cache()

    def write(self, content: str, embedding: Optional[List[float]] = None, sigma: float = 0.5, modality: str = "text", source: str = "api") -> str:
        emb = embedding or self._pseudo_embedding(content)
        mem = GaussianMemory.create(content, emb, sigma, modality, source, self._last_leaf_hash)
        if mem.address in self._leaf_cache:
            return mem.address

        (self.STORE_DIR / "leaves" / f"{mem.address}.json").write_text(json.dumps(asdict(mem), indent=2))
        self._leaf_cache[mem.address] = mem
        self._last_leaf_hash = mem.leaf_hash
        self._seal_root()
        return mem.address

    def query(self, query_text: str = "", query_embedding: Optional[List[float]] = None, query_sigma: float = 1.0, top_k: int = 5, min_relevance: float = 0.01):
        if not self._leaf_cache:
            return []
        query_emb = query_embedding or self._pseudo_embedding(query_text)
        scored = []
        for mem in self._leaf_cache.values():
            relevance = mem.relevance(query_emb, query_sigma)
            if relevance < min_relevance:
                continue
            scored.append({
                "address": mem.address,
                "content": mem.content,
                "relevance": round(relevance, 4),
                "sigma": mem.sigma,
                "modality": mem.modality,
                "source": mem.source,
                "sealed_at": mem.timestamp,
                "timestamp": mem.timestamp,
                "verified": mem.verify(),
                "corruption_detected": not mem.verify(),
            })
        scored.sort(key=lambda x: x["relevance"], reverse=True)
        return scored[:top_k]

    def prove(self, address: str) -> MerkleProof:
        mem = self._leaf_cache.get(address)
        if not mem:
            return MerkleProof(address=address, leaf_hash="", branch_hash="", root_hash="", root_sealed_at="", valid=False, failure_reason="Memory not found")
        if not mem.verify():
            return MerkleProof(address=address, leaf_hash=mem.leaf_hash, branch_hash="", root_hash="", root_sealed_at="", valid=False, failure_reason="Corruption detected")
        root = self._current_root()
        return MerkleProof(
            address=address,
            leaf_hash=mem.leaf_hash,
            branch_hash=root["root_hash"] if root else "",
            root_hash=root["root_hash"] if root else "",
            root_sealed_at=root["sealed_at"] if root else "",
            valid=bool(root),
            failure_reason="" if root else "No root found",
        )

    def verify_all(self):
        corrupted = [m.address for m in self._leaf_cache.values() if not m.verify()]
        root = self._current_root()
        return {
            "total_memories": len(self._leaf_cache),
            "verified": len(self._leaf_cache) - len(corrupted),
            "corrupted": len(corrupted),
            "forest_clean": len(corrupted) == 0,
            "root_hash": root["root_hash"] if root else "",
        }

    def stats(self):
        root = self._current_root()
        return {
            "total_memories": len(self._leaf_cache),
            "session_id": self.session_id,
            "root_hash": root["root_hash"] if root else "",
            "root_sealed_at": root["sealed_at"] if root else "",
        }

    def root_hash(self) -> Optional[str]:
        root = self._current_root()
        return root["root_hash"] if root else None

    def _seal_root(self):
        leaf_hashes = sorted([m.leaf_hash for m in self._leaf_cache.values()])
        root_hash = b3("".join(leaf_hashes).encode()) if leaf_hashes else ""
        payload = {"root_hash": root_hash, "sealed_at": datetime.now(timezone.utc).isoformat(), "session_id": self.session_id, "total_memories": len(self._leaf_cache)}
        (self.STORE_DIR / "roots" / f"{int(time.time()*1000)}.json").write_text(json.dumps(payload, indent=2))

    def _current_root(self):
        roots = sorted((self.STORE_DIR / "roots").glob("*.json"), reverse=True)
        if not roots:
            return None
        return json.loads(roots[0].read_text())

    def _pseudo_embedding(self, text: str, dims: int = 64):
        h = b3(text.encode())
        while len(h) < dims * 2:
            h += b3(h.encode())
        return [int(h[i*2:(i*2)+2], 16) / 255.0 for i in range(dims)]

    def _load_cache(self):
        for f in (self.STORE_DIR / "leaves").glob("*.json"):
            try:
                mem = GaussianMemory(**json.loads(f.read_text()))
                self._leaf_cache[mem.address] = mem
                self._last_leaf_hash = mem.leaf_hash
            except Exception:
                continue
