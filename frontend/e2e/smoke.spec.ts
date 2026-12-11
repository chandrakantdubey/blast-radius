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

  await page.getByRole("navigation", { name: "Views" }).getByRole("button", { name: /Shared exposure/ }).click();
  await expect(page.getByRole("heading", { name: "Shared exposure" })).toBeVisible();
  await expect(page.locator("table tbody tr").first()).toContainText("3");

  await page.getByRole("navigation", { name: "Views" }).getByRole("button", { name: /Compare services/ }).click();
  await page.getByLabel("First service").selectOption("pdfjs");
  await page.getByLabel("Second service").selectOption("couchdb-fauxton");
  await expect(page.getByText(/Jaccard similarity/)).toBeVisible();

  await services.getByRole("button", { name: /zola/ }).click();
  await expect(page.locator("table tbody tr").first()).toBeVisible();

  expect(errors).toEqual([]);
});

test("import a requirements.txt through the UI", async ({ page }) => {
  test.skip(Boolean(process.env.PW_BASE_URL), "the deployed demo is read-only");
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

test("keyboard only: search, open an advisory, select a path", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("list", { name: "Services" }).getByRole("button").first().waitFor();
  await page.locator("#search-input").focus();
  await page.keyboard.type("glob");
  await page.keyboard.press("Enter");
  const hit = page.getByRole("list", { name: "Search results" }).getByRole("button", { name: /GHSA-c6wh-w8c3-cv3g/ });
  await hit.focus();
  await expect(hit).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("graph")).toBeVisible();
  const firstPath = page.locator(".path").first();
  await firstPath.focus();
  await page.keyboard.press("Space");
  await expect(firstPath).toHaveAttribute("aria-pressed", "true");
  // a visible focus indicator is drawn on focused controls
  const outline = await firstPath.evaluate((el) => getComputedStyle(el).outlineStyle);
  expect(outline).not.toBe("none");
});

for (const width of [360, 1920]) {
  test(`no horizontal page scroll at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/");
    await page.getByRole("list", { name: "Services" }).getByRole("button").first().waitFor();
    await page.getByRole("navigation", { name: "Views" }).getByRole("button", { name: /Shared exposure/ }).click();
    await page.locator("table tbody tr").first().waitFor();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("filters narrow the service table", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("list", { name: "Services" }).getByRole("button", { name: /defectdojo/ }).click();
  const rows = page.locator("table tbody tr");
  await rows.first().waitFor();
  const before = await rows.count();
  await page.getByRole("group", { name: "Filters" }).getByLabel("CRITICAL").check();
  await expect(page.getByText(/of \d+ shown/)).toBeVisible();
  const after = await rows.count();
  expect(after).toBeLessThan(before);
  for (const badge of await page.locator("table tbody tr .sev").allTextContents()) expect(badge).toBe("CRITICAL");
});
