"""Tests for the collection store, agent resolution, trace stats, and list paging in main.py,
against in-memory fakes (no network)."""

# pylint: disable=protected-access,wrong-import-position,import-outside-toplevel,too-few-public-methods  # test internals

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main  # noqa: E402
from aw_client import (  # noqa: E402
    AGENTS_GET, SPANS_GET, SPANS_QUERY, VERSIONS_GET, VERSIONS_QUERY, AgentWorksClient, AgentWorksError, fql_quote,
)


class FakeStorage:
    """In-memory FalconPy CustomStorage keyed by (collection, key)."""

    def __init__(self, objects=None, fail=None):
        self.objects = dict(objects or {})
        self.fail = fail
        self.puts = []
        self.lists = 0

    # pylint: disable-next=invalid-name  # mirrors FalconPy's method name
    def GetObject(self, collection_name, object_key):  # noqa: N802
        """Return the object as JSON bytes, a 404 if missing, or the configured failure."""
        if self.fail:
            return {"status_code": self.fail, "body": {"errors": ["boom"]}}
        if (collection_name, object_key) not in self.objects:
            return {"status_code": 404, "body": {"errors": ["not found"]}}
        return main.json.dumps(self.objects[(collection_name, object_key)]).encode()

    # pylint: disable-next=invalid-name  # mirrors FalconPy's method name
    def ListObjects(self, collection_name, limit, start=None):  # noqa: N802
        """Return up to `limit` keys from `start` on, inclusive."""
        self.lists += 1
        keys = sorted(k for c, k in self.objects if c == collection_name)
        if start:
            keys = [k for k in keys if k >= start]   # inclusive, like a starting key may be
        return {"status_code": 200, "body": {"resources": keys[:limit]}}

    # pylint: disable-next=invalid-name  # mirrors FalconPy's method name
    def PutObject(self, collection_name, object_key, body):  # noqa: N802
        """Store the object and record the write."""
        self.puts.append((collection_name, object_key, body))
        self.objects[(collection_name, object_key)] = body
        return {"status_code": 200, "body": {}}


class FakeTransport:
    """Answers agentic-studio GETs from canned span and version records."""

    def __init__(self, spans=(), versions=(), agents=None):
        self.spans = {s["id"]: s for s in spans}
        self.versions = {v["id"]: v for v in versions}
        # by default every agent a version points at is a live Foundry agent
        self.agents = agents if agents is not None else {
            v["agent_id"]: {"id": v["agent_id"], "attribution": {"origin": "foundry"}} for v in versions}
        self.calls = []

    def get(self, route, params):
        """Answer a GET from the canned records, recording the call."""
        self.calls.append((route, params))
        if route == SPANS_QUERY:
            flt = params.get("filter", "")
            found = [s for s in self.spans.values() if f"span_type:'{s['span_type']}'" in flt
                     and ("trace_id:" not in flt or f"trace_id:'{s['trace_id']}'" in flt)
                     and ("aw_agent.id:" not in flt
                          or f"attributes.aw_agent.id:'{s['attributes'].get('aw_agent.id')}'" in flt)]
            found.sort(key=lambda s: s["start_time"], reverse=True)
            ids = [s["id"] for s in found][params.get("offset", 0):][: params.get("limit")]
            return {"resources": ids, "meta": {"pagination": {"total": len(found)}}}
        if route == SPANS_GET:
            return {"resources": [self.spans[i] for i in params["ids"]]}
        if route == VERSIONS_QUERY:
            ids = [v["id"] for v in self.versions.values() if fql_quote(v["name"]) in params.get("filter", "")]
            page = ids[params.get("offset", 0):][: params.get("limit")]
            return {"resources": page, "meta": {"pagination": {"total": len(ids)}}}
        if route == VERSIONS_GET:
            return {"resources": [self.versions[i] for i in params["ids"]]}
        if route == AGENTS_GET:
            return {"resources": [self.agents[i] for i in params["ids"] if i in self.agents]}
        raise AssertionError(f"unexpected route {route}")

    def post(self, route, body):
        """Fail: these tests make no POSTs."""
        raise AssertionError("no POSTs expected")


