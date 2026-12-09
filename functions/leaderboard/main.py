"""AgentWorks Leaderboard backend.

Handlers behind one Foundry function, called from the leaderboard UI page
through foundry-js `falcon.cloudFunction()`:

  GET  /api/agents        ?limit=&offset=   one page of agents with static score + stored evaluations
  GET  /api/agent-traces  ?agent_id=        recent executions for one agent, and its full static score
  GET  /api/trace         ?trace_id=        pruned hierarchical span tree for one trace
  GET  /api/models                          model IDs available in the CID (for manifest ai.agents[].model)
  POST /api/evaluate      {agent_id}        invoke every judge agent, store the composite and per-judge verdicts
  POST /api/categorize    {agent_id}        invoke the Categorizer agent and return the category it stored

Judging is a panel: the manifest ships one judge agent per model family (Anthropic, OpenAI,
NVIDIA). `evaluate` invokes all of them concurrently and stores the weighted mean as the
agent's judge score, plus each judge's own scores and verdict.

The judges share one rubric, the `Leaderboard Judging Rubric` knowledge base. Categories live in
the `leaderboard_categories` collection, one record per agent, which the Categorizer agent writes
itself through its collection tool.

Tunables live in the `leaderboard_settings` collection, record `judge_agents`:
  judges        [{key, name, weight, enabled}]  overrides the default panel below (weight 0 mutes a judge)
  scoring       {max: {...}, full: {...}}        overrides scoring.DEFAULT_CONFIG
  credit_cents_limit                              per-invocation Charlotte AI credit cap (>= 100)
  rerun_cooldown_s                                seconds before an agent can be evaluated or categorized again (300)
  agent_ids     {agent name: agent id}          resolved app agents; set one by hand to pin it
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from logging import Logger
from typing import Any, Dict, List, Optional, Tuple, Union

from crowdstrike.foundry.function import APIError, Function, Request, Response
from falconpy import CustomStorage

from aw_client import AgentWorksClient, AgentWorksError, build_span_tree
from scoring import static_score

FUNC = Function.instance()

CATEGORIZER_NAME = "AgentWorks Leaderboard Categorizer"
HIDDEN_NAME_PREFIX = "AgentWorks Leaderboard"  # the app's own agents never appear on the board

# Default judge panel; each entry names an agent shipped in manifest.yml (ai.agents).
DEFAULT_JUDGES: List[Dict[str, Any]] = [
    {"key": "anthropic", "name": "AgentWorks Leaderboard Judge (Anthropic)", "weight": 1, "enabled": True},
    {"key": "openai", "name": "AgentWorks Leaderboard Judge (OpenAI)", "weight": 1, "enabled": True},
    {"key": "nvidia", "name": "AgentWorks Leaderboard Judge (NVIDIA)", "weight": 1, "enabled": True},
]

EVALUATIONS = "leaderboard_evaluations"
CATEGORIES = "leaderboard_categories"
SETTINGS = "leaderboard_settings"
SETTINGS_KEY = "judge_agents"

CATEGORY_TAXONOMY = [
    "Threat Detection & Triage",
    "Threat Intelligence",
    "Investigation & Forensics",
    "Incident Response",
    "Vulnerability & Exposure Management",
    "Identity & Access Security",
    "Compliance & Reporting",
    "SOC Automation & Orchestration",
    "Research & Knowledge Assistant",
    "Other",
]
DIMENSIONS = ("security_problem", "right_capabilities", "analyst_value", "impact_potential")

DEFAULT_PAGE = 100
MAX_PAGE = 200
LIST_PAGE = 500              # keys per ListObjects request
INVOKE_DEADLINE_S = 90
POLL_INTERVAL_S = 2
POLL_BUDGET_S = 100          # keep under max_exec_duration_seconds (120)
DEFAULT_CREDIT_CENTS = 100   # the invocation API rejects anything below 100
MIN_CREDIT_CENTS = 100
# Each evaluate or categorize spends Charlotte AI credits, so the same agent can't be run again until this many
# seconds after its last successful run. A failed run sets no stamp, so it can be retried right away.
DEFAULT_RERUN_COOLDOWN_S = 300
RESPONSE_BUDGET_BYTES = 110_000   # Foundry caps function responses at 120 KB
TRACE_ID_RE = re.compile(r"^[A-Za-z0-9-]{1,100}$")

# The user-message template every judge sees (the rubric lives in the judges' shared knowledge base).
JUDGE_USER = """Technical execution score (graded separately, context only): {static_score}/100

