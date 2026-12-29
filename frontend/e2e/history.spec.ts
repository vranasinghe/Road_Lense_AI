import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fakeCamera, startLive, stopLive } from "./camera";

/** One bus drives right, then left, every 12 s. SYNTHETIC video, real model, real database. */
test.use({ ...fakeCamera("cross"), timezoneId: "Asia/Colombo" });

async function addSample(page: Page) {
  await page.goto("/history");
  await page.getByRole("button", { name: "Add a sample session" }).click();
  await expect(page.getByTestId("history-volume")).toBeVisible();
}

test("a monitored session appears in the history with the same counts", async ({ page }) => {
  test.setTimeout(90_000);
  await startLive(page);
  await page.getByRole("button", { name: "Draw counting line" }).click();
  const editor = page.getByTestId("line-editor");
  await editor.scrollIntoViewIfNeeded();
  const box = (await editor.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.1);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.95, { steps: 3 });
  await page.mouse.up();
  await page.getByRole("button", { name: "Save line" }).click();
  await expect(page.getByTestId("total")).toHaveText("2", { timeout: 30_000 });
  await expect(page.getByText("Counts are saved every few seconds")).toBeVisible();
  await stopLive(page);
  const total = await page.getByTestId("total").innerText();
  const directions = await Promise.all(
    ["forward", "reverse"].map((id) => page.getByTestId(id).innerText()),
  );

  await page.getByRole("link", { name: "History" }).first().click();
  await expect(page.getByTestId("session-row")).toHaveCount(1);
  await expect(page.getByTestId("session-row")).toContainText(`${total} crossings`);
  await expect(page.getByTestId("summary-crossings")).toHaveText(total);
  for (const [i, id] of ["forward", "reverse"].entries()) {
    await expect(page.getByTestId(`bar-${id}`).locator("[data-count]")).toHaveText(directions[i]);
  }
  await expect(page.getByTestId("bar-bus").locator("[data-count]")).toHaveText(total);
  await expect(page.getByTestId("congestion-empty")).toBeVisible();
  await expect(page.getByText("Sample, invented data")).toHaveCount(0);

  await page.reload();
  await expect(page.getByTestId("summary-crossings")).toHaveText(total);
});

test("starts empty, and the sample is clearly marked", async ({ page }) => {
  await page.goto("/history");
  await expect(page.getByTestId("history-empty")).toContainText("No sessions yet");
  await addSample(page);
  await expect(page.getByText("Sample, invented data")).toHaveCount(2); // in the list and above it
  await expect(page.getByText("It is not real traffic")).toBeVisible();

  // The gap is shown as a gap, and the quiet minutes as measured.
  await page.getByLabel("Interval").selectOption("1m");
  await expect(page.locator("[data-testid=history-volume] > [data-missing]")).toHaveCount(15);
  await expect(page.locator("[data-testid=history-volume] > div")).toHaveCount(180);
  await page.locator("[data-testid=history-volume] > [data-missing]").first().hover();
  await expect(page.getByTestId("history-volume-detail")).toContainText("nothing was observed");
  await page.locator("[data-testid=history-volume] > div").nth(22).hover();
  await expect(page.getByTestId("history-volume-detail")).toContainText("no vehicle crossed");

  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download CSV" }).click();
  const file = readFileSync(await (await waiting).path(), "utf8")
    .trim()
    .split("\r\n");
  expect(file).toHaveLength(181);
  expect(file.slice(1).every((row) => row.includes("SYNTHETIC SAMPLE"))).toBe(true);
  expect(file[1]).toContain("+05:30,Asia/Colombo");
});

test("filters, time zones and deleting", async ({ page }) => {
  await addSample(page);
  const row = page.getByTestId("session-row");
  const local = await row.innerText();
  await page.getByLabel("Time zone").selectOption("UTC");
  await expect(row).not.toHaveText(local);
  await page.getByLabel("Source").selectOption("camera");
  await expect(page.getByTestId("history-empty")).toContainText("No session matches");
  await page.getByRole("button", { name: "Clear the filters" }).click();
  await expect(row).toHaveCount(1);
  await page.getByLabel("From", { exact: true }).fill("2020-01-02");
  await page.getByLabel("To", { exact: true }).fill("2020-01-01");
  await expect(page.getByText("The first date is after the last one.")).toBeVisible();
  await page.getByLabel("To", { exact: true }).fill("2020-01-03");
  await expect(page.getByTestId("history-empty")).toBeVisible();
  await page.getByRole("button", { name: "Clear the filters" }).click();

  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Keep it" }).click();
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete for good" }).click();
  await expect(page.getByTestId("history-empty")).toContainText("No sessions yet");
});

test("says so when the server keeps no history", async ({ page }) => {
  await page.route("**/api/v1/history/**", (route) =>
    route.fulfill({ status: 503, json: { code: "history_unavailable" } }),
  );
  await page.addInitScript(() => localStorage.setItem("roadlens.workspace", "x"));
  await page.goto("/history");
  await expect(page.getByTestId("history-empty")).toContainText("Saved history is not available");
});

for (const [scheme, width] of [
  ["light", 1440],
  ["dark", 360],
] as const) {
  test(`history has no detectable accessibility problems, ${scheme} ${width}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width, height: 800 });
    await addSample(page);
    await page.getByText("Show as a table").first().click();
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map(({ id, nodes }) => [id, nodes.map((n) => n.html)])).toEqual([]);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBe(0);
    await page.screenshot({ path: `test-results/history-${scheme}-${width}.png`, fullPage: true });
  });
}