def _root(i, agent_id, start):
    """An `aw_agent` root span for trace t{i}."""
    return {"id": f"r{i}", "span_type": "aw_agent", "trace_id": f"t{i}", "start_time": start,
            "duration_ms": 100 * i, "attributes": {"aw_agent.id": agent_id}}


def _response(i, status):
    """An `aw_agent_response` span for trace t{i} with the given invocation status."""
    return {"id": f"x{i}", "span_type": "aw_agent_response", "trace_id": f"t{i}", "start_time": "z",
            "attributes": {"aw_agent.invocation_status": status}}


def test_store_get_distinguishes_missing_from_failure():
    """A 404 reads as None; any other failure raises."""
    store = main.Store(FakeStorage({("c", "k"): {"a": 1}}))
    assert store.get("c", "k") == {"a": 1}
    assert store.get("c", "missing") is None
    with pytest.raises(RuntimeError):
        main.Store(FakeStorage(fail=503)).get("c", "k")


def test_fql_quote_escapes_quotes_and_backslashes():
    """Quotes and backslashes are escaped inside the FQL literal."""
    assert fql_quote("O'Brien") == "'O\\'Brien'"
    assert fql_quote("a\\b") == "'a\\\\b'"


def test_trace_stats_filter_by_agent_id_and_use_the_latest_status():
    """Trace stats query by agent ID and report the most recent run's status."""
    spans = [
        _root(1, "a1", "2026-09-22T10:00:04Z"), _response(1, "failed"),
        _root(2, "a1", "2026-09-22T10:00:03Z"), _response(2, "completed"),
        _root(3, "other", "2026-09-22T10:00:05Z"), _response(3, "completed"),
        _root(4, "a1", "2026-09-22T10:00:02Z"),  # no response span yet: still running
        _root(5, "a1", "2026-09-22T10:00:01Z"),  # older than the three most recent
    ]
    transport = FakeTransport(spans)
    stats = main._trace_stats(AgentWorksClient(transport), "a1")
    assert "attributes.aw_agent.id:'a1'+span_type:'aw_agent'" in transport.calls[0][1]["filter"]
    assert stats["trace_count"] == 4   # the query total, not just the three fetched
    assert stats["recent_trace_ids"] == ["t1", "t2", "t4"]
    assert stats["last_status"] == "failed"
    assert (stats["recent_success_count"], stats["recent_failure_count"]) == (1, 1)  # running is neither
    assert main._last_trace_line(stats).startswith("most recent run failed")


def test_last_trace_line_without_executions():
    """No stats, or no recent runs, reads as "no executions yet"."""
    assert main._last_trace_line(None) == "no executions yet"
    assert main._last_trace_line({"recent_execution_count": 0}) == "no executions yet"


def _ctx(versions, settings=None, agents=None):
    """A Context over fake storage and a fake transport with these versions and agents."""
    ctx = main.Context.__new__(main.Context)
    ctx.store = main.Store(FakeStorage())
    ctx.settings = dict(settings or {})
    ctx.aw = AgentWorksClient(FakeTransport(versions=versions, agents=agents))
    return ctx


def test_resolve_agent_id_ignores_deleted_and_non_foundry_agents():
    """Only a live, Foundry-deployed agent with the name resolves."""
    judge = "AgentWorks Leaderboard Judge (NVIDIA)"
    versions = [{"id": f"v{i}", "agent_id": a, "name": judge} for i, a in enumerate(("live", "orphan", "lookalike"))]
    agents = {
        "live": {"id": "live", "attribution": {"origin": "foundry", "data": {"foundry_app_id": "app"}}},
        "orphan": {
            "id": "orphan", "is_deleted": True, "attribution": {"origin": "foundry", "data": {"foundry_app_id": "old"}}
        },
        "lookalike": {"id": "lookalike", "attribution": None},   # made by hand in AgentWorks
    }
    assert _ctx(versions, agents=agents).resolve_agent_id(judge) == "live"


