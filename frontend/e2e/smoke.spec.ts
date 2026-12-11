import { expect, test } from "@playwright/test";

// End-to-end workflow on the committed Demo_Store: search -> advisory -> graph -> path -> service -> fix plan.
test("judge workflow on the demo store", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));

  await page.goto("/");
  const services = page.getByRole("list", { name: "Services" });
  await expect(services.getByRole("button", { name: /couchdb-fauxton/ })).toBeVisible();
  await expect(page.getByText(/nodes · .* relationships/)).toBeVisible();

  await page.fill("#search-input", "glob");
  await page.press("#search-input", "Enter");
  await page.getByRole("button", { name: /GHSA-c6wh-w8c3-cv3g/ }).first().click();

  const graph = page.getByTestId("graph");
  await expect(graph).toBeVisible();
  expect(Number(await graph.getAttribute("data-nodes"))).toBeGreaterThan(3);
  await expect(page.getByText(/Reaches 3 service/)).toBeVisible();

  await page.getByRole("tab", { name: /Paths/ }).click();
  const firstPath = page.locator(".path").first();
  await firstPath.click();
  await expect(firstPath).toHaveAttribute("aria-pressed", "true");

  await services.getByRole("button", { name: /defectdojo/ }).click();
  await expect(page.locator("table tbody tr").first()).toBeVisible();

  await page.getByRole("tab", { name: "Fix plan" }).click();
  await expect(page.getByText(/greedy plan/)).toBeVisible();
  await page.locator(".step").first().click();
  await expect(page.getByRole("heading", { name: /Step 1:/ })).toBeVisible();

  await page.getByRole("button", { name: /Shared exposure/ }).click();
  await expect(page.getByRole("heading", { name: "Shared exposure" })).toBeVisible();
  await expect(page.locator("table tbody tr").first()).toContainText("3");

  await page.getByRole("button", { name: /Compare services/ }).click();
  await page.getByLabel("First service").selectOption("pdfjs");
  await page.getByLabel("Second service").selectOption("couchdb-fauxton");
  await expect(page.getByText(/Jaccard similarity/)).toBeVisible();

  await services.getByRole("button", { name: /zola/ }).click();
  await expect(page.locator("table tbody tr").first()).toBeVisible();

  expect(errors).toEqual([]);
});

test("import a requirements.txt through the UI", async ({ page }) => {
  await page.goto("/");
  await page.getByText("Import a lockfile").click();
  await page.getByLabel("Service name").fill("e2e-import");
  await page.getByLabel("Lockfile").setInputFiles({
    name: "requirements.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("django==3.1.12\nrequests==2.25.1\n"),
  });
  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Imported e2e-import" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Services" }).getByRole("button", { name: /e2e-import/ })).toBeVisible({
    timeout: 30_000,
  });
  // After an import every query refetches through the single DB thread; CI runners are slower.
  await expect(page.locator("table tbody tr").first()).toBeVisible({ timeout: 30_000 });
});
