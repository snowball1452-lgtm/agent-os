"""
Reasoning Engine — Ported from MoltBot's reasoning skills.
Combines three reasoning levels into a unified engine for the Agent OS agent loop:

  L1  — Intentionality Prediction: Predicts user intent before responding
  L4  — Temporal Reasoning: Time-aware task prioritization  
  L11 — Cognitive Load Management: Adapts verbosity to user bandwidth
"""

import re
import json
import math
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, Dict, List

logger = logging.getLogger(__name__)

REASONING_DIR = Path(".reasoning")

# ============================================================================
# L1 — Intentionality Prediction
# ============================================================================

INTENT_SIGNALS = {
    "question": {
        "patterns": [r"\?$", r"^(what|who|where|when|why|how|can you|could you|do you|is there|are there)\b"],
        "keywords": ["explain", "tell me", "clarify", "help me understand", "what is", "how do"],
        "weight": 1.0,
    },
    "action": {
        "patterns": [r"^(do|make|create|build|write|send|schedule|set|add|remove|delete|update|fix|run|get|fetch|find|show|list)\b"],
        "keywords": ["please", "can you do", "i need you to", "go ahead", "asap", "now"],
        "weight": 1.2,
    },
    "learning": {
        "patterns": [r"^(teach|help me learn|explain|show me how|how does|what's the difference|compare)\b"],
        "keywords": ["understand", "learn", "difference between", "concept"],
        "weight": 0.9,
    },
    "social": {
        "patterns": [r"^(hi|hey|hello|good morning|good evening|how are you|what's up)\b"],
        "keywords": ["thanks", "thank you", "great", "awesome", "nice work"],
        "weight": 0.7,
    },
    "complaint": {
        "patterns": [r"^(this|that|it) (isn't|doesn't|won't|can't|fails|broke|wrong)"],
        "keywords": ["not working", "broken", "failed", "error", "wrong", "issue", "problem", "bug"],
        "weight": 1.1,
    },
    "creative": {
        "patterns": [r"^(imagine|write me|draft|design|generate|come up with|brainstorm)\b"],
        "keywords": ["idea", "concept", "story", "poem", "draft", "template", "design"],
        "weight": 0.85,
    },
}

URGENCY_SIGNALS = {
    "high": ["urgent", "asap", "immediately", "right now", "critical", "emergency", "deadline", "today"],
    "medium": ["soon", "when you can", "by tomorrow", "this week"],
    "low": ["whenever", "no rush", "eventually", "sometime", "later"],
}

RESPONSE_STYLES = {
    "question": "informative — explain clearly, include examples",
    "action": "confirmatory + brief — do the thing, summarize what was done",
    "learning": "educational — step-by-step, analogies welcome",
    "social": "warm + brief — acknowledge, be friendly, don't lecture",
    "complaint": "empathetic + solution-focused — acknowledge issue first",
    "creative": "expansive — explore options, be imaginative",
}


def predict_intent(message: str) -> Dict:
    """L1: Predict user intent from message text."""
    msg_lower = message.lower().strip()
    scores = {}

    for intent, config in INTENT_SIGNALS.items():
        score = 0.0
        for pattern in config["patterns"]:
            if re.search(pattern, msg_lower, re.IGNORECASE):
                score += 0.5
        for keyword in config["keywords"]:
            if keyword in msg_lower:
                score += 0.3
        scores[intent] = round(score * config["weight"], 3)

    total = sum(scores.values()) or 1.0
    normalized = {k: round(v / total, 3) for k, v in scores.items()}
    ranked = sorted(normalized.items(), key=lambda x: x[1], reverse=True)

    primary = ranked[0][0]
    secondary = ranked[1][0] if ranked[1][1] > 0.1 else None
    confidence = ranked[0][1]

    if confidence < 0.1:
        primary = "question"
        confidence = 0.5

    urgency = "medium"
    for level, signals in URGENCY_SIGNALS.items():
        if any(sig in msg_lower for sig in signals):
            urgency = level
            break

    return {
        "primary_intent": primary,
        "secondary_intent": secondary,
        "intent_scores": normalized,
        "urgency": urgency,
        "confidence": round(confidence, 2),
        "recommended_style": RESPONSE_STYLES.get(primary, "balanced"),
    }


# ============================================================================
# L4 — Temporal Reasoning
# ============================================================================

TIME_PATTERNS = [
    (r"\btoday\b", 0), (r"\btonigh?t\b", 0), (r"\bthis morning\b", 0),
    (r"\btomorrow\b", 1), (r"\bday after tomorrow\b", 2),
    (r"\bthis week\b", 5), (r"\bnext week\b", 7),
    (r"\bthis month\b", 20), (r"\bnext month\b", 30),
    (r"\bno rush\b", 90), (r"\beventually\b", 90),
]

IMPORTANCE_SIGNALS = {
    "critical": 1.0, "urgent": 0.9, "important": 0.8, "essential": 0.8,
    "must": 0.85, "need to": 0.7, "should": 0.5, "want to": 0.4,
    "could": 0.3, "might": 0.25, "whenever": 0.2,
}