def test_resolve_agent_id_looks_past_the_first_50_published_versions():
    """A live judge resolves even when deleted agents from earlier installs have more versions."""
    judge = "AgentWorks Leaderboard Judge (OpenAI)"
    versions = [{"id": f"v{i:03}", "agent_id": f"old{i}", "name": judge} for i in range(60)]
    versions.append({"id": "v999", "agent_id": "live", "name": judge})
    agents = {f"old{i}": {"id": f"old{i}", "is_deleted": True, "attribution": {"origin": "foundry"}} for i in range(60)}
    agents["live"] = {"id": "live", "attribution": {"origin": "foundry"}}
    assert _ctx(versions, agents=agents).resolve_agent_id(judge) == "live"


def test_resolve_agent_id_caches_by_name_and_refuses_ambiguous_names():
    """Resolved IDs are cached by name, ambiguous names raise 409, and pinned IDs win."""
    judge = "AgentWorks Leaderboard Judge (OpenAI)"
    ctx = _ctx([{"id": "v1", "agent_id": "a1", "name": judge}, {"id": "v2", "agent_id": "a1", "name": judge}])
    assert ctx.resolve_agent_id(judge) == "a1"
    assert ctx.settings["agent_ids"] == {judge: "a1"}

    ctx = _ctx([{"id": "v1", "agent_id": "a1", "name": judge}, {"id": "v2", "agent_id": "evil", "name": judge}])
    with pytest.raises(AgentWorksError) as e:
        ctx.resolve_agent_id(judge)
    assert e.value.status == 409
    # a pinned ID wins without a lookup, and a stale one can be forgotten
    ctx.settings["agent_ids"] = {judge: "a1"}
    assert ctx.resolve_agent_id(judge) == "a1"
    ctx.forget_agent_id(judge)
    assert ctx.settings["agent_ids"] == {}


def test_fit_page_keeps_a_prefix_under_the_budget():
    """The page is the longest prefix of rows that fits the byte budget."""
    rows = [{"agent_id": str(i), "pad": "x" * 100} for i in range(50)]
    page = main._fit_page(rows, 2000)
    assert 0 < len(page) < len(rows) and page == rows[: len(page)]
    assert len(main.json.dumps({"agents": page})) + 200 <= 2000
    assert main._fit_page(rows[:1], 10) == rows[:1]  # a single oversized row still goes out


def test_list_row_leaves_out_detail_fields():
    """List rows omit detail fields and take the category from the categories collection."""
    summary = main._summarize_agent({"id": "a", "active_version": {"name": "n", "tools": [{"id": "t"}]}})
    row = main._list_row(summary, {"total_score": 0, "scores": {"x": 1}, "verdict": "long", "category": "Stale"}, "Other")
    assert row["total_score"] == 0 and row["category"] == "Other"   # the categories collection wins
    assert "category" not in main._list_row(summary, {"category": "Stale"})
    assert not {"scores", "verdict", "score_breakdown"} & row.keys()


class FakeAgents:
    """Stands in for AgentWorksClient's agent listing calls."""

    def __init__(self, agents):
        self.agents = {a["id"]: a for a in agents}

    def list_agent_ids(self):
        """Every agent ID, in reverse order."""
        return list(reversed(self.agents))  # API order is not the paging order

    def get_agents(self, ids):
        """Agent records for `ids`."""
        return [self.agents[i] for i in ids]


def _agent(i, name=None, **extra):
    """An agent record with ID a{i:03} and one long tool ID."""
    return {"id": f"a{i:03}", "active_version": {"name": name or f"Agent {i}", "tools": [{"id": "t" * 300}]}, **extra}


