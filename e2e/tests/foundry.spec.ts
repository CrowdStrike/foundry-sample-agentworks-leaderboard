import { test, expect } from '../src/fixtures';

test.describe('AgentWorks Leaderboard', () => {
  test('should render the dashboard and load the agent list', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    const frame = leaderboardPage.frame();

    await expect(frame.getByRole('columnheader', { name: 'Agent', exact: true })).toBeVisible();
    await expect(frame.getByRole('columnheader', { name: /Judge/ })).toBeVisible();
    await expect(frame.getByRole('button', { name: /Evaluate All/ })).toBeVisible();

    await leaderboardPage.verifyAgentListLoaded();
  });

  test('should provision the daily categorize workflow', async ({ workflowsPage }) => {
    test.setTimeout(120000);
    await workflowsPage.navigateToWorkflows();
    await workflowsPage.verifyWorkflowRenders('AgentWorks Leaderboard Categorize New Agents');
  });
});
