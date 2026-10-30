import { FrameLocator, Page, expect } from '@playwright/test';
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
}
