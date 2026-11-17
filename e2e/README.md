# E2E Tests

End-to-end tests for the AgentWorks Leaderboard Foundry app using Playwright and [`@crowdstrike/foundry-playwright`](https://github.com/CrowdStrike/foundry-playwright).

## Tests Included

The suite logs in once and the console session lasts about 5 minutes, so related checks share a test (and one trip through the App Catalog) to keep the whole run, uninstall included, inside that window. Each test reports its checks as steps.

- **Dashboard, stats, and panels**: Opens the installed app from the App Catalog and waits for the first agent list to load. The refresh label only reads `Updated` after the `leaderboard` function answers, so this also covers the function, its AgentWorks API access, and the collections it reads. Then checks the stats tiles match the table (or that the sample-agent guide shows when the CID has no agents) and opens **Top 3**, **Insights**, and **Flow**.
- **Filter, sort, and open an agent**: Filters on a name and a creator no agent has, excludes an agent by name, narrows the updated-time range with **1h**, sorts by static score both ways and by judge score, filters the table from a Flow node, and opens and closes the first agent's detail drawer.
- **Traces**: Loads traces for the first agents until one has executions, opens a run in the trace viewer, and checks the span tree collapses to its root and expands back to every node. Loading traces reads existing runs and invokes no agent.
- **Shipped agents**: Checks the three judge agents and the Categorizer appear in **Charlotte AI > AgentWorks > Agents** and the **Leaderboard Judging Rubric** appears under **Knowledge**.
- **Workflow**: Confirms the scheduled **AgentWorks Leaderboard Categorize New Agents** workflow was provisioned on install and renders. It runs daily, so the tests don't execute it.
- **Evaluate** (uses Charlotte AI credits): Evaluates one agent and checks the drawer shows the composite and per-judge scores, the four security dimensions, and a verdict.
- **Categorize and Evaluate All** (uses Charlotte AI credits): Filters to one agent, runs **Categorize All** and checks the Flow shows its category, then runs **Evaluate All** and checks the keep-this-page-open notice shows while it runs.

The last two invoke the app's judge and categorizer agents on a single agent each, so a run uses a few cents of Charlotte AI credits. Tests that need agents skip when the CID has none, and the traces test skips when none of the first five agents has run yet.

## Setup

```bash
npm ci
npx playwright install chromium
cp .env.sample .env
# Edit .env with your credentials
```

## Run Tests

```bash
npm test              # All tests
npm run test:debug    # Debug mode
npm run test:ui       # Interactive UI
```

## Environment Variables

```env
APP_NAME=foundry-sample-agentworks-leaderboard
FALCON_BASE_URL=https://falcon.us-2.crowdstrike.com
FALCON_USERNAME=your-username
FALCON_PASSWORD=your-password
FALCON_AUTH_SECRET=your-mfa-secret
```

**Important:** The `APP_NAME` must exactly match the app name as deployed in Falcon.

## Test Flow

1. **Setup**: Authenticates and installs the app
2. **Dashboard**: Opens the leaderboard, waits for the agent list, and checks the stats, panels, filters, sort, drawer, traces, evaluation, and categorization
3. **AgentWorks**: Checks the shipped agents and knowledge base
4. **Workflow**: Verifies the categorize workflow renders
5. **Teardown**: Uninstalls the app

## CI/CD

Tests run automatically in GitHub Actions on push/PR to main. The workflow deploys the app, runs tests, and cleans up.
