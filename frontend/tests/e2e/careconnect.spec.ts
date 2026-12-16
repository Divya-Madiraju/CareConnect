import { expect, test } from "@playwright/test";

const ORG_ID = process.env.CARECONNECT_DEMO_ORG_ID || "";

test.describe("CareConnect Live Full-Stack E2E", () => {
  test("doctor logs in, registers a patient, checks appointments & AI intelligence chatbot", async ({ page }) => {
    test.skip(!ORG_ID, "Requires CARECONNECT_DEMO_ORG_ID from seeded backend");

    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Sign in to Clinical Workspace/i })).toBeVisible();

    await page.getByLabel(/Organization ID/i).fill(ORG_ID);
    await page.getByLabel(/Email Address/i).fill("doctor@demo.careconnect.org");
    await page.getByLabel(/Password/i).fill("DemoPass123!");
    await page.getByRole("button", { name: /Sign in/i }).click();

    await expect(page.getByText("Dr. Ananya Rao (Synthetic)", { exact: true })).toBeVisible();

    await page.getByRole("link", { name: "Patients" }).click();
    await expect(page.getByRole("heading", { name: "Patient Registry" })).toBeVisible();

    const uniqueSuffix = Date.now().toString().slice(-5);
    await page.getByLabel("First Name").fill("Playwright");
    await page.getByLabel("Last Name").fill(`Patient${uniqueSuffix}`);
    await page.getByLabel("Date of Birth").fill("1993-07-12");
    await page.getByLabel("Gender").selectOption("female");
    await page.getByLabel("Phone").fill(`+9199001${uniqueSuffix}`);
    await page.getByLabel("Blood Group").fill("B+");
    await page.getByRole("button", { name: /Register Patient/i }).click();

    await expect(page.getByText(`Playwright Patient${uniqueSuffix}`)).toBeVisible();

    await page.getByRole("link", { name: "Appointments" }).click();
    await expect(page.getByRole("heading", { name: "Appointment Scheduling" })).toBeVisible();

    await page.getByRole("link", { name: "Intelligence & AI" }).click();
    await expect(page.getByText(/Model Governance Registry/i)).toBeVisible();
    await page.getByPlaceholder(/Ask about visiting hours/i).fill("I have severe chest pain");
    await page.getByRole("button", { name: "Ask" }).click();
    await expect(page.getByText(/Intent: emergency_escalation/i)).toBeVisible();

    await page.getByRole("button", { name: /Sign out/i }).click();
    await page.getByLabel(/Organization ID/i).fill(ORG_ID);
    await page.getByLabel(/Email Address/i).fill("admin@demo.careconnect.org");
    await page.getByLabel(/Password/i).fill("DemoPass123!");
    await page.getByRole("button", { name: /Sign in/i }).click();

    await expect(page.getByRole("link", { name: "Hospital Admin" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Doctor & EHR" })).toHaveCount(0);
    await page.getByRole("link", { name: "Hospital Admin" }).click();
    await expect(page.getByText(/CareConnect Central Campus/i)).toBeVisible();
  });

  test("rejects invalid credentials cleanly and enforces nurse role portal isolation", async ({ page }) => {
    test.skip(!ORG_ID, "Requires CARECONNECT_DEMO_ORG_ID from seeded backend");

    await page.goto("/");
    await page.getByLabel(/Organization ID/i).fill(ORG_ID);
    await page.getByLabel(/Email Address/i).fill("nurse@demo.careconnect.org");
    await page.getByLabel(/Password/i).fill("WrongPassword!");
    await page.getByRole("button", { name: /Sign in/i }).click();

    await expect(page.getByText(/Invalid credentials|Incorrect/i)).toBeVisible();

    await page.getByLabel(/Password/i).fill("DemoPass123!");
    await page.getByRole("button", { name: /Sign in/i }).click();

    await expect(page.getByText("Nurse Kavita Nair (Synthetic)", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Hospital Admin" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Nursing, ICU & ED" })).toBeVisible();
    await page.getByRole("link", { name: "Nursing, ICU & ED" }).click();
    await expect(page.getByRole("heading", { name: /Nursing, Beds & Emergency Triage/i })).toBeVisible();
  });

  test("hospital admin inspects Phase 12 Command Center, Finance Intel CSV export & Assets portals live", async ({ page }) => {
    test.skip(!ORG_ID, "Requires CARECONNECT_DEMO_ORG_ID from seeded backend");

    await page.goto("/");
    await page.getByLabel(/Organization ID/i).fill(ORG_ID);
    await page.getByLabel(/Email Address/i).fill("admin@demo.careconnect.org");
    await page.getByLabel(/Password/i).fill("DemoPass123!");
    await page.getByRole("button", { name: /Sign in/i }).click();

    await page.getByRole("link", { name: "Command & Workflows" }).click();
    await expect(page.getByRole("heading", { name: /Hospital Command Center & Clinical Workflows/i })).toBeVisible();

    await page.getByRole("link", { name: "Finance Intel" }).click();
    await expect(page.getByRole("heading", { name: /Hospital Financial Intelligence & Revenue Cycle/i })).toBeVisible();
    await page.getByRole("button", { name: /Export Financial Ledger \(CSV\)/i }).click();
    await expect(page.getByText(/Exported \d+ financial ledger row/i)).toBeVisible();

    await page.getByRole("link", { name: "Assets & Supply" }).click();
    await expect(page.getByRole("heading", { name: /Hospital Assets, Maintenance & Contracts/i })).toBeVisible();
  });

  test("radiologist logs into RIS workbench, registers modality, and inspects worklist & PACS panel", async ({ page }) => {
    test.skip(!ORG_ID, "Requires CARECONNECT_DEMO_ORG_ID from seeded backend");

    await page.goto("/");
    await page.getByLabel(/Organization ID/i).fill(ORG_ID);
    await page.getByLabel(/Email Address/i).fill("radiologist@demo.careconnect.org");
    await page.getByLabel(/Password/i).fill("DemoPass123!");
    await page.getByRole("button", { name: /Sign in/i }).click();

    await expect(page.getByText("Dr. Vikram Joshi (Radiologist)", { exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Radiology" }).click();
    await expect(page.getByRole("heading", { name: /Radiology & Medical Imaging Workbench/i })).toBeVisible();
    await expect(page.getByText("Critical Findings Pending")).toBeVisible();

    const uniqueMod = `CT-${Date.now().toString().slice(-4)}`;
    await page.getByLabel("Modality Code").fill(uniqueMod);
    await page.getByLabel("Modality Name").fill("Playwright CT Suite");
    await page.getByLabel("Location").fill("Radiology Wing A");
    await page.getByRole("button", { name: "Register Imaging Modality" }).click();

    await expect(page.getByText(new RegExp(`Registered modality ${uniqueMod}`))).toBeVisible();
    await expect(page.getByText(`${uniqueMod} — Playwright CT Suite`)).toBeVisible();
  });
});
