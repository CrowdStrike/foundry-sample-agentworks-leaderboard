# E2E Tests

End-to-end tests for the AgentWorks Leaderboard Foundry app using Playwright and [`@crowdstrike/foundry-playwright`](https://github.com/CrowdStrike/foundry-playwright).

## Tests Included

- **Dashboard**: Opens the installed app from the App Catalog, checks the leaderboard table and its **Evaluate All** button render, and waits for the first agent list to load. The refresh label only reads `Updated` after the `leaderboard` function answers, so this also covers the function, its AgentWorks API access, and the collections it reads.
- **Workflow**: Confirms the scheduled **AgentWorks Leaderboard Categorize New Agents** workflow was provisioned on install and renders. It runs daily, so the tests don't execute it.

The tests don't evaluate or categorize agents, since each invocation uses Charlotte AI credits.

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
2. **Dashboard**: Opens the leaderboard and waits for the agent list
3. **Workflow**: Verifies the categorize workflow renders
4. **Teardown**: Uninstalls the app

## CI/CD

Tests run automatically in GitHub Actions on push/PR to main. The workflow deploys the app, runs tests, and cleans up.
