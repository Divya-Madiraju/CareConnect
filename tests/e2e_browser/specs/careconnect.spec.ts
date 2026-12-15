import { expect, test } from "@playwright/test";

test.describe("CareConnect Portal E2E Smoke", () => {
  test("login screen renders accessible organization, email, and password controls", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Sign in to Clinical Workspace/i })).toBeVisible();
    await expect(page.getByLabel(/Organization ID/i)).toBeVisible();
    await expect(page.getByLabel(/Email Address/i)).toBeVisible();
    await expect(page.getByLabel(/Password/i)).toBeVisible();
  });
});
