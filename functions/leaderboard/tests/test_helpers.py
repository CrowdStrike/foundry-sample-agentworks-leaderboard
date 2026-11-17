"""Unit tests for the pure helpers: static scoring, span-tree building, judge composite."""

# pylint: disable=wrong-import-position  # imports follow the sys.path setup

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aw_client import build_span_tree  # noqa: E402
from scoring import DEFAULT_CONFIG, MAX, merged_config, static_score  # noqa: E402


def _version(**overrides):
    """An agent version that earns full static marks, with `overrides` applied."""
    base = {
        "tools": [{"id": f"mcp/charlotte-mcp/t{i}", "name": f"t{i}"} for i in range(5)],
        "system_prompt": "x" * 400,
        "description": "y" * 120,
        "knowledge_base_ids": ["kb1"],
        "targeting_config": {"agent_to_agent": True},
        "model_config": {"enable_reasoning": True},
    }
    base.update(overrides)
    return base


def test_full_marks_sum_to_100():
    """A fully configured, active agent scores 100."""
    result = static_score(_version(), trace_count=20, version_count=4)
    assert result["score"] == 100
    assert result["breakdown"] == MAX


def test_empty_agent_scores_zero():
    """An empty agent scores 0 on every dimension."""
    result = static_score({}, trace_count=0, version_count=1)
    assert result["score"] == 0
    assert all(v == 0 for v in result["breakdown"].values())


def test_ramps_are_partial_and_capped():
    """Ramped dimensions score partially and cap at their maximum."""
    result = static_score(_version(tools=[{"id": "a"}, {"id": "b"}]), trace_count=10, version_count=100)
    assert result["breakdown"]["tool_breadth"] == 8  # 2/5 of 20
    assert result["breakdown"]["execution_count"] == 10  # 10/20 of 20
    assert result["breakdown"]["version_history"] == MAX["version_history"]


def test_duplicate_tool_ids_count_once():
    """Repeated tool IDs count as one tool."""
    dupes = [{"id": "same"}, {"id": "same"}, {"id": "same"}]
    result = static_score(_version(tools=dupes), trace_count=0, version_count=1)
    assert result["breakdown"]["tool_breadth"] == 4  # 1/5 of 20


def test_scoring_config_overrides_maxima_and_ramps():
    """Scoring config overrides maxima and ramps and ignores unknown or bad values."""
    cfg = {"max": {"tool_breadth": 40, "execution_count": 0}, "full": {"tools": 10}, "bogus": {"x": 1}}
    merged = merged_config(cfg)
    assert merged["max"]["tool_breadth"] == 40 and merged["max"]["execution_count"] == 0
    assert merged["full"]["tools"] == 10 and merged["full"]["executions"] == DEFAULT_CONFIG["full"]["executions"]
    result = static_score(_version(), trace_count=50, version_count=4, config=cfg)
    assert result["breakdown"]["tool_breadth"] == 20  # 5/10 of 40
    assert result["breakdown"]["execution_count"] == 0
    # unknown keys and bad values are ignored, not fatal
    assert merged_config({"max": {"nope": 5, "reasoning": "bad"}})["max"]["reasoning"] == 5


def test_span_tree_links_children_and_sorts():
    """Spans link to their parents and children sort by start time."""
    spans = [
        {"span_id": "c2", "parent_span_id": "root", "start_time": "2026-09-22T10:00:02Z"},
        {"span_id": "root", "parent_span_id": None, "start_time": "2026-09-22T10:00:00Z"},
        {"span_id": "c1", "parent_span_id": "root", "start_time": "2026-09-22T10:00:01Z"},
        {"span_id": "gc", "parent_span_id": "c1", "start_time": "2026-09-22T10:00:01.5Z"},
    ]
    tree = build_span_tree(spans)
    assert tree["span_id"] == "root"
    assert [c["span_id"] for c in tree["children"]] == ["c1", "c2"]
    assert tree["children"][0]["children"][0]["span_id"] == "gc"


def test_span_tree_orphans_become_roots_under_synthetic_parent():
    """Several roots are grouped under a synthetic trace node."""
    spans = [
        {"span_id": "a", "parent_span_id": "missing", "start_time": "2026-09-22T10:00:00Z"},
        {"span_id": "b", "parent_span_id": None, "start_time": "2026-09-22T10:00:01Z"},
    ]
    tree = build_span_tree(spans)
    assert tree["span_type"] == "trace"
    assert [c["span_id"] for c in tree["children"]] == ["a", "b"]


def test_span_tree_empty():
    """No spans means no tree."""
    assert build_span_tree([]) is None
