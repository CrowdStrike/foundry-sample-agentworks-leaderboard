import { Page, expect } from '@playwright/test';
import { BasePage } from '@crowdstrike/foundry-playwright';

/**
 * Page object for Charlotte AI > AgentWorks, used to confirm the agents and knowledge base the app ships were
 * created on install.
 */
export class AgentWorksPage extends BasePage {
  constructor(page: Page) {
    super(page, 'AgentWorks');
  }

  protected getPagePath(): string {
    return '/charlotte-ai/agent-works/agents';
  }

  protected async verifyPageLoaded(): Promise<void> {
    await expect(this.page.getByRole('columnheader', { name: /^Name/ })).toBeVisible({ timeout: 30000 });
  }

  /** Open the agents list. */
  async navigateToAgents(): Promise<void> {
    return this.withTiming(async () => {
      await this.navigateToPath('/charlotte-ai/agent-works/agents', 'AgentWorks agents');
      await this.verifyPageLoaded();
    }, 'Navigate to AgentWorks agents');
  }

  /** Open the knowledge bases list. */
  async navigateToKnowledge(): Promise<void> {
    return this.withTiming(async () => {
      await this.navigateToPath('/charlotte-ai/agent-works/knowledge', 'AgentWorks knowledge');
      await this.verifyPageLoaded();
    }, 'Navigate to AgentWorks knowledge');
  }

  /** Check that a row with this exact name is listed. Agents list their name as a link, knowledge bases as text. */
  async verifyListed(name: string): Promise<void> {
    await expect(this.page.getByRole('row').getByText(name, { exact: true }).first()).toBeVisible({ timeout: 30000 });
  }
}
