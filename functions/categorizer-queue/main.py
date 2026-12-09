"""Categorizer queue for the AgentWorks Leaderboard's scheduled workflow.

  POST /api/pending-agents  {limit?}  AgentWorks agents with no category yet, each with the
                                       message to send to the Categorizer agent

The workflow loops over `agents` and passes each `message` to the Categorizer through its
`ai_agents.` action. The Categorizer records its answer in the `leaderboard_categories`
collection itself, through its collection tool, so an agent drops out of this queue once
it has been categorized.
"""

from __future__ import annotations

import random

from logging import Logger
from typing import Any, Dict, Iterable, List, Optional, Set, Union

from crowdstrike.foundry.function import APIError, Function, Request, Response
from falconpy import Agents, CustomStorage

FUNC = Function.instance()

CATEGORIES = "leaderboard_categories"
HIDDEN_NAME_PREFIX = "AgentWorks Leaderboard"  # the app's own agents are never categorized
DEFAULT_LIMIT = 25
MAX_LIMIT = 100
PAGE = 500
AGENT_CHUNK = 100

# Same fields the leaderboard function sends from the UI, plus the ID the Categorizer keys its record by.
CATEGORY_USER = """Agent:
- id: {agent_id}
- name: {agent_name}
- description: {description}
- system prompt (context on intent only): {system_prompt}
- tools used: {tools}"""


def _ok(resp: Dict[str, Any], what: str) -> Dict[str, Any]:
    """Return the body of a FalconPy response, or raise if the status isn't 2xx."""
    status = int(resp.get("status_code") or 0)
    body = resp.get("body") or {}
    if status < 200 or status >= 300:
        raise RuntimeError(f"{what} -> {status}: {body.get('errors') or body}")
    return body


def agent_ids(agents: Agents) -> List[str]:
    """IDs of every AgentWorks agent, paging through query_studio_agents."""
    ids: List[str] = []
    while True:
        body = _ok(agents.query_studio_agents(limit=PAGE, offset=len(ids)), "query agents")
        batch = body.get("resources") or []
        ids.extend(batch)
        total = ((body.get("meta") or {}).get("pagination") or {}).get("total")
        if not batch or (total is not None and len(ids) >= total):
            return ids


def hydrate(agents: Agents, ids: Iterable[str]) -> List[Dict[str, Any]]:
    """Full agent records for `ids`, fetched AGENT_CHUNK at a time."""
    ids = list(ids)
    out: List[Dict[str, Any]] = []
    for i in range(0, len(ids), AGENT_CHUNK):
        out.extend(_ok(agents.get_studio_agents(ids=ids[i : i + AGENT_CHUNK]), "get agents").get("resources") or [])
    return out


def categorized_ids(storage: CustomStorage) -> Set[str]:
    """Keys in the categories collection. ListObjects pages by starting key."""
    keys: Set[str] = set()
    start: Optional[str] = None
    while True:
        params: Dict[str, Any] = {"collection_name": CATEGORIES, "limit": PAGE}
        if start:
            params["start"] = start
        body = _ok(storage.ListObjects(**params), f"ListObjects {CATEGORIES}")
        batch = [r if isinstance(r, str) else (r or {}).get("object_key") for r in body.get("resources") or []]
        batch = [k for k in batch if k and k != start]
        if not batch:
            return keys
        keys.update(batch)
        start = batch[-1]


def message_for(agent: Dict[str, Any]) -> Dict[str, Any]:
    """Queue entry for one agent: its ID, name, and the message for the Categorizer."""
    av = agent.get("active_version") or {}
    tools = [
        t.get("name_override") or t.get("name") or t.get("id") or ""
        for t in av.get("tools") or []
        if isinstance(t, dict)
    ]
    name = av.get("name") or agent.get("name") or ""
    return {
        "agent_id": agent["id"],
        "agent_name": name,
        "message": CATEGORY_USER.format(
            agent_id=agent["id"],
            agent_name=name,
            description=(av.get("description") or "")[:300],
            system_prompt=(av.get("system_prompt") or "")[:500],
            tools=", ".join(t for t in tools if t)[:300],
        ),
    }


def pending(agents: Agents, storage: CustomStorage, limit: int, rng: Any = random) -> List[Dict[str, Any]]:
    """Up to `limit` live agents that have no category yet, as Categorizer messages.

    The order is shuffled on every run, so agents the Categorizer keeps failing on can't take
    every slot while newer agents wait.
    """
    done = categorized_ids(storage)
    todo = [i for i in sorted(agent_ids(agents)) if i not in done]
    rng.shuffle(todo)
    out: List[Dict[str, Any]] = []
    # Hydrate a chunk at a time and stop once `limit` agents are queued. Deleted and archived
    # agents, and the app's own agents, are skipped.
    for i in range(0, len(todo), AGENT_CHUNK):
        for a in hydrate(agents, todo[i : i + AGENT_CHUNK]):
            name = (a.get("active_version") or {}).get("name") or a.get("name") or ""
            if (
                a.get("id")
                and not a.get("is_deleted")
                and not a.get("is_archived")
                and not name.startswith(HIDDEN_NAME_PREFIX)
            ):
                out.append(message_for(a))
                if len(out) >= limit:
                    return out
    return out


@FUNC.handler(method="POST", path="/api/pending-agents")
def pending_agents(
    request: Request, _config: Union[Dict[str, Any], None], logger: Logger
) -> Response:
    """Return the agents still waiting for a category, capped at `limit`."""
    try:
        limit = max(1, min(int((request.body or {}).get("limit") or DEFAULT_LIMIT), MAX_LIMIT))
    except (TypeError, ValueError):
        return Response(code=400, errors=[APIError(code=400, message="limit must be an integer")])
    try:
        # Construct the clients inside the handler: Foundry context auth is only visible here.
        queue = pending(Agents(), CustomStorage(), limit)
        logger.info("queued %d agents for the Categorizer", len(queue))
        return Response(code=200, body={"agents": queue, "count": len(queue)})
    except Exception as e:  # pylint: disable=broad-except  # report any failure as an error response, never crash the handler
        logger.exception("pending_agents failed")
        return Response(code=500, errors=[APIError(code=500, message=f"unexpected error ({type(e).__name__})")])


if __name__ == "__main__":
    FUNC.run()