def test_list_agents_pages_by_sorted_id_and_skips_hidden_and_deleted(monkeypatch):
    """Paging walks sorted IDs once each, skipping hidden and deleted agents."""
    from crowdstrike.foundry.function import Request
    from logging import getLogger

    agents = [_agent(i) for i in range(10)]
    agents += [_agent(10, "AgentWorks Leaderboard Judge (OpenAI)"), _agent(11, is_deleted=True)]
    ctx = main.Context.__new__(main.Context)
    ctx.settings = {}
    ctx.store = main.Store(FakeStorage({(main.EVALUATIONS, "a002"): {"agent_id": "a002", "total_score": 0}}))
    ctx.aw = FakeAgents(agents)
    monkeypatch.setattr(main, "Context", lambda: ctx)

    def page(offset, limit, budget=main.RESPONSE_BUDGET_BYTES):
        """Call the list handler for one page with the given response budget."""
        monkeypatch.setattr(main, "RESPONSE_BUDGET_BYTES", budget)
        req = Request()
        req.params.query = {"offset": [str(offset)], "limit": [str(limit)]}
        handler = main.FUNC._router._routes["/api/agents"]["GET"].func  # the FDK decorator returns None
        return handler(req, None, getLogger("t")).body

    seen, offset = [], 0
    while offset < 12:
        body = page(offset, 5, budget=1500)   # small budget forces short pages
        assert body["total"] == 12 and body["next_offset"] > offset
        seen += [r["agent_id"] for r in body["agents"]]
        offset = body["next_offset"]
    assert seen == [f"a{i:03}" for i in range(10)]   # every visible agent once, in ID order
    assert page(0, 5)["agents"][2]["total_score"] == 0


def test_store_keys_pages_past_short_batches_and_evaluations_skip_unstored_agents(monkeypatch):
    """Key listing pages to the end, and evaluations only read agents that have a record."""
    monkeypatch.setattr(main, "LIST_PAGE", 2)
    storage = FakeStorage({(main.EVALUATIONS, f"a{i}"): {"agent_id": f"a{i}"} for i in range(5)})
    store = main.Store(storage)
    assert store.keys(main.EVALUATIONS) == [f"a{i}" for i in range(5)]
    reads = []
    real_get = storage.GetObject
    # pylint: disable-next=invalid-name  # replaces FalconPy's GetObject method on the fake
    storage.GetObject = lambda collection_name, object_key: reads.append(object_key) or real_get(collection_name, object_key)
    assert set(store.evaluations(["a1", "a3", "never"])) == {"a1", "a3"}
    assert sorted(reads) == ["a1", "a3"]   # no read for an agent without a record


def test_direct_transport_routes_agent_records_through_the_agents_class(monkeypatch):
    """DirectTransport sends agent queries and gets to FalconPy's Agents class."""
    import aw_client

    calls = []

    class FakeAgentsService:
        """Fake FalconPy Agents service class that records its calls."""

        def query_studio_agents(self, **params):
            """Record the query and return one agent ID."""
            calls.append(("query", params))
            return {"status_code": 200, "body": {"resources": ["a1"]}}

        def get_studio_agents(self, **params):
            """Record the get and return one agent record."""
            calls.append(("get", params))
            return {"status_code": 200, "body": {"resources": [{"id": "a1"}]}}

    monkeypatch.setattr(aw_client, "Agents", FakeAgentsService)
    transport = aw_client.DirectTransport()
    assert transport.get(aw_client.AGENTS_QUERY, {"limit": 5})["resources"] == ["a1"]
    assert transport.get(AGENTS_GET, {"ids": ["a1"]})["resources"] == [{"id": "a1"}]
    assert calls == [("query", {"limit": 5}), ("get", {"ids": ["a1"]})]
    with pytest.raises(ValueError):
        transport.get("/agentic-studio/entities/unknown/v1", {})


def test_list_agents_reads_categories_from_the_categories_collection(monkeypatch):
    """List rows carry categories from the categories collection."""
    from crowdstrike.foundry.function import Request
    from logging import getLogger

    ctx = main.Context.__new__(main.Context)
    ctx.settings = {}
    ctx.store = main.Store(FakeStorage({(main.CATEGORIES, "a001"): {"agent_id": "a001", "category": "Threat Intelligence"}}))
    ctx.aw = FakeAgents([_agent(0), _agent(1)])
    monkeypatch.setattr(main, "Context", lambda: ctx)
    req = Request()
    req.params.query = {}
    handler = main.FUNC._router._routes["/api/agents"]["GET"].func
    rows = {r["agent_id"]: r for r in handler(req, None, getLogger("t")).body["agents"]}
    assert rows["a001"]["category"] == "Threat Intelligence"
    assert "category" not in rows["a000"]


