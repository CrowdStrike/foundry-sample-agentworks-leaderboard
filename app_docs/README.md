# AgentWorks Leaderboard

A live scoreboard for the Charlotte AI AgentWorks agents in your CID. Every agent gets a static quality score from its configuration and execution history. On request, a panel of AI judges rates each agent's security value, and a categorizer sorts agents into workflow categories for a Sankey view.

## What you see

![The AgentWorks Leaderboard, with the stats bar, the time-range slider, and four agents ranked by static score](images/agentworks-leaderboard.png)

The stats bar shows total agents, how many have been judged, the average score, and the current leader, with a gold, silver, and bronze podium below it. An insights panel charts publish status, trace outcomes, and score distribution. The Sankey flow runs Category to Tool to Trace outcome; click any node to filter the table.

The agent table sorts by static or judge score and filters by name, creator, and exclusions. Selecting an agent opens a drawer with the composite judge score, each judge's own score beneath it, the four security dimensions, one verdict per judge, recent trace links, and a re-evaluate button. Any recent execution opens in a trace viewer as a collapsible span tree with per-span details. A time-range slider filters agents by when they were last updated. The table reloads every 60 seconds and pauses while a filter is active.

## Prerequisites

- **Falcon Insight XDR, Falcon Next-Gen SIEM, or Falcon Foundry.** Any one of these lets you install Foundry apps, with no limit on how many. The base [execution entitlement tier](https://docs.crowdstrike.com/access?ft:originId=oe5fed33) includes 10,000 action executions a month and 1 GB of collection storage.
- **Charlotte AI with AgentWorks.** The app reads the agents in your CID and runs its own judge and categorizer agents. Each evaluation and categorization uses Charlotte AI credits.
- **Models.** The judge agents are pinned to `bedrock.claude-5-sonnet`, `openai.gpt-5.5`, and `bedrock.nemotron-super-3-120b`, and the Categorizer to `openai.gpt-5.5`. Whoever deploys the app to your CID checks that those models are offered there (see the project README). A missing model stops the deploy, not the install.
- **Scopes.** The app asks for **Charlotte AI Agent Definition: read, write** to list agents, read traces, and invoke its judge agents. It needs no API client.
- **Roles.** Installing needs App User, App Developer, or Falcon Administrator. The app defines no roles of its own, so anyone with one of those roles can open the dashboard.

## Install

1. Open the app in **Falcon Foundry > App catalog** and click **Install now**.
2. Accept the permissions. Beyond the scopes every Falcon Foundry app needs for its pages, functions, and collections, this app asks for **Charlotte AI Agent Definition: read, write** to list agents, read traces, and invoke its judge agents.
3. Click **Save and install**. The dashboard appears in the Falcon navigation as **AgentWorks Leaderboard**.

After install, the app's catalog page shows the granted permissions:

![AgentWorks Leaderboard in the App Catalog with its granted permissions](images/app-catalog-permissions.png)

## First run

Four agents ship with the app and appear in **Charlotte AI > AgentWorks > Agents**: **AgentWorks Leaderboard Judge (Anthropic)**, **Judge (OpenAI)**, **Judge (NVIDIA)**, and the **Categorizer**. The leaderboard hides them from its own table. The three judges share the **Leaderboard Judging Rubric** knowledge base, which also ships with the app.

![The app's judge and categorizer agents listed in AgentWorks](images/agentworks-agents.png)

The dashboard loads every agent in the CID with its static score. Nothing is judged until you click **Evaluate All** or the button on a single agent. Categories fill in on their own: the **AgentWorks Leaderboard Categorize New Agents** workflow runs daily at 06:00 UTC and categorizes up to 25 agents that don't have a category yet, and **Categorize All** does the same on demand. An evaluation invokes all three judges at once and a categorization invokes the Categorizer; both consume Charlotte AI credits in your CID. To keep repeat runs from spending credits, an agent can be evaluated or categorized again only 5 minutes after its last successful run. A run that failed can be retried right away. Results are stored in the app's collections, so they survive reloads and are the same for everyone who opens the dashboard.

**Evaluate All**, **Categorize All**, and **Load Traces** run from your browser tab, one request per agent, so keep the page open until the button returns to normal. Closing or leaving the page stops the run once the requests already sent finish, and a notice at the bottom of the page says so while a run is going. Every finished agent is saved as it completes, and **Categorize All** picks up with the agents that don't have a category yet.

## Trying it in a CID with no agents

The leaderboard ranks the agents that already exist in your CID. When it finds none, the dashboard shows the four sample agents below in place of the table. To see it work, create a few agents in **Charlotte AI > AgentWorks > Agents** and publish them. The four below were written to land at different spots on the board: three focused security agents with tools, and one deliberately vague agent with none. Any model your CID offers works. For each tool, search the tool picker for the name shown; skip any tool your CID doesn't have.

**Phishing Alert Triage** (reasoning on)

- Description: Triages phishing-related alerts: enriches the affected host and sender indicators, summarizes the evidence, and recommends a disposition for the SOC analyst
- System prompt: You are a SOC triage assistant for phishing alerts. For each alert: (1) get the affected host's details and recent activity with the device tools; (2) look up the sender domain, URLs, and attachment hashes with intel_query_indicators; (3) summarize the evidence in plain language; (4) recommend one disposition (true positive, benign, or needs investigation) with a confidence level; (5) add your summary as an alert comment. Never change an alert's status without stating the evidence. If an indicator has no intel match, say so rather than guessing.
- Tools: `get_device_details`, `device_query`, `intel_query_indicators`, `alert_add_comment`, `alert_update_status`

**IOC Lookup Assistant**

- Description: Looks up IPs, domains, URLs, and file hashes against CrowdStrike threat intelligence and sandbox reports, and creates custom IOCs on request
- System prompt: You help analysts investigate indicators of compromise. Given an IP, domain, URL, or hash, query threat intelligence with intel_query_indicators and, for files, check sandbox reports. Report the verdict, associated actors or malware families, and first/last seen dates. Only create a custom IOC when the analyst explicitly asks, and confirm the action, severity, and expiration first.
- Tools: `intel_query_indicators`, `sandbox_get_reports`, `ioc_create_custom`

**Identity Risk Responder**

- Description: Investigates risky identities with Falcon Identity Protection and recommends containment such as password resets or watchlisting
- System prompt: You investigate identity risk. Look up the user and their risk factors with the identity protection tools, enrich their recent endpoints, and recommend containment. Ask before resetting a password or adding an endpoint to the watchlist.
- Tools: `identity_protection_get_users`, `identity_protection_enrich_user`, `identity_protection_enrich_endpoint`, `identity_protection_ad_reset_password`, `identity_protection_add_endpoint_watchlist`

**General Helper**

- Description: Helps with stuff
- System prompt: You are a helpful assistant. Answer questions.
- Tools: none

Once they're published, reload the dashboard. All four appear with static scores right away; click **Evaluate All** and **Categorize All** to have the judges score them and the Categorizer sort them. Expect General Helper near the bottom. Evaluating and categorizing them consumes Charlotte AI credits like any other run.

To script this instead, FalconPy 1.6.6 and later has an `Agents` class: `create_or_update_agent` creates each agent from a version definition, and `update_agent` publishes it. The API client needs **Charlotte AI Agent Definition: read, write**. Uninstalling or deleting the app doesn't touch agents created this way, so you only need to create them once per CID.

## How scoring works

### Static score (0 to 100)

Computed from the agent's configuration and execution history, no AI involved.

| Dimension | Max | Signal |
|---|---|---|
| Execution count | 20 | Number of recorded runs, counted once the agent's traces are loaded |
| Tool breadth | 20 | Count of distinct tools wired up |
| System prompt | 15 | Meaningful, non-empty prompt |
| Version history | 15 | Multiple saved versions, counted once the agent's traces are loaded |
| Description | 10 | Non-empty, adequately detailed |
| Knowledge base | 10 | Has an attached knowledge base |
| A2A tool | 5 | Exposed as a tool for other agents |
| Reasoning | 5 | Reasoning enabled in the model settings |

### Judge score (four dimensions)

Each judge receives the agent's name, description, system prompt, tool list, model, execution status, and static score, and returns:

| Dimension | Range | Question |
|---|---|---|
| Security Problem | 1 to 5 | Does it target a real, high-priority pain point? |
| Right Capabilities | 1 to 5 | Does it have the tools to solve the problem end to end? |
| Analyst Value | 1 to 5 | Would a SOC analyst rely on this day to day? |
| Impact Potential | 1 to 5 | How much could it move the needle for a security team? |

Each judge also returns a total from 0 to 100, weighted by importance to real security outcomes, and a short verdict written for a CISO. The leaderboard shows the average across judges as the agent's judge score and keeps every judge's scores and verdict in the drawer.

### Categories

The Categorizer assigns exactly one of: Threat Detection & Triage, Threat Intelligence, Investigation & Forensics, Incident Response, Vulnerability & Exposure Management, Identity & Access Security, Compliance & Reporting, SOC Automation & Orchestration, Research & Knowledge Assistant, or Other.

## Changing a judge's model

Open the agent in **Charlotte AI > AgentWorks**, choose **Model settings**, pick a model, save, and publish the new version. Models from an installed LLM Provider app appear in that list.

## Troubleshooting

- An evaluation error mentions a missing published agent: a judge or the Categorizer is unpublished or was deleted. Reinstalling the app recreates them.
- An evaluation error says several published agents share a judge's name: more than one live Falcon Foundry app ships an agent with that name, and the leaderboard won't guess which one is the judge. Add the app's agent ID for that name under `agent_ids` in the app's `leaderboard_settings` record. Deleted agents, such as the ones an earlier install left behind, and agents created by hand in AgentWorks are ignored.
- A judge shows "unavailable" in the drawer: that agent is unpublished, was deleted, or its run timed out. The other judges still count.
- An evaluation failed or timed out: the agent's model is unavailable in the CID or the run exceeded the 90-second deadline. Check the agent's trace in AgentWorks, then re-evaluate.
- An evaluation says "Evaluated N minutes ago. Try again in M minutes", or a bulk run reports agents as skipped: that agent was evaluated or categorized in the last 5 minutes, and its result is still current. Wait, or change `rerun_cooldown_s` in the app's `leaderboard_settings` record.
- A trace shows "showing N of M" spans: the full tree exceeds what a Falcon Foundry function can return. The deepest levels were trimmed; counts and timings still cover the whole trace.
