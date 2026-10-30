import { FrameLocator, Locator, Page, expect } from '@playwright/test';
import { AppCatalogPage, BasePage, config } from '@crowdstrike/foundry-playwright';

/**
 * Page object for the AgentWorks Leaderboard dashboard, a Foundry UI page.
 */
export class LeaderboardPage extends BasePage {
  constructor(page: Page) {
    super(page, 'AgentWorks Leaderboard');
  }

  protected getPagePath(): string {
    throw new Error('Direct path navigation not supported. Use navigateToInstalledApp() instead.');
  }

  protected async verifyPageLoaded(): Promise<void> {
    await expect(this.frame().getByText('AgentWorks', { exact: false }).first()).toBeVisible({ timeout: 30000 });
  }

  /** The dashboard's iframe. */
  frame(): FrameLocator {
    return this.page.frameLocator('iframe[name="portal"]');
  }

  /** Open the installed app from the App Catalog. Page URLs change on every deploy, so they're never hardcoded. */
  async navigateToInstalledApp(): Promise<void> {
    return this.withTiming(async () => {
      const catalog = new AppCatalogPage(this.page);
      await catalog.navigateToInstalledApp(config.appName);
      await this.verifyPageLoaded();
    }, 'Navigate to installed app');
  }

  /**
   * Wait for the first agent list to load. The refresh label reads "Updated <time>" after the leaderboard
   * function answers and "Error: ..." if it fails, so this proves the page, the function, and the collections work.
   */
  async verifyAgentListLoaded(): Promise<void> {
    return this.withTiming(async () => {
      const label = this.frame().locator('#refresh-label');
      await expect(label).toHaveText(/^(Updated|Error:)/, { timeout: 60000 });
      await expect(label).toHaveText(/^Updated /);
    }, 'Verify agent list loaded');
  }

  /** Agent rows in the table. Empty when the CID has no agents, which shows the sample-agent guide instead. */
  agentRows(): Locator {
    return this.frame().locator('#tbody tr:not(.empty-guide-row):not(.empty-row)');
  }

  /** The guide shown in place of the table when the CID has no agents to rank. */
  emptyGuide(): Locator {
    return this.frame().locator('#tbody .empty-guide');
  }

  /** Open one of the Top 3, Insights, or Flow panels and wait for it to show. */
  async openPanel(toggleId: string, panelId: string): Promise<void> {
    return this.withTiming(async () => {
      await this.frame().locator(`#${toggleId}`).click();
      await expect(this.frame().locator(`#${panelId}`)).toHaveClass(/\bopen\b/);
    }, `Open ${panelId} panel`);
  }

  /** Type into the agent name filter, which takes a case-insensitive regex. */
  async filterByName(pattern: string): Promise<void> {
    await this.frame().locator('#f-name').fill(pattern);
  }
}
