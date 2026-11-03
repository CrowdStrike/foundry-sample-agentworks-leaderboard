import { test as baseTest } from '@playwright/test';
import { WorkflowsPage } from '@crowdstrike/foundry-playwright';
import { LeaderboardPage } from './pages/LeaderboardPage';

type FoundryFixtures = {
  leaderboardPage: LeaderboardPage;
  workflowsPage: WorkflowsPage;
};

export const test = baseTest.extend<FoundryFixtures>({
  leaderboardPage: async ({ page }, use) => {
    await use(new LeaderboardPage(page));
  },
  workflowsPage: async ({ page }, use) => {
    await use(new WorkflowsPage(page));
  },
});

export { expect } from '@playwright/test';
