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

  /** Type into the creator filter, which takes a case-insensitive regex. */
  async filterByCreator(pattern: string): Promise<void> {
    await this.frame().locator('#f-creator').fill(pattern);
  }

  /** Type comma-separated name fragments to hide. */
  async excludeNames(terms: string): Promise<void> {
    await this.frame().locator('#f-exclude').fill(terms);
  }

  /** Agent names in table order. */
  async agentNames(): Promise<string[]> {
    return (await this.agentRows().locator('.agent-name').allInnerTexts()).map((n) => n.trim());
  }

  /**
   * When the selected agent was last judged, from the page's own agent list. The drawer doesn't show it, and the
   * function returns a new value on every evaluation, so it proves an evaluation ran rather than an old one showing.
   */
  async selectedEvaluatedAt(): Promise<string | null> {
    const frame = this.page.frame({ name: 'portal' });
    if (!frame) throw new Error('The dashboard iframe is not loaded');
    // `agents` and `selectedId` are top-level `let`s in the page script, so they're in scope here but not on window.
    return frame.evaluate('(agents.find((a) => a.agent_id === selectedId) || {}).evaluated_at || null');
  }

  /** Static scores in table order, read from the Static column (the fifth cell). */
  async staticScores(): Promise<number[]> {
    const cells = await this.agentRows().locator('td:nth-child(5) .score-num').allInnerTexts();
    return cells.map((c) => Number(c.trim()));
  }
}