def test_categories_ignore_records_for_another_agent_or_outside_the_taxonomy():
    """The Categorizer writes these records, so only well-formed ones count."""
    store = main.Store(FakeStorage({
        (main.CATEGORIES, "a001"): {"agent_id": "a001", "category": "Incident Response"},
        (main.CATEGORIES, "a002"): {"agent_id": "a001", "category": "Other"},       # stored under the wrong key
        (main.CATEGORIES, "a003"): {"agent_id": "a003", "category": "Made Up"},     # not in the taxonomy
    }))
    assert store.categories(["a001", "a002", "a003"]) == {"a001": "Incident Response"}


class FakeCategorizerAW(FakeAgents):
    """An AgentWorks fake whose Categorizer replies `reply`."""

    def __init__(self, agents, reply):
        super().__init__(agents)
        self.reply, self.prompts = reply, []

    def get_agent(self, agent_id):
        """The agent record, or None."""
        return self.agents.get(agent_id)

    def invoke(self, agent_id, prompt, **_):  # pylint: disable=unused-argument  # matches the real client's signature
        """Record the prompt and return a completed invocation with the canned reply."""
        self.prompts.append(prompt)
        return {"id": "inv1", "status": "completed",
                "conversation": [{"role": "assistant", "content": main.json.dumps({"category": self.reply})}]}


def _categorize(monkeypatch, reply, stored=None, settings=None):
    """Call the categorize handler for agent a001 with a Categorizer that replies `reply`.

    `stored` is the category record the Categorizer's tool call left for a001, if any.
    """
    from crowdstrike.foundry.function import Request
    from logging import getLogger

    storage = FakeStorage({(main.CATEGORIES, "a001"): stored} if stored else None)
    ctx = main.Context.__new__(main.Context)
    ctx.settings = {"agent_ids": {main.CATEGORIZER_NAME: "cat"}, **(settings or {})}
    ctx.store = main.Store(storage)
    ctx.aw = FakeCategorizerAW([_agent(1)], reply)
    monkeypatch.setattr(main, "Context", lambda: ctx)
    req = Request()
    req.body = {"agent_id": "a001"}
    handler = main.FUNC._router._routes["/api/categorize"]["POST"].func
    return handler(req, None, getLogger("t")), ctx, storage


def test_categorize_returns_the_category_and_leaves_the_write_to_the_agent(monkeypatch):
    """A valid category is returned, and the Categorizer, not the function, stores it: the function's only
    write keeps the agent's record and adds the time of the successful run."""
    stored = {"agent_id": "a001", "agent_name": "Agent 1", "category": "Incident Response"}
    resp, ctx, storage = _categorize(monkeypatch, "Incident Response", stored)
    assert resp.code == 200 and resp.body == {"category": "Incident Response"}
    assert "- id: a001" in ctx.aw.prompts[0]
    assert len(storage.puts) == 1
    collection, key, body = storage.puts[0]
    assert (collection, key) == (main.CATEGORIES, "a001")
    assert {k: v for k, v in body.items() if k != "categorized_at"} == stored
    assert body["categorized_at"].endswith("Z")


def test_categorize_rejects_a_category_outside_the_taxonomy(monkeypatch):
    """A category outside the taxonomy returns 502 without writing."""
    resp, _, storage = _categorize(monkeypatch, "Made Up")
    assert resp.code == 502 and "not in the taxonomy" in resp.body["error"]
    assert not storage.puts


@pytest.mark.parametrize("stored", [
    None,                                                  # the agent skipped the tool call
    {"agent_id": "a001", "category": "Threat Intelligence"},  # it recorded a different category
])
def test_categorize_fails_when_the_agent_did_not_record_its_reply(monkeypatch, stored):
    """The reply only counts once the agent's own record holds the same category."""
    resp, _, storage = _categorize(monkeypatch, "Incident Response", stored)
    assert resp.code == 502 and "didn't record it" in resp.body["error"]
    assert not storage.puts
