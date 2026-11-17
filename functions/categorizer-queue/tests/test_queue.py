"""Unit tests for the Categorizer queue, with fake FalconPy clients (no network)."""

# pylint: disable=wrong-import-position,too-few-public-methods  # main is imported after the sys.path setup; fakes are minimal

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main  # noqa: E402


def _agent(agent_id, name, **extra):
    av = {"name": name, "description": "d" * 400, "system_prompt": "p" * 600,
          "tools": [{"name": "search"}, {"name_override": "contain"}, "not-a-dict"]}
    return {"id": agent_id, "active_version": av, **extra}


class FakeAgents:
    """Fake FalconPy Agents client that serves a fixed set of agents."""

    def __init__(self, agents, page=2):
        self.agents = {a["id"]: a for a in agents}
        self.page = page

    def query_studio_agents(self, limit, offset):
        """Return one page of agent IDs."""
        ids = sorted(self.agents)
        batch = ids[offset : offset + min(limit, self.page)]
        return {"status_code": 200, "body": {"resources": batch, "meta": {"pagination": {"total": len(ids)}}}}

    def get_studio_agents(self, ids):
        """Return the agent records for `ids`."""
        return {"status_code": 200, "body": {"resources": [self.agents[i] for i in ids]}}


class FakeStorage:
    """Fake FalconPy CustomStorage client holding the categorized agent IDs."""

    def __init__(self, keys, page=2):
        self.keys = sorted(keys)
        self.page = page

    # pylint: disable-next=invalid-name,unused-argument  # mirrors FalconPy's method name and signature
    def ListObjects(self, collection_name, limit, start=None):
        """Return keys from `start` on, including `start` itself, like the real API."""
        assert collection_name == main.CATEGORIES
        rest = [k for k in self.keys if start is None or k >= start]   # the start key comes back again
        return {"status_code": 200, "body": {"resources": rest[: self.page]}}


def test_queues_only_uncategorized_live_agents():
    """Categorized, deleted, archived, and the app's own agents are skipped."""
    agents = FakeAgents([
        _agent("a1", "Phishing Triage"),
        _agent("a2", "Already Done"),
        _agent("a3", "Gone", is_deleted=True),
        _agent("a4", "Shelved", is_archived=True),
        _agent("a5", "AgentWorks Leaderboard Judge (OpenAI)"),
        _agent("a6", "IOC Lookup"),
    ])
    queue = main.pending(agents, FakeStorage(["a2", "zz-old"]), limit=10)
    assert sorted(q["agent_id"] for q in queue) == ["a1", "a6"]


def test_rotates_the_queue_between_runs():
    """Agents the Categorizer keeps failing on can't hold every slot: the order is shuffled per run."""
    agents = FakeAgents([_agent(f"a{i}", f"Agent {i}") for i in range(20)])
    picks = {main.pending(agents, FakeStorage([]), limit=1, rng=random.Random(seed))[0]["agent_id"]
             for seed in range(10)}
    assert len(picks) > 1


def test_respects_limit():
    """The queue stops at `limit` agents."""
    agents = FakeAgents([_agent(f"a{i}", f"Agent {i}") for i in range(5)])
    assert len(main.pending(agents, FakeStorage([]), limit=3)) == 3


def test_message_carries_id_and_trims_fields():
    """The message includes the agent ID and tool names and trims long fields."""
    item = main.message_for(_agent("a1", "Phishing Triage"))
    assert item["agent_name"] == "Phishing Triage"
    assert "- id: a1" in item["message"]
    assert "- tools used: search, contain" in item["message"]
    assert "d" * 300 in item["message"] and "d" * 301 not in item["message"]
    assert "p" * 500 in item["message"] and "p" * 501 not in item["message"]


def test_api_errors_raise():
    """A non-2xx FalconPy response raises RuntimeError with the status code."""
    class Broken(FakeAgents):
        """Agents client whose query always fails with 403."""

        def query_studio_agents(self, limit, offset):
            """Return a 403 error response."""
            return {"status_code": 403, "body": {"errors": [{"message": "denied"}]}}

    try:
        main.pending(Broken([]), FakeStorage([]), limit=1)
    except RuntimeError as e:
        assert "403" in str(e)
    else:
        raise AssertionError("expected RuntimeError")
