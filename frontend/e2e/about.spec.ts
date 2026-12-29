import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const PAGES = ["/", "/video", "/history", "/about"];

test("every page offers the source code and the licences", async ({ page, request }) => {
  for (const address of PAGES) {
    await page.goto(address);
    const source = page.getByTestId("source");
    await expect(source).toBeVisible();
    expect(await source.getAttribute("href")).toMatch(/^https:\/\/github\.com\//);
  }
  expect(await (await request.get("/LICENSE.txt")).text()).toContain("AFFERO");
  expect(await (await request.get("/third-party.txt")).text()).toContain("react");
});

test("the about page states the model's real limits", async ({ page }) => {
  await page.goto("/about");
  await expect(page.getByTestId("classes")).toHaveText("bicycle, car, motorcycle, bus, truck");
  await expect(page.getByText(/does not know three-wheelers or vans/)).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations).toEqual([]);
});

test("a visitor without a camera can analyse the sample video", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/video");
  await page.getByRole("button", { name: "Use the sample video" }).click();
  await expect(page.getByTestId("status")).toHaveText("Draw a counting line first");
  await page.getByRole("button", { name: "Draw counting line" }).click();
  const editor = page.getByTestId("line-editor");
  await editor.scrollIntoViewIfNeeded();
  const box = (await editor.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.25, box.y + box.height * 0.75);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.75);
  await page.mouse.move(box.x + box.width * 0.72, box.y + box.height * 0.75);
  await page.mouse.up();
  await page.getByRole("button", { name: "Save line" }).click();
  await page.getByRole("button", { name: "Analyse" }).click();
  await expect(page.getByTestId("status")).toHaveText("Finished", { timeout: 90_000 });
  await expect(page.getByTestId("total")).not.toHaveText("0");
});