Agent: {agent_name}
Description: {description}
System prompt intent: {system_prompt}
Tools ({tool_count}): {tools}
Model: {model}
Execution status: {last_trace}"""

CATEGORY_USER = """Agent:
- id: {agent_id}
- name: {agent_name}
- description: {description}
- system prompt (context on intent only): {system_prompt}
- tools used: {tools}"""


# ── helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _query(request: Request, name: str) -> Optional[str]:
    vals = (request.params.query or {}).get(name) or []
    return vals[0] if vals else None


def _unexpected(e: Exception) -> str:
    """What a caller sees for an unexpected failure: the exception type only. The message can name collections,
    object keys, or upstream errors, so it stays in the log, which already records the full trace."""
    return f"unexpected error ({type(e).__name__})"


def _error(code: int, message: str) -> Response:
    # The UI treats {error} in the body like the old Flask API did; keep both.
    return Response(code=code, body={"error": message}, errors=[APIError(code=code, message=message)])


def _cooldown_refusal(last_run: Optional[str], settings: Dict[str, Any], action: str) -> Optional[Response]:
    """A 429 when the agent's last successful run (an ISO timestamp) is inside the cooldown, else None."""
    window = max(0, int(settings.get("rerun_cooldown_s", DEFAULT_RERUN_COOLDOWN_S)))
    if not window or not last_run:
        return None
    try:
        then = datetime.fromisoformat(last_run.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    elapsed = (datetime.now(timezone.utc) - then).total_seconds()
    if elapsed < 0 or elapsed >= window:
        return None
    ago, wait = _minutes(elapsed, floor=True), _minutes(window - elapsed)
    return _error(429, f"{action} {ago} ago. Try again in {wait}.")


def _minutes(seconds: float, floor: bool = False) -> str:
    """seconds as whole minutes for a person: "less than a minute", "1 minute", or "N minutes"."""
    n = int(seconds // 60) if floor else -(-int(seconds) // 60)
    if n < 1:
        return "less than a minute" if floor else "1 minute"
    return "1 minute" if n == 1 else f"{n} minutes"


def _credit_limit(settings: Dict[str, Any]) -> int:
    return max(MIN_CREDIT_CENTS, int(settings.get("credit_cents_limit") or DEFAULT_CREDIT_CENTS))


class Store:
    """Thin wrapper over the two collections."""

    def __init__(self, storage: CustomStorage):
        self.storage = storage

    def get(self, collection: str, key: str) -> Optional[Dict[str, Any]]:
        """The stored object, or None when it does not exist. Any other failure raises, so a
        transient error is never mistaken for "no record" and written back over real data."""
        resp = self.storage.GetObject(collection_name=collection, object_key=key)
        if isinstance(resp, (bytes, bytearray)):
            return json.loads(resp.decode("utf-8"))
        status = int((resp or {}).get("status_code") or 0)
        errors = ((resp or {}).get("body") or {}).get("errors") or []
        if status == 404:
            return None
        raise RuntimeError(f"GetObject {collection}/{key} -> {status}: {errors}")

    def put(self, collection: str, key: str, body: Dict[str, Any]) -> None:
        """Write the object, raising if the API reports a non-2xx status."""
        resp = self.storage.PutObject(collection_name=collection, object_key=key, body=body)
        if isinstance(resp, dict):
            status = int(resp.get("status_code") or 0)
            if status < 200 or status >= 300:
                errors = (resp.get("body") or {}).get("errors")
                raise RuntimeError(f"PutObject {collection}/{key} -> {status}: {errors}")

    def keys(self, collection: str) -> List[str]:
        """Every object key in the collection. ListObjects pages by starting key, so each request
        starts from the last key seen, until a request returns nothing new."""
        keys: List[str] = []
        start = None
        while True:
            params: Dict[str, Any] = {"collection_name": collection, "limit": LIST_PAGE}
            if start:
                params["start"] = start
            resp = self.storage.ListObjects(**params)
            status = int((resp or {}).get("status_code") or 0)
            if status < 200 or status >= 300:
                errors = ((resp or {}).get("body") or {}).get("errors")
                raise RuntimeError(f"ListObjects {collection} -> {status}: {errors}")
            resources = (resp.get("body") or {}).get("resources") or []
            batch = [r if isinstance(r, str) else (r or {}).get("object_key") for r in resources]
            batch = [k for k in batch if k and k != start]   # a start key may be returned again
            if not batch:
                return keys
            keys.extend(batch)
            start = batch[-1]

    def evaluations(self, agent_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Stored evaluation records for these agents (one object per agent, keyed by agent ID).
        Lists the keys first so agents that were never evaluated cost no read."""
        wanted = set(agent_ids) & set(self.keys(EVALUATIONS)) if agent_ids else set()
        if not wanted:
            return {}
        with ThreadPoolExecutor(max_workers=10) as pool:
            records = list(pool.map(lambda k: self.get(EVALUATIONS, k), sorted(wanted)))
        return {r["agent_id"]: r for r in records if r and r.get("agent_id")}

    def categories(self, agent_ids: List[str]) -> Dict[str, str]:
        """Categories the Categorizer recorded for these agents, by agent ID.

        The Categorizer writes these records itself, so a record only counts if it names the
        agent it's stored under and its category is in the taxonomy.
        """
        wanted = set(agent_ids) & set(self.keys(CATEGORIES)) if agent_ids else set()
        if not wanted:
            return {}
        with ThreadPoolExecutor(max_workers=10) as pool:
            records = dict(zip(sorted(wanted), pool.map(lambda k: self.get(CATEGORIES, k), sorted(wanted))))
        return {k: r["category"] for k, r in records.items()
                if r and r.get("agent_id") == k and r.get("category") in CATEGORY_TAXONOMY}

    def settings(self) -> Dict[str, Any]:
        """The leaderboard settings record, or {} when none is stored."""
        return self.get(SETTINGS, SETTINGS_KEY) or {}

    def save_settings(self, settings: Dict[str, Any]) -> None:
        """Stamp and store the leaderboard settings record."""
        settings["updated_at"] = _now()
        self.put(SETTINGS, SETTINGS_KEY, settings)


class Context:
    """Per-request clients. Constructed inside the handler: Foundry context auth is only visible there."""

    def __init__(self) -> None:
        self.store = Store(CustomStorage())
        self.settings = self.store.settings()
        self.aw = AgentWorksClient()

    def judges(self) -> List[Dict[str, Any]]:
        """The enabled judges from settings, or the default panel."""
        configured = self.settings.get("judges") or DEFAULT_JUDGES
        return [j for j in configured if j.get("enabled", True) and j.get("name") and j.get("key")]

    def resolve_agent_id(self, name: str) -> str:
        """The ID of the app's agent with this exact published name, cached in settings by name.

        Agent names are not unique in a CID, so a name that matches more than one agent is refused
        rather than guessed: pin the right ID under settings.agent_ids to resolve it.
        """
        ids: Dict[str, str] = self.settings.setdefault("agent_ids", {})
        if ids.get(name):
            return ids[name]
        found = self.aw.find_agent_ids_by_name(name)
        if not found:
            raise AgentWorksError(
                "agent-versions", 404, f"no published agent named {name!r}; deploy and install the app first"
            )
        if len(found) > 1:
            raise AgentWorksError(
                "agent-versions", 409,
                f"{len(found)} published agents are named {name!r} ({', '.join(found)}); "
                f"pin the app's one under agent_ids in the leaderboard_settings record",
            )
        ids[name] = found[0]
        self.store.save_settings(self.settings)
        return found[0]

    def forget_agent_id(self, name: str) -> None:
        """Drop a cached ID that no longer works (agent deleted or recreated by a redeploy)."""
        if (self.settings.get("agent_ids") or {}).pop(name, None):
            self.store.save_settings(self.settings)


def _agent_name(agent: Dict[str, Any]) -> str:
    """An /entities/agents/v2 record's display name: its active version's, else the record's own."""
    return (agent.get("active_version") or {}).get("name") or agent.get("name") or ""


def _summarize_agent(agent: Dict[str, Any], scoring_config: Optional[Dict[str, Any]] = None, trace_count: int = 0,
                     version_count: Optional[int] = None) -> Dict[str, Any]:
    """Flatten an /entities/agents/v2 record into the fields the leaderboard UI reads."""
    av = agent.get("active_version") or {}
    tools = av.get("tools") or []
    tool_names = []
    for t in tools:
        if isinstance(t, dict):
            tool_names.append(t.get("name_override") or t.get("name") or t.get("id") or "")
    tool_names = [t for t in tool_names if t]
    created_by = av.get("created_by") or agent.get("created_by") or {}
    if isinstance(created_by, dict):
        created_by = created_by.get("email") or created_by.get("name") or ""
    if version_count is None:
        version_count = agent.get("version_count") or len(agent.get("version_ids") or []) or 1
    scored = static_score(av, trace_count=trace_count, version_count=int(version_count), config=scoring_config)
    return {
        "agent_id": agent.get("id"),
        "agent_name": _agent_name(agent),
        "created_by": created_by,
        "updated_at": av.get("updated_at") or agent.get("updated_at") or av.get("created_at"),
        "status": "published" if (av.get("is_published") or agent.get("published_version_ids")) else "draft",
        "model": (av.get("model") or "").replace("bedrock.", ""),
        "tools": tool_names,
        "tool_count": len(set(tool_names)),
        "trace_count": trace_count,
        "score": scored["score"],
        "score_breakdown": scored["breakdown"],
    }


def _judge_inputs(agent: Dict[str, Any], scoring_config: Optional[Dict[str, Any]], trace_count: int = 0,
                  version_count: Optional[int] = None) -> Dict[str, Any]:
    av = agent.get("active_version") or {}
    summary = _summarize_agent(agent, scoring_config, trace_count=trace_count, version_count=version_count)
    return {
        "agent_name": summary["agent_name"],
        "description": (av.get("description") or "")[:300],
        "system_prompt": (av.get("system_prompt") or "")[:500],
        "tool_count": summary["tool_count"],
        "tools": ", ".join(summary["tools"])[:300],
        "model": summary["model"],
        "static_score": summary["score"],
    }


def _list_row(summary: Dict[str, Any], stored: Optional[Dict[str, Any]], category: Optional[str] = None) -> Dict[str, Any]:
    """The fields the table, stats, and Sankey read. Everything else (score breakdown, verdicts,
    per-judge results, dimension scores) is fetched per agent, so a page's size stays bounded."""
    row = {k: summary[k] for k in ("agent_id", "agent_name", "created_by", "updated_at", "status", "model",
                                   "tools", "tool_count", "trace_count", "score")}
    if stored and stored.get("total_score") is not None:
        row["total_score"] = stored["total_score"]
    if category:
        row["category"] = category
    return row


def _fit_page(rows: List[Dict[str, Any]], budget: int) -> List[Dict[str, Any]]:
    """The longest prefix of `rows` whose JSON fits the response budget (at least one row)."""
    size, out = 200, []   # 200 bytes covers the envelope around the list
    for r in rows:
        size += len(json.dumps(r)) + 2
        if out and size > budget:
            break
        out.append(r)
    return out


def _hidden(summary: Dict[str, Any], settings: Dict[str, Any]) -> bool:
    if summary["agent_id"] in set((settings.get("agent_ids") or {}).values()):
        return True
    return (summary.get("agent_name") or "").startswith(HIDDEN_NAME_PREFIX)


def _parse_json(text: str) -> Dict[str, Any]:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group())
        raise


def _invoke_and_wait(
    aw: AgentWorksClient, agent_id: str, prompt: str, credit_cents: int, logger: Logger
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    inv = aw.invoke(agent_id, prompt, deadline_seconds=INVOKE_DEADLINE_S, credit_cents_limit=credit_cents)
    inv_id = inv.get("id")
    meta = {"invocation_id": inv_id, "ai_trace_id": inv.get("ai_trace_id")}
    started = time.time()
    status = inv.get("status")
    current = inv
    while status not in ("completed", "failed", "cancelled") and time.time() - started < POLL_BUDGET_S:
        time.sleep(POLL_INTERVAL_S)
        current = aw.get_invocation(inv_id)
        status = current.get("status")
    if status != "completed":
        raise AgentWorksError("agent-invocations", 504 if status == "processing" else 502,
                              f"invocation {inv_id} ended with status {status!r}")
    assistant = [m for m in current.get("conversation") or [] if m.get("role") == "assistant"]
    if not assistant:
        raise AgentWorksError("agent-invocations", 502, f"invocation {inv_id} completed without an assistant reply")
    content = assistant[-1].get("content") or ""
    logger.info("invocation %s completed in %.1fs", inv_id, time.time() - started)
    return _parse_json(content if isinstance(content, str) else json.dumps(content)), meta


def _trace_stats(aw: AgentWorksClient, agent_id: str) -> Dict[str, Any]:
    root_spans, trace_count = aw.get_root_spans(agent_id, limit=3)

    # invocation_status lives on the aw_agent_response child span, never on the root — look it up by trace_id
    def status_for(span: Dict[str, Any]) -> str:
        resp = aw.get_response_span(span["trace_id"]) if span.get("trace_id") else None
        if not resp:
            return "running"
        inv = (resp.get("attributes") or {}).get("aw_agent.invocation_status")
        return "success" if inv == "completed" else "failed"

    statuses = [status_for(s) for s in root_spans]
    durations = [s.get("duration_ms") for s in root_spans if s.get("duration_ms")]
    last = root_spans[0] if root_spans else None
    return {
        "trace_count": trace_count,
        "recent_execution_count": len(root_spans),
        "recent_success_count": statuses.count("success"),
        "recent_failure_count": statuses.count("failed"),
        "avg_duration_ms": round(sum(durations) / len(durations)) if durations else None,
        "recent_trace_ids": [s.get("trace_id") for s in root_spans if s.get("trace_id")],
        "last_status": statuses[0] if statuses else None,
        "last_run_at": last.get("start_time") if last else None,
        "last_duration_ms": last.get("duration_ms") if last else None,
    }


def _last_trace_line(stats: Optional[Dict[str, Any]]) -> str:
    if not stats or not stats["recent_execution_count"]:
        return "no executions yet"
    outcome = {"success": "succeeded", "failed": "failed"}.get(stats["last_status"], "is still running")
    return (
        f"most recent run {outcome}, avg {stats['avg_duration_ms']}ms across "
        f"{stats['recent_execution_count']} recent runs ({stats['trace_count']} total executions)"
    )


KEEP_ATTRS = (
    "aw_agent.invocation_status", "aw_agent.id", "aw_agent.definition.name",
    "tool.name", "llm.model", "gen_ai.request.model",
)


def _prune_span(node: Dict[str, Any]) -> Dict[str, Any]:
    attrs = node.get("attributes") or {}
    return {
        "id": node.get("span_id") or node.get("id"),
        "name": node.get("name"),
        "span_type": node.get("span_type"),
        "status": node.get("status"),
        "start_time": node.get("start_time"),
        "duration_ms": node.get("duration_ms"),
        "error": node.get("error"),
        "attributes": {k: attrs[k] for k in KEEP_ATTRS if k in attrs},
        "children": [_prune_span(c) for c in node.get("children") or []],
    }


def _count(node: Dict[str, Any]) -> int:
    return 1 + sum(_count(c) for c in node.get("children") or [])


def _truncate_to_budget(tree: Dict[str, Any], budget: int) -> Tuple[Dict[str, Any], bool]:
    """Drop the deepest levels until the serialized tree fits the response budget."""
    truncated = False

    def depth(n: Dict[str, Any]) -> int:
        return 1 + max((depth(c) for c in n.get("children") or []), default=0)

    def cut(n: Dict[str, Any], level: int, max_level: int) -> None:
        if level >= max_level:
            n["children"] = []
            return
        for c in n.get("children") or []:
            cut(c, level + 1, max_level)

    max_level = depth(tree)
    while len(json.dumps(tree)) > budget and max_level > 1:
        max_level -= 1
        cut(tree, 1, max_level)
        truncated = True
    return tree, truncated


def compose(results: Dict[str, Dict[str, Any]], judges: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Weighted mean of the judges that answered. Returns None when none did."""
    weights = {j["key"]: float(1 if j.get("weight") is None else j["weight"]) for j in judges}
    # A judge with weight 0 is muted: its result is kept for display but does not count.
    good = {k: r for k, r in results.items() if r.get("total_score") is not None and weights.get(k, 1.0) > 0}
    if not good:
        return None
    total_w = sum(weights.get(k, 1.0) for k in good)
    total = sum(r["total_score"] * weights.get(k, 1.0) for k, r in good.items()) / total_w
    scores: Dict[str, int] = {}
    for dim in DIMENSIONS:
        pairs = [((r.get("scores") or {}).get(dim), weights.get(k, 1.0)) for k, r in good.items()]
        pairs = [(v, w) for v, w in pairs if v is not None]
        if pairs:
            scores[dim] = int(round(sum(v * w for v, w in pairs) / sum(w for _, w in pairs)))
    # Lead with the first configured judge's verdict; the UI shows every judge's own.
    verdict = next((good[j["key"]]["verdict"] for j in judges if j["key"] in good and good[j["key"]].get("verdict")), "")
    return {"total_score": int(round(total)), "scores": scores, "verdict": verdict}


def _clean_judge_result(result: Any) -> Dict[str, Any]:
    """Validate and clamp a judge reply. Any malformed shape raises ValueError."""
    def bad() -> ValueError:
        return ValueError(f"unexpected judge reply shape: {json.dumps(result, default=str)[:200]}")

    if not isinstance(result, dict) or "verdict" not in result:
        raise bad()
    scores = result.get("scores") or {}
    if not isinstance(scores, dict):
        raise bad()
    try:
        total = int(result.get("total_score"))
        dims = {k: max(1, min(5, int(scores[k]))) for k in DIMENSIONS if scores.get(k) is not None}
    except (TypeError, ValueError):
        raise bad() from None
    return {"total_score": max(0, min(100, total)), "scores": dims, "verdict": str(result.get("verdict"))[:2000]}


# ── handlers ──────────────────────────────────────────────────────────────────

@FUNC.handler(method="GET", path="/api/agents")
def list_agents(  # pylint: disable=too-many-locals  # joins agents, scores, evaluations, and categories in one pass
    request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """One page of agents with their static scores, stored evaluations, and categories."""
    try:
        limit = max(1, min(int(_query(request, "limit") or DEFAULT_PAGE), MAX_PAGE))
        offset = max(0, int(_query(request, "offset") or 0))
    except ValueError:
        return _error(400, "limit and offset must be integers")
    try:
        ctx = Context()
        scoring_config = ctx.settings.get("scoring")
        # Page over the sorted agent IDs: the order never changes between page requests, so pages
        # fetched separately (or while scores change) neither overlap nor skip. The UI ranks rows.
        # `total` counts IDs, so a page can hold fewer rows than IDs once hidden and deleted agents
        # are dropped, and fewer again when the rows would exceed the response budget; the UI
        # continues from `next_offset`.
        ids = sorted(ctx.aw.list_agent_ids())
        window = ids[offset : offset + limit]
        agents = {a.get("id"): a for a in ctx.aw.get_agents(window)}
        rows: List[Tuple[str, Dict[str, Any]]] = []
        for agent_id in window:
            a = agents.get(agent_id)
            if not a or a.get("is_deleted") or a.get("is_archived"):
                rows.append((agent_id, {}))
                continue
            rec = _summarize_agent(a, scoring_config)
            rows.append((agent_id, {} if _hidden(rec, ctx.settings) else rec))
        live = [aid for aid, rec in rows if rec]
        stored = ctx.store.evaluations(live)
        categories = ctx.store.categories(live)
        out = [_list_row(rec, stored.get(aid), categories.get(aid)) for aid, rec in rows if rec]
        page = _fit_page(out, RESPONSE_BUDGET_BYTES)
        # Advance past the IDs whose rows were returned (plus any skipped hidden/deleted ones).
        consumed = len(window)
        if len(page) < len(out):
            last = page[-1]["agent_id"]
            consumed = window.index(last) + 1
        return Response(code=200, body={
            "agents": page,
            "total": len(ids),
            "offset": offset,
            "next_offset": offset + consumed,
            "refreshed_at": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
        })
    except AgentWorksError as e:
        logger.error("list_agents: %s", e)
        return _error(502, str(e))
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("list_agents failed")
        return _error(500, _unexpected(e))


@FUNC.handler(method="GET", path="/api/agent-traces")
def agent_traces(
    request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """Recent executions for one agent, plus its full static score."""
    agent_id = _query(request, "agent_id")
    if not agent_id:
        return _error(400, "agent_id query parameter is required")
    try:
        ctx = Context()
        agent = ctx.aw.get_agent(agent_id)
        if not agent:
            return _error(404, f"agent {agent_id} not found")
        stats = _trace_stats(ctx.aw, agent_id)
        # With executions and version history known, return the full static score so the row
        # can show it in place of the list's execution-free score.
        versions = ctx.aw.version_count(agent_id)
        summary = _summarize_agent(
            agent, ctx.settings.get("scoring"), trace_count=stats["trace_count"], version_count=versions
        )
        stats.update({"version_count": versions, "score": summary["score"], "score_breakdown": summary["score_breakdown"]})
        return Response(code=200, body=stats)
    except AgentWorksError as e:
        logger.error("agent_traces %s: %s", agent_id, e)
        return _error(502, str(e))
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("agent_traces failed")
        return _error(500, _unexpected(e))


@FUNC.handler(method="GET", path="/api/trace")
def trace(  # pylint: disable=too-many-return-statements  # one early return per invalid request or empty result
    request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """Pruned hierarchical span tree for one trace."""
    trace_id = _query(request, "trace_id")
    if not trace_id:
        return _error(400, "trace_id query parameter is required")
    if not TRACE_ID_RE.match(trace_id):
        return _error(400, "trace_id must contain only letters, digits, and hyphens")
    try:
        ctx = Context()
        spans = ctx.aw.get_trace_spans(trace_id)
        if not spans:
            return _error(404, "No spans found for this trace_id")
        full = build_span_tree(spans)
        if not full:
            return _error(500, "Could not build span tree")
        tree = _prune_span(full)
        total_spans = len(spans)
        tree, truncated = _truncate_to_budget(tree, RESPONSE_BUDGET_BYTES)
        return Response(code=200, body={
            "trace_id": trace_id,
            "span_count": total_spans,
            "shown_span_count": _count(tree),
            "truncated": truncated,
            "tool_calls": sum(1 for s in spans if s.get("span_type") == "tool"),
            "llm_calls": sum(1 for s in spans if s.get("span_type") == "llm"),
            "total_duration_ms": max(
                (s.get("duration_ms") or 0 for s in spans if s.get("span_type") == "aw_agent"), default=0
            ) or None,
            "tree": tree,
        })
    except AgentWorksError as e:
        logger.error("trace %s: %s", trace_id, e)
        return _error(502, str(e))
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("trace failed")
        return _error(500, _unexpected(e))


@FUNC.handler(method="GET", path="/api/evaluation")
def evaluation(
    request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """Full stored evaluation for one agent (composite verdict + per-judge results). The list
    endpoint omits these to stay small; the detail drawer fetches them here on open."""
    agent_id = _query(request, "agent_id")
    if not agent_id:
        return _error(400, "agent_id query parameter is required")
    try:
        record = Store(CustomStorage()).get(EVALUATIONS, agent_id) or {}
        return Response(code=200, body=record)
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("evaluation failed")
        return _error(500, _unexpected(e))


@FUNC.handler(method="GET", path="/api/models")
def list_models(
    _request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """Model IDs the CID offers, for choosing `ai.agents[].model` in manifest.yml."""
    try:
        ctx = Context()
        return Response(code=200, body=ctx.aw.list_models())
    except AgentWorksError as e:
        logger.error("list_models: %s", e)
        return _error(502, str(e))
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("list_models failed")
        return _error(500, _unexpected(e))


def _load_target(ctx: Context, request: Request) -> Tuple[Optional[Dict[str, Any]], Optional[Response]]:
    """The agent named by the body's agent_id, or an error response to return instead."""
    agent_id = (request.body or {}).get("agent_id")
    if not agent_id:
        return None, _error(400, "agent_id is required in the request body")
    agent = ctx.aw.get_agent(agent_id)
    # The app's own judge and Categorizer agents never appear on the board, so they can't be evaluated or
    # categorized either: a verdict on one could repeat its instructions. They answer like a missing agent.
    if not agent or _hidden({"agent_id": agent.get("id"), "agent_name": _agent_name(agent)}, ctx.settings):
        return None, _error(404, f"agent {agent_id} not found")
    return agent, None


@FUNC.handler(method="POST", path="/api/evaluate")
# pylint: disable-next=too-many-locals,too-many-return-statements  # fans out to the judges; one return per refusal
def evaluate(
    request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """Invoke every judge agent and store the composite and per-judge verdicts."""
    try:
        ctx = Context()
        agent, err = _load_target(ctx, request)
        if err or agent is None:
            return err or _error(404, "agent not found")
        refusal = _cooldown_refusal((ctx.store.get(EVALUATIONS, agent["id"]) or {}).get("evaluated_at"),
                                    ctx.settings, "Evaluated")
        if refusal:
            return refusal
        judges = ctx.judges()
        if not judges:
            return _error(500, "no judge agents configured")
        try:
            stats: Optional[Dict[str, Any]] = _trace_stats(ctx.aw, agent["id"])
        except AgentWorksError as e:
            logger.warning("trace stats unavailable for %s: %s", agent["id"], e)
            stats = None
        inputs = _judge_inputs(agent, ctx.settings.get("scoring"), trace_count=(stats or {}).get("trace_count", 0),
                               version_count=ctx.aw.version_count(agent["id"]))
        prompt = JUDGE_USER.format(last_trace=_last_trace_line(stats), **inputs)
        credit = _credit_limit(ctx.settings)

        # Resolve (and cache) every judge's agent ID up front, on this thread. resolve_agent_id
        # writes the settings record when it caches an ID, so doing it here keeps the concurrent
        # workers below from racing that write. A judge that can't be resolved is recorded as a
        # per-judge error.
        judge_ids: Dict[str, str] = {}
        results: Dict[str, Dict[str, Any]] = {}
        for j in judges:
            try:
                judge_ids[j["key"]] = ctx.resolve_agent_id(j["name"])
            except AgentWorksError as e:
                results[j["key"]] = {"error": str(e)[:500]}

        def run(judge: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
            key = judge["key"]
            try:
                raw, meta = _invoke_and_wait(ctx.aw, judge_ids[key], prompt, credit, logger)
                out = _clean_judge_result(raw)
                out.update({
                    "invocation_id": meta.get("invocation_id") or "",
                    "ai_trace_id": meta.get("ai_trace_id") or "",
                })
                return key, out
            except Exception as e:  # pylint: disable=broad-except  # one judge failing must not sink the panel
                logger.warning("judge %s failed for %s: %s", key, agent["id"], e)
                stale = e.status == 404 if isinstance(e, AgentWorksError) else False
                return key, {"error": str(e)[:500], "stale_id": stale}

        runnable = [j for j in judges if j["key"] in judge_ids]
        if runnable:
            with ThreadPoolExecutor(max_workers=len(runnable)) as pool:
                results.update(dict(pool.map(run, runnable)))
        # A cached judge ID that 404s belongs to a deleted or recreated agent: forget it so the
        # next evaluation resolves the name again. Done here, on one thread, like the resolve.
        for j in runnable:
            if results[j["key"]].pop("stale_id", False):
                ctx.forget_agent_id(j["name"])

        composite = compose(results, judges)
        if composite is None:
            errors = "; ".join(f"{k}: {v.get('error') or 'weight 0'}" for k, v in results.items())
            return _error(502, f"no weighted judge answered: {errors}")

        record = ctx.store.get(EVALUATIONS, agent["id"]) or {"agent_id": agent["id"]}
        record.update({
            "agent_name": inputs["agent_name"],
            "total_score": composite["total_score"],
            "scores": composite["scores"],
            "verdict": composite["verdict"],
            "judges": results,
            "evaluated_at": _now(),
        })
        ctx.store.put(EVALUATIONS, agent["id"], record)
        return Response(code=200, body={k: record[k] for k in ("total_score", "scores", "verdict", "judges", "evaluated_at")})
    except AgentWorksError as e:
        logger.error("evaluate: %s", e)
        return _error(502, str(e))
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("evaluate failed")
        return _error(500, _unexpected(e))


@FUNC.handler(method="POST", path="/api/categorize")
def categorize(  # pylint: disable=too-many-return-statements  # one return per way the Categorizer reply can fail
    request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """Invoke the Categorizer agent and return the category it stored with its collection tool.

    The reply only counts once the record for this agent holds the same category, so a run where
    the agent skipped the tool call, or wrote another key, comes back as an error.
    """
    try:
        ctx = Context()
        agent, err = _load_target(ctx, request)
        if err or agent is None:
            return err or _error(404, "agent not found")
        refusal = _cooldown_refusal((ctx.store.get(CATEGORIES, agent["id"]) or {}).get("categorized_at"),
                                    ctx.settings, "Categorized")
        if refusal:
            return refusal
        categorizer_id = ctx.resolve_agent_id(CATEGORIZER_NAME)
        inputs = _judge_inputs(agent, ctx.settings.get("scoring"))
        prompt = CATEGORY_USER.format(agent_id=agent["id"], **inputs)
        try:
            result, _ = _invoke_and_wait(ctx.aw, categorizer_id, prompt, _credit_limit(ctx.settings), logger)
        except AgentWorksError as e:
            if e.status == 404:
                ctx.forget_agent_id(CATEGORIZER_NAME)
            raise
        category = result.get("category") if isinstance(result, dict) else None
        if category not in CATEGORY_TAXONOMY:
            return _error(502, f"categorizer replied {category!r}, which is not in the taxonomy")
        record = ctx.store.get(CATEGORIES, agent["id"]) or {}
        if record.get("agent_id") != agent["id"] or record.get("category") != category:
            return _error(502, f"categorizer replied {category!r} but didn't record it for this agent")
        # The Categorizer writes the record itself; stamp it only after a confirmed success, so a failed run can retry.
        ctx.store.put(CATEGORIES, agent["id"], {**record, "categorized_at": _now()})
        return Response(code=200, body={"category": category})
    except AgentWorksError as e:
        logger.error("categorize: %s", e)
        return _error(502, str(e))
    except (ValueError, json.JSONDecodeError) as e:
        return _error(502, f"categorizer reply was not valid JSON: {e}")
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("categorize failed")
        return _error(500, _unexpected(e))


if __name__ == "__main__":
    FUNC.run()
