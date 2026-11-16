import { test as baseTest } from '@playwright/test';
import { WorkflowsPage } from '@crowdstrike/foundry-playwright';
import { LeaderboardPage } from './pages/LeaderboardPage';
import { AgentWorksPage } from './pages/AgentWorksPage';

type FoundryFixtures = {
  leaderboardPage: LeaderboardPage;
  agentWorksPage: AgentWorksPage;
  workflowsPage: WorkflowsPage;
};

export const test = baseTest.extend<FoundryFixtures>({
  leaderboardPage: async ({ page }, use) => {
    await use(new LeaderboardPage(page));
  },
  agentWorksPage: async ({ page }, use) => {
    await use(new AgentWorksPage(page));
  },
  workflowsPage: async ({ page }, use) => {
    await use(new WorkflowsPage(page));
  },
});

export { expect } from '@playwright/test';
