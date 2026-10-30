![CrowdStrike Falcon](/images/cs-logo.png?raw=true)

# AgentWorks Leaderboard sample Foundry app

The AgentWorks Leaderboard sample Foundry app is a community-driven, open source project which serves as an example of an app which can be built using CrowdStrike's Foundry ecosystem. `foundry-sample-agentworks-leaderboard` is an open source project, not a CrowdStrike product. As such, it carries no formal support, expressed or implied.

This app is one of several App Templates included in Foundry that you can use to jumpstart your development. It comes complete with a set of preconfigured capabilities aligned to its business purpose. Deploy this app from the Templates page with a single click in the Foundry UI, or create an app from this template using the CLI.

> [!IMPORTANT]  
> To view documentation and deploy this sample app, you need access to the Falcon console.

## Description

The AgentWorks Leaderboard scores the Charlotte AI AgentWorks agents in your CID so you can see which ones are worth relying on. Every agent gets a static quality score from its configuration and execution history. A panel of three judge agents, each on a different model provider (Anthropic, OpenAI, and NVIDIA), rates each agent's security value against a shared rubric, and the weighted mean becomes its judge score. A fourth agent sorts agents into security workflow categories for a Sankey view, and a daily workflow categorizes new agents on its own.

The app shows how to ship AI agents and knowledge bases as part of a Falcon Foundry app: agents with pinned models and structured output, a knowledge base the judges share, a function that invokes agents through FalconPy, and a Falcon Fusion workflow that calls the app's own agent.

## Prerequisites

