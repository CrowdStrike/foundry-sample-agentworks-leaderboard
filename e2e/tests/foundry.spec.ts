import { test, expect } from '../src/fixtures';

// The suite logs in once, and the console session lasts about 5 minutes, so related checks share one test (and one
// trip through the App Catalog) to keep the whole run, uninstall included, inside that window.
// The tests in the "spends Charlotte AI credits" block invoke the judge and categorizer agents, so every run uses
// credits in the CID. The rest only read AgentWorks data; Load Traces and the trace viewer read existing spans.
test.describe('AgentWorks Leaderboard', () => {
  // Opening the app through the App Catalog can take most of a minute when the console is slow.
  test.beforeEach(() => test.setTimeout(120000));

  test('should render the dashboard, stats, and panels', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    const frame = leaderboardPage.frame();

    await test.step('dashboard and agent list', async () => {
      await expect(frame.getByRole('columnheader', { name: 'Agent', exact: true })).toBeVisible();
      await expect(frame.getByRole('columnheader', { name: /Judge/ })).toBeVisible();
      await expect(frame.getByRole('button', { name: /Evaluate All/ })).toBeVisible();
      await leaderboardPage.verifyAgentListLoaded();
    });

    await test.step('stats match the agent list', async () => {
      const rows = await leaderboardPage.agentRows().count();
      await expect(frame.locator('#s-total')).toHaveText(String(rows));
      await expect(frame.locator('#s-evaluated')).toHaveText(/^\d+$/);
      if (rows === 0) {
        await expect(leaderboardPage.emptyGuide()).toContainText('No agents to rank yet');
        await expect(frame.locator('#s-avg')).toHaveText('—');
        await expect(frame.locator('#s-top')).toHaveText('—');
        return;
      }
      await expect(frame.locator('#s-avg')).toHaveText(/^\d+$/);
      // The Top Agent tile names one of the listed agents.
      const top = (await frame.locator('#s-top').innerText()).trim();
      expect(await leaderboardPage.agentNames()).toContain(top);
    });

    await test.step('Top 3, Insights, and Flow panels', async () => {
      await leaderboardPage.openPanel('podium-toggle', 'podium');
      await expect(frame.locator('#podium .podium-card, #podium .podium-empty').first()).toBeVisible();

      await leaderboardPage.openPanel('insights-toggle', 'insights');
      await expect(frame.getByText('Publish Status')).toBeVisible();
      await expect(frame.getByText('Score Distribution')).toBeVisible();

      await leaderboardPage.openPanel('sankey-toggle', 'sankey-panel');
      await expect(frame.locator('#categorize-all-btn')).toBeVisible();
      await expect(frame.locator('#sankey-svg')).toBeVisible();
    });
  });

  test('should filter, sort, and open an agent', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();
    const total = await leaderboardPage.agentRows().count();
    test.skip(total === 0, 'No agents in this CID to filter');
    const noMatch = frame.getByText('No agents match the current filter.');

    await test.step('name filter', async () => {
      await leaderboardPage.filterByName('^no-agent-has-this-name$');
      await expect(noMatch).toBeVisible();
      await expect(frame.locator('#filters-count')).toHaveText(`0/${total}`);
      await expect(frame.locator('#s-total')).toHaveText('0');
      await leaderboardPage.filterByName('');
      await expect(leaderboardPage.agentRows()).toHaveCount(total);
      await expect(frame.locator('#filters-count')).toHaveText('');
    });

    await test.step('creator filter and name exclusions', async () => {
      await leaderboardPage.filterByCreator('^no-creator-has-this-name$');
      await expect(noMatch).toBeVisible();
      await expect(frame.locator('#filters-count')).toHaveText(`0/${total}`);
      await leaderboardPage.filterByCreator('');
      await expect(leaderboardPage.agentRows()).toHaveCount(total);

      // Excluding the first agent's full name hides it and every agent whose name contains it.
      const first = (await leaderboardPage.agentNames())[0];
      await leaderboardPage.excludeNames(first);
      await expect(leaderboardPage.agentRows().locator('.agent-name', { hasText: first })).toHaveCount(0);
      await expect(frame.locator('#filters-count')).toHaveText(/^\d+\/\d+$/);
      await leaderboardPage.excludeNames('');
      await expect(leaderboardPage.agentRows()).toHaveCount(total);
    });

    await test.step('updated-time range', async () => {
      await expect(frame.locator('#filters-range-label')).toHaveText('All time');
      // Drag the start handle to the end. A quick range like 1h can cover every agent when they were all updated
      // within the hour, which leaves the filter off, so move the handle itself to narrow the range in any CID.
      const from = frame.locator('#f-from');
      await from.fill((await from.getAttribute('max'))!);
      await expect(frame.locator('#filters-range-label')).toContainText('→');
      expect(await leaderboardPage.agentRows().count()).toBeLessThanOrEqual(total);
      await frame.getByRole('button', { name: 'Clear', exact: true }).click();
      await expect(frame.locator('#filters-range-label')).toHaveText('All time');
      await expect(leaderboardPage.agentRows()).toHaveCount(total);
    });

    await test.step('sort by static and judge score', async () => {
      const header = frame.locator('th[data-sort="static"]');
      await expect(header).toHaveClass(/sort-active/);
      const desc = await leaderboardPage.staticScores();
      expect(desc).toEqual([...desc].sort((a, b) => b - a));
      await header.click();
      await expect(header.locator('.sort-arrow')).toHaveText('▴');
      const asc = await leaderboardPage.staticScores();
      expect(asc).toEqual([...asc].sort((a, b) => a - b));
      await frame.locator('th[data-sort="claude"]').click();
      await expect(frame.locator('th[data-sort="claude"]')).toHaveClass(/sort-active/);
      await expect(header).not.toHaveClass(/sort-active/);
      // Put the default order back for the steps below.
      await header.click();
      await expect(header).toHaveClass(/sort-active/);
    });

    await test.step('filter from a Flow node', async () => {
      await leaderboardPage.openPanel('sankey-toggle', 'sankey-panel');
      const node = frame.locator('#sankey-svg .sankey-node rect').first();
      await expect(node).toBeVisible();
      await node.click();
      const chip = frame.locator('#sankey-filter-chip');
      await expect(chip).toHaveClass(/\bactive\b/);
      await expect(chip).toContainText(/^(Category|Tool|Outcome): /);
      expect(await leaderboardPage.agentRows().count()).toBeLessThanOrEqual(total);
      await chip.click();
      await expect(chip).not.toHaveClass(/\bactive\b/);
      await expect(leaderboardPage.agentRows()).toHaveCount(total);
    });

    await test.step('open and close the detail drawer', async () => {
      // Click the name: the Traces cell's refresh button stops the row's click.
      const agentName = leaderboardPage.agentRows().first().locator('.agent-name');
      const name = (await agentName.innerText()).trim();
      await agentName.click();
      const detail = frame.locator('#detail');
      await expect(detail).toBeVisible();
      await expect(frame.locator('#d-name')).toHaveText(name);
      await expect(frame.locator('#d-scores')).toContainText('Static Score');
      await detail.locator('.detail-close').click();
      await expect(detail).toBeHidden();
    });
  });

  test('should load an agent\'s traces and open one in the trace viewer', async ({ leaderboardPage }) => {
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();
    const rows = leaderboardPage.agentRows();
    test.skip(await rows.count() === 0, 'No agents in this CID to load traces for');

    // Loading traces reads AgentWorks spans and invokes no agent. Check the first few agents for one with runs.
    let withRuns = -1;
    for (let i = 0; i < Math.min(await rows.count(), 5) && withRuns < 0; i++) {
      const row = rows.nth(i);
      await row.locator('.trace-load-btn').click();
      await expect(row.locator('.trace-count')).toHaveText(/^\(\d+\)$/, { timeout: 60000 });
      if ((await row.locator('.trace-count').innerText()) !== '(0)') withRuns = i;
    }
    test.skip(withRuns < 0, 'None of the first five agents has executions to view');

    await rows.nth(withRuns).locator('.agent-name').click();
    const detail = frame.locator('#detail');
    await expect(detail).toBeVisible();
    await expect(frame.locator('#d-traces')).toContainText('Recent Executions');
    const view = frame.locator('#d-traces').getByRole('button', { name: /View Trace/ }).first();
    await expect(view).toBeVisible();

    await view.click();
    const modal = frame.locator('#modal');
    await expect(modal).toBeVisible();
    await expect(frame.locator('#m-title')).toHaveText(/^Trace · /, { timeout: 60000 });
    await expect(frame.locator('#m-stats')).toContainText('spans');

    // Collapsing leaves only the root node; expanding brings back every node, however deep the tree.
    const nodes = frame.locator('#m-body .gnode');
    await expect(nodes.first()).toBeVisible();
    const expanded = await nodes.count();
    await modal.getByRole('button', { name: 'Collapse All', exact: true }).click();
    await expect(nodes).toHaveCount(1);
    await modal.getByRole('button', { name: 'Expand All', exact: true }).click();
    await expect(nodes).toHaveCount(expanded);

    await modal.getByRole('button', { name: 'Close', exact: true }).click();
    await expect(modal).toBeHidden();
  });

  test('should create the judge and categorizer agents and the rubric knowledge base on install', async ({ agentWorksPage }) => {
    await agentWorksPage.navigateToAgents();
    for (const name of [
      'AgentWorks Leaderboard Judge (Anthropic)',
      'AgentWorks Leaderboard Judge (OpenAI)',
      'AgentWorks Leaderboard Judge (NVIDIA)',
      'AgentWorks Leaderboard Categorizer',
    ]) {
      await agentWorksPage.verifyListed(name);
    }
    await agentWorksPage.navigateToKnowledge();
    await agentWorksPage.verifyListed('Leaderboard Judging Rubric');
  });

  test('should provision the daily categorize workflow', async ({ workflowsPage }) => {
    test.setTimeout(120000);
    await workflowsPage.navigateToWorkflows();
    await workflowsPage.verifyWorkflowRenders('AgentWorks Leaderboard Categorize New Agents');
  });
});

