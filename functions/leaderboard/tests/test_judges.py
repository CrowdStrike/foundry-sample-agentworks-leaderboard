"""Tests for the judge-panel composite and reply cleaning in main.py.

main.py imports the FDK and FalconPy at module level; both are installed for local
tests, and nothing here touches the network.
"""

# pylint: disable=wrong-import-position  # imports follow the sys.path setup

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import DEFAULT_JUDGES, _clean_judge_result, _parse_json, compose  # noqa: E402


def _r(total, verdict="v", **scores):
    """A judge result with `total`, `verdict`, and every dimension at 3 unless overridden."""
    base = {"security_problem": 3, "right_capabilities": 3, "analyst_value": 3, "impact_potential": 3}
    base.update(scores)
    return {"total_score": total, "scores": base, "verdict": verdict}


def test_compose_averages_totals_and_dimensions():
    """Totals and dimensions are averaged; the first configured judge supplies the verdict."""
    results = {
        "anthropic": _r(80, "A", security_problem=5),
        "openai": _r(60, "O", security_problem=1),
        "nvidia": _r(70, "N"),
    }
    out = compose(results, DEFAULT_JUDGES)
    assert out["total_score"] == 70
    assert out["scores"]["security_problem"] == 3  # (5+1+3)/3
    assert out["verdict"] == "A"  # first configured judge leads


def test_compose_skips_failed_judges_and_respects_weights():
    """Failed judges are left out and the rest are weighted."""
    judges = [
        {"key": "anthropic", "name": "a", "weight": 3},
        {"key": "openai", "name": "o", "weight": 1},
        {"key": "nvidia", "name": "n", "weight": 1},
    ]
    results = {"anthropic": _r(80), "openai": _r(40), "nvidia": {"error": "boom"}}
    out = compose(results, judges)
    assert out["total_score"] == 70  # (80*3 + 40*1) / 4


def test_compose_returns_none_when_every_judge_failed():
    """No answers means no composite."""
    assert compose({"anthropic": {"error": "x"}, "openai": {"error": "y"}}, DEFAULT_JUDGES) is None


def test_clean_judge_result_clamps_and_validates():
    """Scores are clamped to range and a missing total raises."""
    out = _clean_judge_result({"total_score": 140, "scores": {"security_problem": 9, "analyst_value": 0}, "verdict": "ok"})
    assert out["total_score"] == 100
    assert out["scores"] == {"security_problem": 5, "analyst_value": 1}
    with pytest.raises(ValueError):
        _clean_judge_result({"scores": {}, "verdict": "missing total"})


def test_compose_weight_zero_mutes_a_judge():
    """A weight-0 judge counts toward neither the score nor the verdict."""
    judges = [{"key": "anthropic", "name": "a", "weight": 1}, {"key": "openai", "name": "o", "weight": 0}]
    out = compose({"anthropic": _r(90, "A"), "openai": _r(10, "O")}, judges)
    assert out["total_score"] == 90
    assert out["verdict"] == "A"
    assert compose({"openai": _r(10)}, judges) is None  # only a muted judge answered


@pytest.mark.parametrize("reply", [
    [{"total_score": 80, "verdict": "x"}],
    {"total_score": [85], "verdict": "x"},
    {"total_score": "high", "verdict": "x"},
    {"total_score": 80, "scores": ["bad"], "verdict": "x"},
    {"total_score": 80, "scores": {"security_problem": {"v": 3}}, "verdict": "x"},
])
def test_clean_judge_result_rejects_malformed_shapes_with_value_error(reply):
    """Malformed replies raise ValueError rather than TypeError."""
    with pytest.raises(ValueError):
        _clean_judge_result(reply)


def test_parse_json_recovers_a_score_after_leading_prose():
    """A judge that explains itself before its JSON still yields the score (the NVIDIA judge does)."""
    reply = ('Based on my analysis using the Leaderboard Judging Rubric:\n\n'
             '{"scores": {"security_problem": 4, "right_capabilities": 5, "analyst_value": 4, '
             '"impact_potential": 4}, "total_score": 76, "verdict": "Triages phishing alerts."}')
    result = _clean_judge_result(_parse_json(reply))
    assert result["total_score"] == 76
    assert result["scores"]["right_capabilities"] == 5


def test_parse_json_rejects_a_reply_with_no_json():
    """Prose with no JSON object is an error, not an empty score."""
    with pytest.raises(ValueError):
        _parse_json("I could not score this agent.")
