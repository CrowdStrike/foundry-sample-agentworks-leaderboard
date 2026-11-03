import { test, expect } from '../src/fixtures';

// None of these tests click Evaluate All, Categorize All, or Load Traces, so a run doesn't spend Charlotte AI credits.
test.describe('AgentWorks Leaderboard', () => {
  test('should render the dashboard and load the agent list', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    const frame = leaderboardPage.frame();

    await expect(frame.getByRole('columnheader', { name: 'Agent', exact: true })).toBeVisible();
    await expect(frame.getByRole('columnheader', { name: /Judge/ })).toBeVisible();
    await expect(frame.getByRole('button', { name: /Evaluate All/ })).toBeVisible();

    await leaderboardPage.verifyAgentListLoaded();
  });

  test('should show stats that match the agent list', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();

    const rows = await leaderboardPage.agentRows().count();
    await expect(frame.locator('#s-total')).toHaveText(String(rows));
    await expect(frame.locator('#s-evaluated')).toHaveText(/^\d+$/);
    if (rows === 0) {
      await expect(leaderboardPage.emptyGuide()).toContainText('No agents to rank yet');
    }
  });

  test('should open the Top 3, Insights, and Flow panels', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();

    await leaderboardPage.openPanel('podium-toggle', 'podium');
    await expect(frame.locator('#podium .podium-card, #podium .podium-empty').first()).toBeVisible();

    await leaderboardPage.openPanel('insights-toggle', 'insights');
    await expect(frame.getByText('Publish Status')).toBeVisible();
    await expect(frame.getByText('Score Distribution')).toBeVisible();

    await leaderboardPage.openPanel('sankey-toggle', 'sankey-panel');
    await expect(frame.locator('#categorize-all-btn')).toBeVisible();
    await expect(frame.locator('#sankey-svg')).toBeVisible();
  });

  test('should filter agents by name', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();
    const total = await leaderboardPage.agentRows().count();
    test.skip(total === 0, 'No agents in this CID to filter');

    await leaderboardPage.filterByName('^no-agent-has-this-name$');
    await expect(frame.getByText('No agents match the current filter.')).toBeVisible();
    await expect(frame.locator('#filters-count')).toHaveText(`0/${total}`);
    await expect(frame.locator('#s-total')).toHaveText('0');

    await leaderboardPage.filterByName('');
    await expect(leaderboardPage.agentRows()).toHaveCount(total);
    await expect(frame.locator('#filters-count')).toHaveText('');
  });

  test('should open and close the agent detail drawer', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();
    const first = leaderboardPage.agentRows().first();
    test.skip(await first.count() === 0, 'No agents in this CID to open');

    // Click the name: the Traces cell's refresh button stops the row's click.
    const agentName = first.locator('.agent-name');
    const name = (await agentName.innerText()).trim();
    await agentName.click();

    const detail = frame.locator('#detail');
    await expect(detail).toBeVisible();
    await expect(frame.locator('#d-name')).toHaveText(name);
    await expect(frame.locator('#d-scores')).toContainText('Static Score');

    await detail.locator('.detail-close').click();
    await expect(detail).toBeHidden();
  });

  test('should provision the daily categorize workflow', async ({ workflowsPage }) => {
    test.setTimeout(120000);
    await workflowsPage.navigateToWorkflows();
    await workflowsPage.verifyWorkflowRenders('AgentWorks Leaderboard Categorize New Agents');
  });
});