* The Foundry CLI 2.1.0 or later (instructions below).
* A CID with Charlotte AI AgentWorks enabled, and the judge models available in it (see [Judge models](#judge-models)).
* Python 3.14+ (needed if modifying the app's functions). See [Python For Beginners](https://www.python.org/about/gettingstarted/) for installation instructions.

### Install the Foundry CLI

You can install the Foundry CLI with Scoop on Windows or Homebrew on Linux/macOS.

**Windows**:

Install [Scoop](https://scoop.sh/). Then, add the Foundry CLI bucket and install the Foundry CLI.

```shell
scoop bucket add foundry https://github.com/crowdstrike/scoop-foundry-cli.git
scoop install foundry
```

Or, you can download the [latest Windows zip file](https://assets.foundry.crowdstrike.com/cli/latest/foundry_Windows_x86_64.zip), expand it, and add the install directory to your PATH environment variable.

**Linux and macOS**:

Install [Homebrew](https://docs.brew.sh/Installation). Then, add the Foundry CLI repository to the list of formulae that Homebrew uses and install the CLI:

```shell
brew tap crowdstrike/foundry-cli
brew install crowdstrike/foundry-cli/foundry
```

Run `foundry version` to verify it's installed correctly.

## Getting Started

Clone this sample to your local system, or [download as a zip file](https://github.com/CrowdStrike/foundry-sample-agentworks-leaderboard/archive/refs/heads/main.zip) and import it into Foundry.

```shell
git clone https://github.com/CrowdStrike/foundry-sample-agentworks-leaderboard
cd foundry-sample-agentworks-leaderboard
```

Log in to Foundry:

```shell
foundry login
```

Select the following permissions:

- [ ] Create and run RTR scripts
- [x] Create, execute and test workflow templates
- [ ] Create, run and view API integrations
- [ ] Create, edit, delete, and list queries

Deploy the app:

```shell
foundry apps deploy
```

> [!TIP]
> If you get an error that the name already exists, change the name to something unique to your CID in `manifest.yml`.

Once the deployment has finished, you can release the app:

```shell
foundry apps release
```

Next, go to **Foundry** > **App catalog**, find your app, and install it. The dashboard then appears in the Falcon navigation as **AgentWorks Leaderboard**, and the app's four agents appear in **Charlotte AI** > **AgentWorks**. Go to **Falcon Fusion SOAR** > **Workflows** to see the scheduled categorize workflow. Using the app is covered in [app_docs/README.md](app_docs/README.md), which the Falcon console shows under **App docs**.

If your CID has no agents of its own yet, the leaderboard has nothing to rank. [Trying it in a CID with no agents](app_docs/README.md#trying-it-in-a-cid-with-no-agents) has four sample agents to create first.

### The manifest is committed without IDs

Like the `foundry-sample-*` repos, `manifest.yml` is committed with empty `app_id` and artifact `id` values, so it deploys into any CID. `foundry apps deploy` fills those IDs into your local copy for the cloud you deployed to. Don't commit the filled-in copy; blank the IDs again before committing manifest changes:

```bash
yq -i '(.. | select(has("id")).id) |= "" | .app_id = ""' manifest.yml
```

Deploying to a different cloud reuses the same file: blank the IDs, switch profiles with `foundry profile activate`, and deploy again.

### Judge models

The judges are pinned to `bedrock.claude-5-sonnet`, `openai.gpt-5.5`, and `bedrock.nemotron-super-3-120b`, and the Categorizer runs on `openai.gpt-5.5` because it uses `json_with_schema`. Model IDs differ by CID and deploy validates them, so a CID that lacks one fails with `model <id> is not available` (EU-1 has no NVIDIA model, for example). Check before deploying somewhere new and change `ai.agents[].model` in `manifest.yml` if needed. `model` and `tools` are the only agent fields the CLI can't set, so they're edited in the manifest.

```bash
foundry functions exec --function leaderboard --handler list_models --no-prompt
# → {"models": ["bedrock.claude-4-6-sonnet", ...], "default_model_id": "..."}
```

Models from an installed LLM Provider app show up in the same list with a provider prefix. After install, a judge's model can also be changed in **Charlotte AI > AgentWorks** by editing and republishing that agent.

## About this sample app

### Architecture

```mermaid
flowchart TD
    Console["<b>Falcon console</b>"]
    Page["<b>UI page</b> ui/pages/leaderboard<br/>vanilla JS + D3, no build step"]
    Fn["<b>Python function</b> functions/leaderboard<br/>GET /api/agents · /api/agent-traces · /api/trace · /api/models<br/>POST /api/evaluate · /api/categorize"]
    AW["<b>Charlotte AI AgentWorks API</b><br/>/agentic-studio: agents, versions, spans, invocations"]
    Judges["<b>Agents</b> shipped in manifest ai.agents<br/>Judge (Anthropic) · Judge (OpenAI) · Judge (NVIDIA) · Categorizer"]
    KB["<b>Knowledge base</b><br/>Leaderboard Judging Rubric"]
    Coll["<b>Collections</b><br/>leaderboard_evaluations · leaderboard_settings · leaderboard_categories"]
    Wf["<b>Workflow</b> AgentWorks Leaderboard Categorize New Agents<br/>daily: categorizer-queue → Categorizer"]

    Console --> Page
    Page -- "foundry-js falcon.cloudFunction()" --> Fn
    Fn -- "FalconPy, app token" --> AW
    AW -- "invoke + poll" --> Judges
    KB -- "grounds the judges" --> Judges
    Fn -- "FalconPy CustomStorage" --> Coll
    Wf -- "ai_agents. action" --> Judges
    Judges -- "Categorizer: CreateObject tool" --> Coll

    style Console fill:#e1f5ff,stroke:#0277bd,stroke-width:3px,color:#000,font-size:16px
    style Page fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#000,font-size:14px
    style Fn fill:#fff9c4,stroke:#f57f17,stroke-width:2px,color:#000,font-size:14px
    style AW fill:#fce4ec,stroke:#c2185b,stroke-width:2px,color:#000,font-size:14px
    style Judges fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px,color:#000,font-size:14px
    style KB fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px,color:#000,font-size:14px
    style Coll fill:#e0f2f1,stroke:#00695c,stroke-width:2px,color:#000,font-size:14px
    style Wf fill:#fff3e0,stroke:#e65100,stroke-width:2px,color:#000,font-size:14px
```

`manifest.yml` declares all of it, and one deploy ships the page, two functions, three collections, the knowledge base, the four agents, and the workflow.

The three judges share one rubric: the `Leaderboard Judging Rubric` knowledge base defines the four dimensions, the 1-5 scale, how to derive the total, and what the verdict should say, so each judge's system prompt only covers its role, what the request contains, and the reply shape. Changing how agents are judged is one edit to `knowledge-bases/Leaderboard_Judging_Rubric/judging-rubric.md`.

`aw_client.py` calls the agentic-studio endpoints with the app's own token: agent records, spans, agent versions, models, and invocations through FalconPy's `Agents`, `Spans`, `AgentVersions`, `Models`, and `AgentInvocation` service classes. The client is built inside the handler with no arguments, which is how Foundry context auth works, and the manifest declares the `charlotte-ai-agent-definition` read and write scopes.

The Categorizer and the OpenAI judge use `json_with_schema`, so AgentWorks enforces their reply shape from the `output_schema.json` that sits next to each system prompt. Two things trip this up. The schema file has to be named `output_schema.json`: the deploy backend ignores the `output_schema:` value in the manifest and reads that fixed filename, so any other name passes `foundry apps validate` and then fails deploy with `output schema is required when using JSON format`. And the model has to support structured output, which `bedrock.claude-5-sonnet` and `bedrock.nemotron-super-3-120b` do not (`model <id> does not support structured output` at deploy), so the Anthropic and NVIDIA judges stay on plain `json` with the shape spelled out in the prompt. The function validates every reply either way.

### Project structure

```text
manifest.yml                       app definition; docs block points at app_docs/
app_docs/                          in-console documentation for installers and users
agents/AgentWorks_Leaderboard_Judge__*/      one directory per judge: system_prompt.txt (role + JSON shape)
agents/AgentWorks_Leaderboard_Categorizer/   system_prompt.txt (taxonomy + JSON shape), output_schema.json
knowledge-bases/Leaderboard_Judging_Rubric/  judging-rubric.md, the rubric all three judges share
collections/leaderboard_evaluations.json     one record per agent: composite + per-judge scores and verdicts
collections/leaderboard_categories.json      one record per agent: the Categorizer's category
collections/leaderboard_settings.json        single record: judge panel, scoring overrides, credit limit, agent IDs
workflows/categorize_workflow.yml            daily workflow that categorizes agents without a category
functions/categorizer-queue/                 workflow action: agents without a category, with the Categorizer's input
functions/leaderboard/main.py                the UI's handlers
functions/leaderboard/aw_client.py           AgentWorks API client: FalconPy calls, paging, span tree
functions/leaderboard/scoring.py             static score
functions/leaderboard/tests/                 pytest unit tests (no network)
ui/pages/leaderboard/src/index.html          the dashboard (single file, ~2,000 lines)
ui/pages/leaderboard/src/vendor/             D3 v7 and d3-sankey, vendored
e2e/                                         Playwright end-to-end tests (see e2e/README.md)
```

### How it works

`list_agents` lists every agent ID from `/agentic-studio/queries/agents/v2`, sorts the IDs, and hydrates only the requested window of them. It drops deleted and archived agents and the app's own four, computes the static score, and merges the stored judge score and category for just those agents. Paging over sorted IDs means separately fetched pages never overlap or skip, even while an Evaluate All changes scores; the UI does the ranking. Rows carry only what the table, stats, and Sankey read, and a page that would pass 110 KB comes back short with a `next_offset` to continue from, so every response stays under Foundry's 120 KB limit. The UI asks for 100 IDs at a time, in parallel. System prompts, descriptions, score breakdowns, and verdicts stay server side.

`scoring.py` reconstructs the original scoring table (execution count 20, tool breadth 20, system prompt 15, version history 15, description 10, knowledge base 10, A2A tool 5, reasoning 5) with a linear ramp per bucket. Maxima and ramp points can be changed without a redeploy through a `scoring` object in the settings record; `DEFAULT_CONFIG` lists every key. As in the original app, the list view leaves out execution count and version history, since both need per-agent API calls that would add hundreds of requests to every refresh. Loading an agent's traces returns its full static score with both counted, and the row updates; `evaluate` gives the judges the full score too.

`agent_traces` finds an agent's runs with the FQL filter `attributes.aw_agent.id:'<agent id>'+span_type:'aw_agent'`: every `aw_agent` root span carries the agent's ID in `aw_agent.id` (there is no `aw_agent.agent_id`, and no version ID, so runs can't be counted per version). The query's total is the execution count. For the three most recent runs it looks up the `aw_agent_response` span by trace ID, which carries `aw_agent.invocation_status`, and derives pass, fail, or running per run. `trace` fetches every span for a trace ID, links them by `parent_span_id`, keeps only the fields the viewer shows, and trims the deepest levels if the JSON would exceed 110 KB, returning `truncated: true` with shown and total counts.

`evaluate` loads the agent, builds the same user message the original app sent to Claude, and invokes every enabled judge concurrently. Judge agent IDs are resolved once by exact published name and cached in the settings record under that name. Agent names are not unique in a CID, and the versions query still returns the published versions of deleted agents, so a candidate only counts if its agent record is not deleted and is attributed to a Falcon Foundry app (`attribution.origin: foundry`). A name that still matches more than one agent is refused rather than guessed (pin the right ID in `agent_ids`), and a cached ID that stops working is dropped and resolved again on the next evaluation. Each invocation has a 90-second deadline and a credit limit and is polled every two seconds; the JSON reply is parsed and clamped. The composite is the weighted mean of the judges that answered (weight 0 mutes a judge), and a failed judge is recorded with its error without sinking the panel. The record in `leaderboard_evaluations` holds the composite `total_score`, `scores`, and `verdict` plus a `judges` map with each result. `categorize` does the same with the Categorizer, which stores its own category in `leaderboard_categories`, and checks the reply against the taxonomy before returning it to the UI. Handlers run synchronously, so `max_exec_duration_seconds` is 120. Evaluate All in the UI runs eight agents at a time, at most 24 invocations in flight against Foundry's limit of 100.

Each agent has one object in `leaderboard_evaluations` and one in `leaderboard_categories`, both keyed by agent ID, so concurrent evaluations never overwrite each other; `list_agents` reads the records for each page's agents with a small thread pool. `leaderboard_settings` holds one object, `judge_agents`, with the cached agent IDs and the tunables.

#### The daily categorize workflow

`AgentWorks Leaderboard Categorize New Agents` runs at 06:00 UTC and categorizes agents that don't have a category yet, so the Sankey view fills in without anyone clicking **Categorize All**. It calls the `categorizer-queue` function, which returns up to 25 uncategorized agents with the message the Categorizer expects, then loops over them one at a time. Each pass calls the Categorizer through the app's own agent action, `ai_agents.AgentWorks Leaderboard Categorizer`, and the Categorizer stores its category itself with a collection tool.

Three details matter when changing it:

- **An agent action's outputs follow the agent's output format.** An agent with `output_format: json_with_schema` exposes its schema's fields (the Categorizer's answer is `${data['categorize_agent.category']}`, not `.response`), and other formats expose a single `response` string. A reference to an output that doesn't exist deploys fine and then makes the app install fail with no detail. The workflow editor's **Workflow data** panel (App builder > the workflow > Edit) shows the real keys; clicking a pill copies its exact expression.
- **The loop runs only because `find_pending` lists it under `next:`.** Without that, the loop deploys but never runs.
- **A function that a workflow calls needs `--wf-expose` and both schemas when it's created**, which is why the queue is a separate function from `leaderboard`; a handler added to an existing function gets no schemas.

#### The Categorizer's collection tool

The Categorizer writes its own record. `leaderboard_categories` is exposed to agents with `--agent-tools-expose` (`agent_tools_integration: exposed: true` in the manifest), and the Categorizer's `tools` list names the operation it can call:

```yaml
tools:
    - action:collections.leaderboard_categories.CreateObject
```

Each entry is `<type>:<alias>`: the type is `action`, and the alias is `collections.<collection>.<operation>`. Without the `action:` prefix, the deploy fails with a bare 500 and no error detail. The tool takes `collection_name`, `key`, and `body`, and the system prompt tells the Categorizer to use the agent's ID as the key, which is what `categorizer-queue` checks to skip agents that already have a category. CreateObject replaces an object that already has the key, so categorizing an agent again is safe. Each call shows up in the Categorizer's AgentWorks trace as a `tool` span with its input and a `tool_response` span with the stored key.

### Configuration

| Where | Field | Default | Purpose |
|---|---|---|---|
| `manifest.yml` `ai.agents[].model` | model ID | pinned per agent (the Categorizer on `openai.gpt-5.5`, which supports `json_with_schema`) | Model each agent runs on |
| `leaderboard_settings` / `judge_agents` | `judges` | the three shipped judges, weight 1 | Panel: `[{key, name, weight, enabled}]`; `name` is the exact published agent name |
| `leaderboard_settings` / `judge_agents` | `scoring` | `DEFAULT_CONFIG` | `{max: {...}, full: {...}}` overrides for the static score |
| `leaderboard_settings` / `judge_agents` | `credit_cents_limit` | 100 | Charlotte AI credit cap per invocation (the API requires at least 100) |
| `leaderboard_settings` / `judge_agents` | `agent_ids` | resolved on first use | App agent IDs keyed by exact agent name; set one by hand to pin it |
| `functions/leaderboard/main.py` | `POLL_BUDGET_S`, `RESPONSE_BUDGET_BYTES`, `DEFAULT_PAGE` | 100 s, 110 KB, 100 | Timeouts and payload limits |

### Local development

```bash
# unit tests (pure Python, no network)
uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -r functions/leaderboard/requirements.txt pytest==9.0.2
for f in leaderboard categorizer-queue; do .venv/bin/python -m pytest functions/$f/tests -q; done   # one run per function: each imports its own main.py

# run the deployed function's handlers from the CLI (deploy first; exec runs the deployed artifact)
foundry functions exec --function leaderboard --handler list_agents --query 'limit=5' --no-prompt
foundry functions exec --function leaderboard --handler agent_traces --query 'agent_id=<id>' --no-prompt
foundry functions exec --function leaderboard --handler evaluate '{"agent_id": "<id>"}' --no-prompt
foundry functions logs <exec-id>          # logs arrive a few minutes after execution

# serve the UI locally against the deployed backend
foundry ui run
```

Redeploy with `foundry apps deploy --no-prompt --change-type Patch --change-log "..."`, then `foundry apps release`; a Patch release updates the installed app in place. The CLI only reports Successful or Failed; the reason for a failure is behind **Show errors** on the app's page in App manager.

### Troubleshooting

- A collection write fails schema validation after a schema change: existing collections keep the schema they were created with. Both shipped schemas allow additional properties for that reason; a breaking change needs a new collection name.
- `model <id> is not available` at deploy: the CID lacks one of the pinned judge models. Set `ai.agents[].model` to an available ID and redeploy. If the failed deploy left the agent registered with the old model, remove that agent from the manifest, redeploy, then add it back.
- A judge shows "unavailable" in the drawer: its agent is unpublished, was deleted in AgentWorks, or timed out. The composite uses the judges that answered.
- `output schema is required when using JSON format` at deploy: an agent's schema file is not named `output_schema.json`. Rename it and update `output_schema:` in the manifest.
- `model <id> does not support structured output` at deploy: that model cannot use `json_with_schema`. Switch the agent to `output_format: json`, or pick a model that supports structured output.
- `foundry functions exec` refuses to run: files under `functions/` differ from the deployed version, including ignored paths such as `tests/` and `__pycache__/`. Deploy, or pass `--ignore-deploy-warning`.
- `foundry functions exec` says `multiple functions found`: pass `--function leaderboard` (or `categorizer-queue`).
- The App catalog says **Install failed**, or **Settings update failed** after a patch release, with no detail: a workflow references an action output that doesn't exist. Open the workflow in App builder, click **Edit**, and compare each `${data['...']}` reference with the **Workflow data** panel.
- `foundry apps validate` says `deployment is currently in progress`: wait for `foundry apps list-deployments` to settle.

### Querying the same data from Claude

The original project shipped instructions for running the falcon-mcp server locally. The Falcon console now hosts a CrowdStrike MCP server that exposes the same AgentWorks data to Claude and other MCP clients; the Charlotte AI documentation in the console explains how to connect.

## End-to-End Testing

This app includes end-to-end (E2E) tests that verify:
- The leaderboard dashboard renders and loads the agent list through the app's function
- The scheduled categorize workflow is provisioned on install

### Running E2E Tests Locally

```bash
cd e2e
npm ci
npx playwright install chromium
cp .env.sample .env
# Edit .env with your Falcon credentials
npm test
```

The tests will:
1. Install the app
2. Open the leaderboard, wait for the agent list to load, and check its stats, panels, name filter, and agent detail drawer
3. Verify the **AgentWorks Leaderboard Categorize New Agents** workflow renders
4. Uninstall the app

See [e2e/README.md](e2e/README.md) for more details.

## Credits

The AgentWorks Leaderboard was created by Mark Guevara as a dashboard for scoring AgentWorks agents, and adapted into this Falcon Foundry sample.

## Foundry resources

- Foundry documentation: [US-1](https://falcon.crowdstrike.com/documentation/category/c3d64B8e/falcon-foundry) | [US-2](https://falcon.us-2.crowdstrike.com/documentation/category/c3d64B8e/falcon-foundry) | [EU](https://falcon.eu-1.crowdstrike.com/documentation/category/c3d64B8e/falcon-foundry)
- Foundry learning resources: [US-1](https://falcon.crowdstrike.com/foundry/learn) | [US-2](https://falcon.us-2.crowdstrike.com/foundry/learn) | [EU](https://falcon.eu-1.crowdstrike.com/foundry/learn)

---

<p align="center"><img src="/images/cs-logo-footer.png"><br/><img width="300px" src="/images/adversary-goblin-panda.png"></p>
<h3><p align="center">WE STOP BREACHES</p></h3>
