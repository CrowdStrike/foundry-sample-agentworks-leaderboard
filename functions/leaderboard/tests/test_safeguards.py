"""Tests for the safeguards on the evaluate and categorize handlers: the re-run cooldown, the refusal to judge the
app's own agents, and 500 responses that never carry an exception's message."""

import sys
from datetime import datetime, timedelta, timezone
from logging import getLogger
from pathlib import Path

import pytest

from crowdstrike.foundry.function import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

# pylint: disable=wrong-import-position,wrong-import-order,import-error  # resolvable only after the sys.path setup
import main  # noqa: E402
from test_backend import FakeCategorizerAW, FakeStorage, _agent  # noqa: E402
# pylint: enable=wrong-import-position,wrong-import-order,import-error
# pylint: disable=protected-access  # the cooldown helper and the route table are the units under test

JUDGE = "AgentWorks Leaderboard Judge (Anthropic)"
CONTEXT = main.Context  # the real class, kept before a test replaces main.Context with a factory


def _stamp(seconds_ago):
    """An ISO timestamp, as the handlers store it, from `seconds_ago` seconds before now."""
    then = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return then.isoformat(timespec="seconds").replace("+00:00", "Z")


def _call(monkeypatch, path, objects=None, settings=None, agents=None, agent_id="a001", reply="Incident Response"):
    """Call the handler at `path` for `agent_id`; answer (response, fake AgentWorks)."""
    ctx = CONTEXT.__new__(CONTEXT)
    ctx.settings = {"agent_ids": {main.CATEGORIZER_NAME: "cat", JUDGE: "judge"}, **(settings or {})}
    ctx.store = main.Store(FakeStorage(objects))
    ctx.aw = FakeCategorizerAW(agents or [_agent(1)], reply)
    monkeypatch.setattr(main, "Context", lambda: ctx)
    req = Request()
    req.body = {"agent_id": agent_id}
    handler = main.FUNC._router._routes[path]["POST"].func
    return handler(req, None, getLogger("t")), ctx.aw


# ── the re-run cooldown ───────────────────────────────────────────────────────────────────────────────────────────

def test_evaluate_refuses_an_agent_evaluated_inside_the_cooldown_and_invokes_no_judge(monkeypatch):
    """A repeat evaluate inside the window is refused with when it ran and how long to wait, before any judge runs."""
    stored = {(main.EVALUATIONS, "a001"): {"agent_id": "a001", "evaluated_at": _stamp(120)}}
    resp, aw = _call(monkeypatch, "/api/evaluate", stored)
    assert resp.code == 429
    assert resp.body["error"] == "Evaluated 2 minutes ago. Try again in 3 minutes."
    assert aw.prompts == []


def test_categorize_refuses_an_agent_categorized_inside_the_cooldown_and_invokes_no_categorizer(monkeypatch):
    """A repeat categorize inside the window is refused before the Categorizer runs."""
    stored = {(main.CATEGORIES, "a001"): {"agent_id": "a001", "category": "Incident Response",
                                          "categorized_at": _stamp(30)}}
    resp, aw = _call(monkeypatch, "/api/categorize", stored)
    assert resp.code == 429
    assert resp.body["error"] == "Categorized less than a minute ago. Try again in 5 minutes."
    assert aw.prompts == []


def test_categorize_runs_again_once_the_cooldown_has_passed(monkeypatch):
    """Once the window has passed, the Categorizer runs again."""
    stored = {(main.CATEGORIES, "a001"): {"agent_id": "a001", "category": "Incident Response",
                                          "categorized_at": _stamp(301)}}
    resp, aw = _call(monkeypatch, "/api/categorize", stored)
    assert resp.code == 200 and resp.body == {"category": "Incident Response"}
    assert len(aw.prompts) == 1


def test_a_record_without_a_successful_run_never_blocks_a_retry(monkeypatch):
    """A failed run stores no time, so the agent's category record from the tool call alone doesn't block."""
    stored = {(main.CATEGORIES, "a001"): {"agent_id": "a001", "category": "Incident Response"}}
    resp, aw = _call(monkeypatch, "/api/categorize", stored)
    assert resp.code == 200
    assert len(aw.prompts) == 1