def analyze_temporal(task: str, context: str = "") -> Dict:
    """L4: Analyze temporal constraints, compute priority score."""
    combined = f"{task} {context}".lower()

    # Extract deadline
    deadline_days = None
    deadline_label = "no deadline"

    hours_match = re.search(r"in (\d+) hours?", combined)
    if hours_match:
        h = int(hours_match.group(1))
        deadline_days = round(h / 24, 2)
        deadline_label = f"in {h} hours"

    if deadline_days is None:
        days_match = re.search(r"in (\d+) days?", combined)
        if days_match:
            deadline_days = float(days_match.group(1))
            deadline_label = f"in {int(deadline_days)} days"

    if deadline_days is None:
        for pattern, days in TIME_PATTERNS:
            if days is not None and re.search(pattern, combined):
                deadline_days = float(days)
                deadline_label = pattern.strip(r"\b").replace("\\", "")
                break

    # Extract importance
    importance = 0.4
    for signal, value in sorted(IMPORTANCE_SIGNALS.items(), key=lambda x: x[1], reverse=True):
        if signal in combined:
            importance = value
            break

    # Urgency from deadline
    if deadline_days is None:
        urgency = 0.3
    elif deadline_days <= 0:
        urgency = 1.0
    elif deadline_days <= 1:
        urgency = 0.95
    elif deadline_days <= 7:
        urgency = 0.6
    else:
        urgency = max(0.15, 0.8 - (deadline_days / 60))

    # Priority = (importance × urgency) / log(deadline + 1)
    time_factor = math.log(max(deadline_days or 1, 1) + 1)
    priority = (importance * urgency) / time_factor if time_factor else importance * urgency
    priority = round(min(priority, 1.0), 3)

    # Recommendation
    if priority > 0.8 or urgency >= 0.95:
        recommendation = "HANDLE NOW — Critical priority."
    elif priority > 0.6:
        recommendation = "Handle today — High priority."
    elif priority > 0.4:
        recommendation = "Schedule this week — Medium priority."
    elif priority > 0.2:
        recommendation = "Add to backlog — Low priority."
    else:
        recommendation = "Park it — Very low priority."

    return {
        "deadline_days": deadline_days,
        "deadline_label": deadline_label,
        "urgency_score": round(urgency, 2),
        "importance_score": round(importance, 2),
        "priority_score": priority,
        "recommendation": recommendation,
    }


def rank_tasks(tasks: List[str]) -> List[Dict]:
    """Rank multiple tasks by priority score. Highest first."""
    analyzed = [{"task": t, **analyze_temporal(t)} for t in tasks]
    return sorted(analyzed, key=lambda x: x["priority_score"], reverse=True)


# ============================================================================
# L11 — Cognitive Load Management
# ============================================================================

VERBOSITY_LEVELS = {
    "minimal": {"max_words": 40, "bullets": False, "examples": False, "reasoning": False,
                "instruction": "1-2 sentences max. Only the essential answer."},
    "concise": {"max_words": 120, "bullets": True, "examples": False, "reasoning": False,
                "instruction": "Short paragraph. Core answer + 1 reason."},
    "normal": {"max_words": 300, "bullets": True, "examples": True, "reasoning": True,
               "instruction": "Balanced response. Answer + context + 1 example."},
    "detailed": {"max_words": 700, "bullets": True, "examples": True, "reasoning": True,
                 "instruction": "Full explanation with reasoning, examples, and alternatives."},
}

HIGH_LOAD_TRIGGERS = ["busy", "quick question", "briefly", "tldr", "short version", "in a rush", "hurry"]
LOW_LOAD_TRIGGERS = ["explain in detail", "tell me everything", "walk me through", "deep dive", "comprehensive"]


def assess_cognitive_load(message: str, message_history: List[str] = None) -> Dict:
    """L11: Assess cognitive load and recommend verbosity."""
    msg_lower = message.lower()
    history = message_history or []
    avg_length = sum(len(m) for m in [message] + history) / max(len([message] + history), 1)
    recent_count = len(history)

    load = "medium"
    for sig in HIGH_LOAD_TRIGGERS:
        if sig in msg_lower:
            load = "high"
            break
    if load == "medium":
        for sig in LOW_LOAD_TRIGGERS:
            if sig in msg_lower:
                load = "low"
                break
    if load == "medium":
        if avg_length < 25 and recent_count > 5:
            load = "high"
        elif avg_length > 200:
            load = "low"

    verbosity_map = {"critical": "minimal", "high": "concise", "medium": "normal", "low": "detailed"}
    verbosity = verbosity_map.get(load, "normal")
    style = VERBOSITY_LEVELS[verbosity]

    return {
        "load_level": load,
        "verbosity": verbosity,
        "max_words": style["max_words"],
        "instruction": style["instruction"],
        "include_examples": style["examples"],
        "include_reasoning": style["reasoning"],
    }


# ============================================================================
# Unified Reasoning Pipeline — Wire into agent loop
# ============================================================================

def reason_about_input(message: str, message_history: List[str] = None) -> Dict:
    """
    Run all reasoning levels on a user message.
    Returns a combined reasoning context to inject into the agent loop.
    """
    intent = predict_intent(message)
    temporal = analyze_temporal(message)
    cognitive = assess_cognitive_load(message, message_history)

    return {
        "intent": intent,
        "temporal": temporal,
        "cognitive": cognitive,
        "reasoning_summary": {
            "primary_intent": intent["primary_intent"],
            "urgency": intent["urgency"],
            "priority": temporal["priority_score"],
            "verbosity": cognitive["verbosity"],
            "style": intent["recommended_style"],
            "instruction": cognitive["instruction"],
        },
    }