test.describe('AgentWorks Leaderboard: spends Charlotte AI credits', () => {
  test('should evaluate one agent and show the judge panel in the drawer', async ({ leaderboardPage }) => {
    // Three judges run at once, each with a 90-second deadline, plus the page's polling.
    test.setTimeout(300000);
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();
    const first = leaderboardPage.agentRows().first();
    test.skip(await first.count() === 0, 'No agents in this CID to evaluate');

    await first.locator('.agent-name').click();
    const scores = frame.locator('#d-scores');
    const evalBtn = scores.getByRole('button', { name: /evaluate with Judges/i });
    await expect(evalBtn).toBeVisible();
    // An agent judged in an earlier run already shows scores, so require a new evaluated_at from this click.
    const before = await leaderboardPage.selectedEvaluatedAt();
    await evalBtn.click();
    await expect.poll(() => leaderboardPage.selectedEvaluatedAt(), { timeout: 240000, intervals: [2000] })
      .not.toBe(before);
    expect(await leaderboardPage.selectedEvaluatedAt()).not.toBeNull();
    // A missing or unpublished judge fails the evaluation, so this also proves install created all three.
    await expect(scores).not.toContainText('Evaluation failed');

    await expect(scores).toContainText('Judge Panel (composite)');
    for (const judge of ['Anthropic', 'OpenAI', 'NVIDIA']) {
      await expect(scores).toContainText(`· ${judge}`);
    }
    for (const dimension of ['Security Problem', 'Right Capabilities', 'Analyst Value', 'Impact Potential']) {
      await expect(scores.locator('.subscore-name', { hasText: dimension })).toBeVisible();
    }
    await expect(scores.locator('.verdict-box').first()).not.toBeEmpty();
  });

  test('should categorize one agent and run Evaluate All on it', async ({ leaderboardPage }) => {
    test.setTimeout(300000);
    await leaderboardPage.navigateToInstalledApp();
    await leaderboardPage.verifyAgentListLoaded();
    const frame = leaderboardPage.frame();
    const first = leaderboardPage.agentRows().first();
    test.skip(await first.count() === 0, 'No agents in this CID to categorize');

    // Both bulk runs work on the agents in view, so a name filter keeps each to a single agent call.
    const name = (await first.locator('.agent-name').innerText()).trim();
    await leaderboardPage.filterByName(`^${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`);
    await expect(leaderboardPage.agentRows()).toHaveCount(1);
    const notice = frame.locator('#bulk-notice');

    await test.step('Categorize All fills in the Flow categories', async () => {
      await leaderboardPage.openPanel('sankey-toggle', 'sankey-panel');
      const btn = frame.locator('#categorize-all-btn');
      await btn.click();
      await expect(notice).toContainText('Categorize All');
      await expect(btn).toBeEnabled({ timeout: 120000 });
      await expect(notice).not.toHaveClass(/\bshow\b/);
      await expect(frame.locator('#refresh-label')).not.toContainText('Categorization failed');
      // The Category layer is the first column of nodes; once categorized it names a category, not Uncategorized.
      const labels = frame.locator('#sankey-svg .sankey-node text');
      await expect(labels.first()).toBeVisible();
      await expect(labels.filter({ hasText: /^(Uncategorized)$/ })).toHaveCount(0);
    });

    const evalAll = frame.locator('#eval-all-btn');
    const label = frame.locator('#refresh-label');

    await test.step('Evaluate All shows the keep-this-page-open notice', async () => {
      await evalAll.click();
      await expect(notice).toHaveClass(/\bshow\b/);
      await expect(notice).toContainText('Keep this page open: Evaluate All');
      await expect(evalAll).toHaveText('⚖ Evaluate All', { timeout: 120000 });
      await expect(notice).not.toHaveClass(/\bshow\b/);
      await expect(label).not.toContainText('Evaluation failed');
      await expect(frame.locator('#s-evaluated')).toHaveText('1', { timeout: 30000 });
    });

    await test.step('a second Evaluate All skips the agent it just evaluated', async () => {
      // The run above either evaluated this agent or found it inside the cooldown, so this one spends no credits.
      await evalAll.click();
      await expect(evalAll).toHaveText('⚖ Evaluate All', { timeout: 30000 });
      await expect(label).toHaveText('Evaluation done for 0 of 1 (1 skipped: run recently, try again later)');
    });
  });
});