def test_a_failed_categorize_leaves_no_time_so_the_next_call_runs(monkeypatch):
    """A reply outside the taxonomy is an error, and the very next call goes ahead instead of being refused."""
    resp, aw = _call(monkeypatch, "/api/categorize", reply="Made Up")
    assert resp.code == 502
    resp, aw = _call(monkeypatch, "/api/categorize", reply="Made Up")
    assert resp.code == 502 and len(aw.prompts) == 1


def test_a_cooldown_of_zero_turns_the_check_off(monkeypatch):
    """rerun_cooldown_s 0 in the settings record turns the check off."""
    stored = {(main.CATEGORIES, "a001"): {"agent_id": "a001", "category": "Incident Response",
                                          "categorized_at": _stamp(10)}}
    resp, aw = _call(monkeypatch, "/api/categorize", stored, settings={"rerun_cooldown_s": 0})
    assert resp.code == 200 and len(aw.prompts) == 1


@pytest.mark.parametrize("seconds_ago, window, expected", [
    (0, 300, "Evaluated less than a minute ago. Try again in 5 minutes."),
    (61, 300, "Evaluated 1 minute ago. Try again in 4 minutes."),
    (299, 300, "Evaluated 4 minutes ago. Try again in 1 minute."),
    (600, 3600, "Evaluated 10 minutes ago. Try again in 50 minutes."),
], ids=["just-now", "one-minute", "last-second", "custom-window"])
def test_cooldown_refusal_says_how_long_ago_and_how_long_to_wait(seconds_ago, window, expected):
    """The refusal rounds the time since the run down and the time left up, in whole minutes."""
    resp = main._cooldown_refusal(_stamp(seconds_ago), {"rerun_cooldown_s": window}, "Evaluated")
    assert resp.code == 429 and resp.body["error"] == expected


@pytest.mark.parametrize("last_run", [None, "", "not a time", _stamp(300), _stamp(-60)],
                         ids=["never-run", "empty", "unparsable", "window-ended", "future"])
def test_cooldown_refusal_allows_a_run_when_no_recent_success_is_on_record(last_run):
    """No time, an unreadable one, a window that has ended, or a time in the future never blocks a run."""
    assert main._cooldown_refusal(last_run, {}, "Evaluated") is None


# ── the app's own agents ──────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", ["/api/evaluate", "/api/categorize"])
def test_the_apps_own_agents_answer_404_like_a_missing_agent_and_are_never_invoked(monkeypatch, path):
    """A verdict or category on the app's judge could repeat its instructions, so it can't be targeted, and the
    answer doesn't confirm that it exists."""
    judge = {"id": "judge", "active_version": {"name": JUDGE, "tools": []}}
    resp, aw = _call(monkeypatch, path, agents=[_agent(1), judge], agent_id="judge")
    missing, _ = _call(monkeypatch, path, agents=[_agent(1)], agent_id="nope")
    assert resp.code == 404 and resp.body["error"] == "agent judge not found"
    assert missing.code == 404 and missing.body["error"] == "agent nope not found"
    assert aw.prompts == []


def test_an_agent_pinned_by_id_in_settings_is_refused_even_with_an_ordinary_name(monkeypatch):
    """An app agent pinned under agent_ids is refused even after it's renamed."""
    pinned = {"id": "p1", "active_version": {"name": "Renamed agent", "tools": []}}
    resp, aw = _call(monkeypatch, "/api/categorize", agents=[pinned], agent_id="p1",
                     settings={"agent_ids": {main.CATEGORIZER_NAME: "p1"}})
    assert resp.code == 404
    assert aw.prompts == []


# ── 500 responses ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_an_unexpected_failure_answers_500_with_the_type_but_not_the_message(monkeypatch):
    """The message can name collections and keys, so the caller sees only the exception type."""
    ctx = CONTEXT.__new__(CONTEXT)
    ctx.settings = {"agent_ids": {main.CATEGORIZER_NAME: "cat"}}
    ctx.store = main.Store(FakeStorage(fail=500))
    ctx.aw = FakeCategorizerAW([_agent(1)], "Incident Response")
    monkeypatch.setattr(main, "Context", lambda: ctx)
    req = Request()
    req.body = {"agent_id": "a001"}
    resp = main.FUNC._router._routes["/api/categorize"]["POST"].func(req, None, getLogger("t"))
    assert resp.code == 500
    assert resp.body["error"] == "unexpected error (RuntimeError)"
    assert main.CATEGORIES not in resp.body["error"] and "boom" not in resp.body["error"]
