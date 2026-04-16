# ============================================================
# FILE: wraith.py (Part 1 of 4)
# ============================================================

"""
wraith.py
─────────────────────────────────────────────────────────────
WRAITH — Unified Browser Intelligence Engine

Combines the souls of:
  • Playwright .............. raw browser control, CDP, selectors, network
  • Stagehand ............... AI-powered act/observe/extract/agent primitives
  • Ghostwright ............. stealth evasion, fingerprint masking, anti-detection
  • Phantoma ................ headless presence, multi-identity, session ghosts
  • Daisy Chain ............. passive observation, codebook learning, bubble alerts

Wraith is not any one of these. It is the connective tissue.

Requirements:
    pip install playwright httpx blake3 pydantic
    playwright install chromium
"""

from __future__ import annotations

import os
import re
import json
import random
import asyncio
import hashlib
import logging
import time
import argparse
from enum import Enum, auto
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Any, Callable, Optional, Union, Literal

try:
    from pydantic import BaseModel, Field
except ImportError:
    raise SystemExit("pip install pydantic")

try:
    from playwright.async_api import (
        async_playwright,
        Browser,
        BrowserContext,
        Page,
        Route,
        Request,
        Response,
        Playwright,
    )
except ImportError:
    raise SystemExit("pip install playwright && playwright install chromium")

try:
    import httpx
except ImportError:
    raise SystemExit("pip install httpx")

log = logging.getLogger("wraith")


# ═══════════════════════════════════════════════════════════════
#  CONFIGURATION
# ═══════════════════════════════════════════════════════════════

class WraithConfig(BaseModel):
    cdp_url: str = Field(default="http://localhost:9222")
    headless: bool = False
    ai_provider: Literal["anthropic", "openai", "local"] = "anthropic"
    ai_api_key: str = Field(default_factory=lambda: os.environ.get("WRAITH_API_KEY", ""))
    ai_api_base: str = Field(
        default_factory=lambda: os.environ.get("WRAITH_API_BASE", "https://api.anthropic.com/v1")
    )
    ai_model: str = Field(
        default_factory=lambda: os.environ.get("WRAITH_MODEL", "claude-sonnet-4-20250514")
    )
    stealth_level: Literal["off", "basic", "full", "paranoid"] = "full"
    vault_dir: Path = Path(".wraith")
    codebook_path: Path = Path(".wraith/codebook.jsonl")
    witness_path: Path = Path(".wraith/witness.jsonl")
    identity_dir: Path = Path(".wraith/identities")
    observe_interval: float = 2.0
    act_delay_range: tuple[float, float] = (0.3, 1.2)
    typing_delay_range: tuple[float, float] = (30, 120)
    max_agent_steps: int = 50
    agent_temperature: float = 0.3


# ═══════════════════════════════════════════════════════════════
#  SEALING — Append-only integrity chain
# ═══════════════════════════════════════════════════════════════

def seal(data: dict) -> str:
    raw = json.dumps(data, sort_keys=True, default=str).encode()
    try:
        import blake3
        return blake3.blake3(raw).hexdigest()
    except ImportError:
        return hashlib.sha3_256(raw).hexdigest()


class SealedChain:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _last_hash(self) -> str:
        if not self.path.exists():
            return "genesis"
        for line in reversed(self.path.read_text().strip().split("\n")):
            if line.strip():
                try:
                    return json.loads(line).get("_seal", "genesis")
                except Exception:
                    pass
        return "genesis"

    def append(self, entry: dict) -> dict:
        entry["_prior"] = self._last_hash()
        entry["_ts"] = datetime.now(timezone.utc).isoformat()
        entry["_seal"] = seal(entry)
        with open(self.path, "a") as f:
            f.write(json.dumps(entry, default=str) + "\n")
        return entry

    def read_all(self) -> list[dict]:
        if not self.path.exists():
            return []
        entries = []
        for line in self.path.read_text().strip().split("\n"):
            if line.strip():
                try:
                    entries.append(json.loads(line))
                except Exception:
                    pass
        return entries

    def search(self, query: str, limit: int = 10) -> list[dict]:
        words = query.lower().split()
        scored = []
        for entry in self.read_all():
            text = json.dumps(entry).lower()
            score = sum(1 for w in words if w in text)
            if score > 0:
                scored.append((score, entry))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [e for _, e in scored[:limit]]

    def count(self) -> int:
        if not self.path.exists():
            return 0
        return sum(1 for line in self.path.read_text().strip().split("\n") if line.strip())


# ═══════════════════════════════════════════════════════════════
#  GHOST LAYER — Stealth and fingerprint management
# ═══════════════════════════════════════════════════════════════

VIEWPORT_POOL = [
    {"width": 1920, "height": 1080},
    {"width": 1536, "height": 864},
    {"width": 1440, "height": 900},
    {"width": 1366, "height": 768},
]

USER_AGENT_POOL = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

LOCALE_POOL = ["en-US", "en-GB", "en-CA"]
TIMEZONE_POOL = ["America/New_York", "America/Chicago", "America/Los_Angeles", "Europe/London"]
WEBGL_VENDORS = ["Intel Inc.", "Google Inc. (NVIDIA)"]
WEBGL_RENDERERS = [
    "Intel Iris OpenGL Engine",
    "ANGLE (NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0)",
]


@dataclass
class GhostIdentity:
    name: str
    user_agent: str
    viewport: dict
    locale: str
    timezone_id: str
    color_scheme: str
    webgl_vendor: str
    webgl_renderer: str
    platform: str
    hardware_concurrency: int
    device_memory: int
    max_touch_points: int
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @classmethod
    def generate(cls, name: str | None = None) -> GhostIdentity:
        ua = random.choice(USER_AGENT_POOL)
        platform = "Win32" if "Windows" in ua else ("MacIntel" if "Mac" in ua else "Linux x86_64")
        return cls(
            name=name or f"ghost-{random.randint(1000, 9999)}",
            user_agent=ua,
            viewport=random.choice(VIEWPORT_POOL),
            locale=random.choice(LOCALE_POOL),
            timezone_id=random.choice(TIMEZONE_POOL),
            color_scheme=random.choice(["light", "dark"]),
            webgl_vendor=random.choice(WEBGL_VENDORS),
            webgl_renderer=random.choice(WEBGL_RENDERERS),
            platform=platform,
            hardware_concurrency=random.choice([4, 8, 12]),
            device_memory=random.choice([4, 8, 16]),
            max_touch_points=0,
        )

    def save(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{self.name}.json").write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls, path: Path) -> GhostIdentity:
        data = json.loads(path.read_text())
        return cls(**data)