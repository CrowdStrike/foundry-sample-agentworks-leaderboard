"""Static quality score for an AgentWorks agent (0-100).

Reconstructed from the scoring table in the original project README. The
original implementation lived in a private falcon-mcp module that is not
published, so the thresholds inside each bucket are our own. Every bucket
ramps linearly to its maximum.

Both the maxima and the ramp points are tunable without a redeploy: store a
`scoring` object in the `leaderboard_settings` collection (record `judge_agents`)
with any subset of the keys in DEFAULT_CONFIG, for example
`{"max": {"tool_breadth": 30, "execution_count": 10}, "full": {"tools": 8}}`.

| Dimension        | Default max | Signal                                   | Ramp key / full value |
|------------------|-------------|------------------------------------------|-----------------------|
| Execution count  | 20          | Number of recorded runs                  | executions / 20 runs  |
| Tool breadth     | 20          | Count of distinct tools wired up         | tools / 5 tools       |
| System prompt    | 15          | Meaningful, non-empty prompt             | prompt_chars / 400    |
| Version history  | 15          | Multiple saved versions                  | versions / 4          |
| Description      | 10          | Non-empty, adequately detailed           | description_chars/120 |
| Knowledge base   | 10          | Has an attached knowledge base           | all or nothing        |
| A2A tool         |  5          | Exposed as a tool for other agents       | all or nothing        |
| Reasoning        |  5          | Reasoning/thinking enabled               | all or nothing        |
"""

from __future__ import annotations

from typing import Any, Dict, Optional

DEFAULT_CONFIG: Dict[str, Dict[str, int]] = {
    "max": {
        "execution_count": 20,
        "tool_breadth": 20,
        "system_prompt": 15,
        "version_history": 15,
        "description": 10,
        "knowledge_base": 10,
        "a2a_tool": 5,
        "reasoning": 5,
    },
    # The value at which each ramped bucket reaches its maximum.
    "full": {
        "executions": 20,
        "tools": 5,
        "prompt_chars": 400,
        "versions": 4,
        "description_chars": 120,
    },
}

# Backwards-compatible alias used by tests and docs.
MAX = DEFAULT_CONFIG["max"]


def merged_config(config: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """DEFAULT_CONFIG with any provided overrides applied; unknown keys are ignored."""
    out = {"max": dict(DEFAULT_CONFIG["max"]), "full": dict(DEFAULT_CONFIG["full"])}
    for section in ("max", "full"):
        for k, v in ((config or {}).get(section) or {}).items():
            if k in out[section]:
                try:
                    out[section][k] = max(0, int(v))
                except (TypeError, ValueError):
                    pass
    return out


def _ramp(value: float, full: float, maximum: int) -> int:
    if value <= 0 or full <= 0:
        return 0
    return int(round(min(value / full, 1.0) * maximum))


def static_score(version: Dict[str, Any], trace_count: int, version_count: int,
                 config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return {"score": int, "breakdown": {dimension: points}} for an agent version.

    `version` is the agent's `active_version` object from
    GET /agentic-studio/entities/agents/v2.
    """
    cfg = merged_config(config)
    mx, full = cfg["max"], cfg["full"]
    tools = version.get("tools") or []
    tool_names = {t.get("id") or t.get("name") for t in tools if isinstance(t, dict)}
    prompt = (version.get("system_prompt") or "").strip()
    description = (version.get("description") or "").strip()
    kb_ids = version.get("knowledge_base_ids") or []
    targeting = version.get("targeting_config") or {}
    model_config = version.get("model_config") or {}

    breakdown = {
        "execution_count": _ramp(trace_count, full["executions"], mx["execution_count"]),
        "tool_breadth": _ramp(len(tool_names), full["tools"], mx["tool_breadth"]),
        "system_prompt": _ramp(len(prompt), full["prompt_chars"], mx["system_prompt"]),
        # A single saved version is the floor; history starts counting at the second.
        "version_history": _ramp(max(version_count - 1, 0), max(full["versions"] - 1, 1), mx["version_history"]),
        "description": _ramp(len(description), full["description_chars"], mx["description"]),
        "knowledge_base": mx["knowledge_base"] if kb_ids else 0,
        "a2a_tool": mx["a2a_tool"] if targeting.get("agent_to_agent") else 0,
        "reasoning": mx["reasoning"] if model_config.get("enable_reasoning") else 0,
    }
    return {"score": sum(breakdown.values()), "breakdown": breakdown}
