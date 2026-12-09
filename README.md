![CrowdStrike Falcon](/images/cs-logo.png?raw=true)

# AgentWorks Leaderboard sample Foundry app

The AgentWorks Leaderboard sample Foundry app is a community-driven, open source project which serves as an example of an app which can be built using CrowdStrike's Foundry ecosystem. `foundry-sample-agentworks-leaderboard` is an open source project, not a CrowdStrike product. As such, it carries no formal support, expressed or implied.

This app is one of several App Templates included in Foundry that you can use to jumpstart your development. It comes complete with a set of preconfigured capabilities aligned to its business purpose. Deploy this app from the Templates page with a single click in the Foundry UI, or create an app from this template using the CLI.

> [!IMPORTANT]  
> To view documentation and deploy this sample app, you need access to the Falcon console.

## Description

The AgentWorks Leaderboard ranks the Charlotte AI AgentWorks agents in a CID. Each agent gets a static score from its configuration and execution history. Three judge agents on different model providers (Anthropic, OpenAI, and NVIDIA) score its security value against a shared rubric knowledge base, and a fourth agent sorts agents into categories for a Sankey view. A daily Falcon Fusion workflow categorizes new agents.

[![The AgentWorks Leaderboard, with the stats bar, the time-range slider, and four agents ranked by static score](app_docs/images/agentworks-leaderboard.png)](app_docs/images/agentworks-leaderboard.png)

Installing and using the app is covered in [app_docs/README.md](app_docs/README.md), which the Falcon console shows under **App docs**.

## Prerequisites

* The Foundry CLI 2.1.0 or later (instructions below).
* A CID with Charlotte AI AgentWorks enabled and the judge models available (see [Judge models](#judge-models)).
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

Next, go to **Foundry** > **App catalog**, find your app, and install it.

`manifest.yml` is committed without `app_id` and artifact `id` values so it deploys to any CID. Deploying fills them in locally, so blank them before you commit:

```bash
yq -i '(.. | select(has("id")).id) |= "" | .app_id = ""' manifest.yml
```

### Judge models

The agents are pinned to `bedrock.claude-5-sonnet`, `openai.gpt-5.5`, and `bedrock.nemotron-super-3-120b`. Deploy fails with `model <id> is not available` when a CID lacks one (EU-1 has no NVIDIA model, for example). List the models a CID offers and change `ai.agents[].model` in `manifest.yml`:

```bash
foundry functions exec --function leaderboard --handler list_models --no-prompt
```

## About this sample app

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

Things to watch for when modifying it:

- The judging rubric lives in `knowledge-bases/Leaderboard_Judging_Rubric/judging-rubric.md`, not in the judges' system prompts.
- An agent with `output_format: json_with_schema` needs a file named exactly `output_schema.json`, because deploy ignores the manifest's `output_schema:` value. Claude and Nemotron don't support structured output. The Anthropic judge uses plain `json`, and the NVIDIA judge uses `text`, because Nemotron sometimes writes a sentence before its JSON and AgentWorks fails a `json` reply that isn't pure JSON. The function pulls the JSON out of the reply either way.
- Agent tools are `<type>:<alias>`, like `action:collections.leaderboard_categories.CreateObject`. Without `action:`, deploy fails with a bare 500.
- In the workflow, an agent action's outputs follow the agent's output format: the category is `${data['categorize_agent.category']}`, not `.response`. A bad reference deploys fine, then the install fails with no detail.
- A function called from a workflow needs `--wf-expose` and both schemas when it's created, which is why `categorizer-queue` is its own function.
- Function responses must stay under 120 KB, so `list_agents` pages and `trace` trims at 110 KB.

Tunables (judge weights, scoring overrides, credit limit, the re-run cooldown, pinned agent IDs) live in the `judge_agents` record of the `leaderboard_settings` collection. `rerun_cooldown_s` (default 300) is how long after a successful evaluation or categorization the same agent can be run again, so repeat calls can't keep spending Charlotte AI credits; set it to 0 to turn the check off. `DEFAULT_CONFIG` in `functions/leaderboard/scoring.py` lists the scoring keys.

## Development

```bash
# unit tests, one run per function
uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -r functions/leaderboard/requirements.txt pytest==9.0.2
for f in leaderboard categorizer-queue; do .venv/bin/python -m pytest functions/$f/tests -q; done

# call a deployed handler
foundry functions exec --function leaderboard --handler list_agents --query 'limit=5' --no-prompt

# serve the UI against the deployed backend
foundry ui run
```

Redeploy with `foundry apps deploy --change-type Patch`, then `foundry apps release`. If a deploy fails, the reason is under **Show errors** on the app's page in App manager.

The Playwright tests in `e2e/` evaluate and categorize one agent each, so a run uses a few cents of Charlotte AI credits in the CID it runs against. See [e2e/README.md](e2e/README.md) to run them.

## Acknowledgments

The AgentWorks Leaderboard was created by Mark Guevara ([@CS-SE-MG](https://github.com/CS-SE-MG)) as a dashboard for scoring AgentWorks agents, and adapted into this Falcon Foundry sample.

## Foundry resources

- [Falcon Foundry documentation](https://docs.crowdstrike.com/access?ft:originId=c3d64B8e)
- [Getting started with Falcon Foundry](https://docs.crowdstrike.com/access?ft:originId=ae43a973)

---

<p align="center"><img src="/images/cs-logo-footer.png"><br/><img width="300px" src="/images/adversary-goblin-panda.png"></p>
<h3><p align="center">WE STOP BREACHES</p></h3>
