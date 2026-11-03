"""Thin AgentWorks (agentic-studio) API client for the leaderboard function.

Agents, spans, agent versions, models, and invocations go through FalconPy's
service classes (`Agents`, `Spans`, `AgentVersions`, `Models`,
`AgentInvocation`). Inside the Foundry runtime every client picks up the
platform-injected bearer token, so no credentials are configured here. The
`Transport` protocol exists so tests can substitute a fake.

Pattern (same as falcon-mcp's agentworks module): a `/queries/...` call returns
IDs plus pagination, then an `/entities/...` call hydrates them in chunks.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Protocol

from falconpy import AgentInvocation, Agents, AgentVersions, Models, Spans

AGENTS_QUERY = "/agentic-studio/queries/agents/v2"
AGENTS_GET = "/agentic-studio/entities/agents/v2"
VERSIONS_QUERY = "/agentic-studio/queries/agent-versions/v1"
VERSIONS_GET = "/agentic-studio/entities/agent-versions/v1"
SPANS_QUERY = "/agentic-studio/queries/spans/v1"
SPANS_GET = "/agentic-studio/entities/spans/v1"
MODELS_QUERY = "/agentic-studio/queries/models/v1"
MODELS_GET = "/agentic-studio/entities/models/v1"
INVOKE = "/agentic-studio/entities/agent-invocations/v1"
INVOCATION_GET = "/agentic-studio/entities/agent-invocations/v3"

AGENT_CHUNK = 100
SPAN_CHUNK = 100   # IDs travel in the GET query string, so keep each hydrate request short
PAGE = 500

# The FQL attribute that ties an `aw_agent` root span to its agent: `aw_agent.id` holds the agent ID.
# (There is no `aw_agent.agent_id`, and no version ID on the span, so runs can't be counted per version.)
SPAN_AGENT_ATTR = "attributes.aw_agent.id"


class AgentWorksError(RuntimeError):
    """A non-2xx response from an agentic-studio route, with its status and errors."""

    def __init__(self, route: str, status: int, errors: Any):
        super().__init__(f"{route} -> {status}: {errors}")
        self.route = route
        self.status = status
        self.errors = errors


class Transport(Protocol):
    """How raw agentic-studio calls reach the Falcon API."""

    def get(self, route: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Call a GET route with query parameters and return the response body."""

    def post(self, route: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """Call a POST route with a JSON body and return the response body."""


class DirectTransport:
    """Zero-arg FalconPy clients: they use the app's own token via Foundry context auth.

    Construct inside the handler, never at module scope.
    """

    def __init__(self) -> None:
        agents, spans, versions, models = Agents(), Spans(), AgentVersions(), Models()
        self.invocations = AgentInvocation()
        self._get = {
            AGENTS_QUERY: agents.query_studio_agents,
            AGENTS_GET: agents.get_studio_agents,
            SPANS_QUERY: spans.queries_spans_v1,
            SPANS_GET: spans.entities_spans_v1,
            VERSIONS_QUERY: versions.query_agent_versions_v1,
            VERSIONS_GET: versions.get_agent_versions_v1,
            MODELS_QUERY: models.queries_models_v1,
            MODELS_GET: models.entities_models_v1,
            INVOCATION_GET: self.invocations.get_agent_invocation_v3,
        }

    def get(self, route: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch a GET route to its FalconPy method."""
        method = self._get.get(route)
        if not method:
            raise ValueError(f"unsupported GET route: {route}")
        resp = method(**params)
        return _check(route, resp.get("status_code", 0), resp.get("body") or {})

    def post(self, route: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch a POST route; only agent invocation is supported."""
        if route != INVOKE:
            raise ValueError(f"unsupported POST route: {route}")
        resp = self.invocations.invoke_published_agent_external_v1(body=body)
        return _check(route, resp.get("status_code", 0), resp.get("body") or {})


def fql_quote(value: str) -> str:
    """Quote a value for an FQL filter, escaping the characters that would end the literal."""
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _check(route: str, status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    if status < 200 or status >= 300:
        raise AgentWorksError(route, status, body.get("errors") or body)
    return body


class AgentWorksClient:
    """AgentWorks agents, versions, models, spans, and invocations over a `Transport`."""

    def __init__(self, transport: Optional[Transport] = None):
        self.transport = transport or DirectTransport()

    # -- low level -----------------------------------------------------------

    def get(self, route: str, **params: Any) -> Dict[str, Any]:
        """GET a route with keyword query parameters."""
        return self.transport.get(route, params)

    def post(self, route: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """POST a body to a route."""
        return self.transport.post(route, body)

    def query_ids(self, route: str, fql_filter: str = "", sort: str = "", limit: Optional[int] = None) -> List[str]:
        """Page through a /queries route and return every ID (or the first `limit`)."""
        ids: List[str] = []
        offset = 0
        while True:
            page = min(PAGE, limit - len(ids)) if limit else PAGE
            params: Dict[str, Any] = {"limit": page, "offset": offset}
            if fql_filter:
                params["filter"] = fql_filter
            if sort:
                params["sort"] = sort
            body = self.get(route, **params)
            batch = body.get("resources") or []
            ids.extend(batch)
            total = ((body.get("meta") or {}).get("pagination") or {}).get("total")
            offset += len(batch)
            if not batch or (limit and len(ids) >= limit) or (total is not None and offset >= total):
                break
        return ids

    def query_total(self, route: str, fql_filter: str = "") -> int:
        """Total number of resources matching `fql_filter`, from the pagination meta."""
        params: Dict[str, Any] = {"limit": 1}
        if fql_filter:
            params["filter"] = fql_filter
        body = self.get(route, **params)
        return int(((body.get("meta") or {}).get("pagination") or {}).get("total") or 0)

    def get_entities(self, route: str, ids: Iterable[str], chunk: int) -> List[Dict[str, Any]]:
        """Hydrate `ids` through an /entities route, `chunk` IDs per request."""
        ids = list(ids)
        out: List[Dict[str, Any]] = []
        for i in range(0, len(ids), chunk):
            body = self.get(route, ids=ids[i : i + chunk])
            out.extend(body.get("resources") or [])
        return out

    # -- agents --------------------------------------------------------------

    def list_agent_ids(self) -> List[str]:
        """IDs of every agent."""
        return self.query_ids(AGENTS_QUERY)

    def get_agents(self, ids: Iterable[str]) -> List[Dict[str, Any]]:
        """Agent records for `ids`."""
        return self.get_entities(AGENTS_GET, ids, AGENT_CHUNK)

    def get_agent(self, agent_id: str) -> Optional[Dict[str, Any]]:
        """One agent record, or None if it doesn't exist."""
        found = self.get_agents([agent_id])
        return found[0] if found else None

    def version_count(self, agent_id: str) -> int:
        """Number of versions the agent has."""
        return self.query_total(VERSIONS_QUERY, f"agent_id:{fql_quote(agent_id)}")

    def find_agent_ids_by_name(self, name: str) -> List[str]:
        """IDs of live, Foundry-deployed agents whose published version has exactly this name.

        Names are not unique, and the versions query still returns the published versions of
        deleted agents (for example the ones an earlier install of the app left behind), so each
        candidate is checked on its agent record: not deleted, and attributed to a Foundry app.
        """
        ids = self.query_ids(VERSIONS_QUERY, fql_filter=f"name:{fql_quote(name)}+is_published:true")
        versions = self.get_entities(VERSIONS_GET, ids, AGENT_CHUNK) if ids else []
        candidates = sorted({v["agent_id"] for v in versions if v.get("agent_id") and v.get("name") == name})
        agents = self.get_agents(candidates) if candidates else []
        return sorted(a["id"] for a in agents if a.get("id") and not a.get("is_deleted")
                      and (a.get("attribution") or {}).get("origin") == "foundry")

    # -- models --------------------------------------------------------------

    def list_models(self) -> Dict[str, Any]:
        """Available model IDs and the tenant's default model ID."""
        ids = self.query_ids(MODELS_QUERY)
        body = self.get(MODELS_GET, ids=ids[:1]) if ids else {}
        return {"models": ids, "default_model_id": (body.get("meta") or {}).get("default_model_id")}

    # -- spans / traces --------------------------------------------------------

    def get_root_spans(self, agent_id: str, limit: int = 3) -> tuple[List[Dict[str, Any]], int]:
        """The agent's `limit` most recent `aw_agent` root spans, newest first, and its total run count."""
        flt = f"{SPAN_AGENT_ATTR}:{fql_quote(agent_id)}+span_type:'aw_agent'"
        body = self.get(SPANS_QUERY, filter=flt, sort="start_time|desc", limit=limit)
        ids = body.get("resources") or []
        total = int(((body.get("meta") or {}).get("pagination") or {}).get("total") or 0)
        spans = self.get_entities(SPANS_GET, ids, SPAN_CHUNK) if ids else []
        spans.sort(key=lambda s: s.get("start_time") or "", reverse=True)
        return spans, total

    def get_response_span(self, trace_id: str) -> Optional[Dict[str, Any]]:
        """The trace's `aw_agent_response` span, or None if it has none."""
        flt = f"trace_id:{fql_quote(trace_id)}+span_type:'aw_agent_response'"
        ids = self.query_ids(SPANS_QUERY, fql_filter=flt, limit=1)
        found = self.get_entities(SPANS_GET, ids, SPAN_CHUNK) if ids else []
        return found[0] if found else None

    def get_trace_spans(self, trace_id: str) -> List[Dict[str, Any]]:
        """Every span in the trace, oldest first."""
        ids = self.query_ids(SPANS_QUERY, fql_filter=f"trace_id:{fql_quote(trace_id)}", sort="start_time|asc")
        return self.get_entities(SPANS_GET, ids, SPAN_CHUNK) if ids else []

    # -- invocation ------------------------------------------------------------

    def invoke(
        self, agent_id: str, prompt: str, deadline_seconds: int = 90, credit_cents_limit: Optional[int] = None
    ) -> Dict[str, Any]:
        """Start a run of the agent with `prompt` and return the invocation record."""
        body: Dict[str, Any] = {
            "id": agent_id,
            "messages": [{"role": "user", "content": prompt}],
            "deadline_seconds": deadline_seconds,
        }
        if credit_cents_limit:
            body["credit_cents_limit"] = credit_cents_limit
        res = self.post(INVOKE, body).get("resources") or []
        if not res:
            raise AgentWorksError(INVOKE, 200, "no invocation returned")
        return res[0]

    def get_invocation(self, invocation_id: str) -> Dict[str, Any]:
        """An invocation's current record, or {} if it isn't found."""
        res = self.get(INVOCATION_GET, id=invocation_id).get("resources") or []
        return res[0] if res else {}


def build_span_tree(spans: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Link spans by parent_span_id into a single root (the earliest parentless span)."""
    by_id: Dict[str, Dict[str, Any]] = {}
    for s in spans:
        node = dict(s)
        node["children"] = []
        by_id[str(s.get("span_id") or s.get("id") or "")] = node
    roots: List[Dict[str, Any]] = []
    for node in by_id.values():
        parent = node.get("parent_span_id")
        if parent and parent in by_id:
            by_id[parent]["children"].append(node)
        else:
            roots.append(node)
    for node in by_id.values():
        node["children"].sort(key=lambda n: n.get("start_time") or "")
    if not roots:
        return None
    roots.sort(key=lambda n: n.get("start_time") or "")
    if len(roots) == 1:
        return roots[0]
    return {"name": "trace", "span_type": "trace", "children": roots}
