import { test, expect } from "@playwright/test";
test("live model comparison and SQL drafting", async ({page})=>{
  test.skip(process.env.VERITY_TEST_RUNNING !== "qwen","Requires native Qwen launcher")
  await page.goto("/")
  await page.getByRole("button",{name:"Evaluation lab"}).click()
  await expect(page.getByText("Phase 12 planning comparison")).toBeVisible()
  await expect(page.getByText("Paired model comparison")).toBeVisible()
  await page.screenshot({path:"../.tools/paired.png",fullPage:true})
  await page.getByRole("button",{name:"New query"}).click()
  for(const mode of ["full","hybrid","planned"]){
    await page.getByLabel("Schema context").selectOption(mode)
    await page.getByLabel("Question",{exact:true}).fill("How many completed orders used SAVE5?")
    await page.getByRole("button",{name:"Draft SQL"}).click()
    await expect(page.getByText("No issues detected")).toBeVisible({timeout:45000})
    await expect(page.locator("textarea")).toHaveValue(/SELECT/i)
    await page.getByRole("button",{name:"Run SQL"}).click()
    await expect(page.locator("tbody tr")).toHaveCount(1)
    await page.getByRole("button",{name:"Reset"}).click()
  }
})
test("overview, queries and inspector", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1360, height: 910 });
  await page.goto("/");
  await expect(page.getByText(/Live database/)).toBeVisible();
  await expect(
    page.locator(".trend path.recharts-area-curve").first(),
  ).toBeVisible();
  await page.screenshot({ path: "../.tools/overview.png", fullPage: true });
  await page.getByLabel("Reporting period").selectOption("H1 2025");
  await expect(page.getByText(/Live database/)).toBeVisible();
  await page.getByText("Show monthly gross revenue in 2025").click();
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Run SQL");
  await expect(page.locator("tbody tr")).toHaveCount(12);
  await click("Chart");
  await expect(page.locator(".recharts-bar").first()).toBeVisible();
  await click("Verification");
  await click("Load double-counting example");
  await click("Run SQL");
  await expect(page.getByText("FANOUT")).toBeVisible();
  await click("Query history");
  await expect(
    page.getByText("Show monthly gross revenue in 2025"),
  ).toBeVisible();
  await click("Schema explorer");
  await expect(page.locator(".react-flow__node")).toHaveCount(15);
  await page.getByLabel("Table", { exact: true }).selectOption("payments");
  await expect(
    page.locator(".schema .line").filter({ hasText: "method" }),
  ).toContainText("TEXT");
  await click("Knowledge base");
  await expect(
    page.getByText("net_revenue".replace("_", " "), { exact: true }).first(),
  ).toBeVisible();
  await click("Evaluation lab");
  await expect(page.getByText(/12 \/ 12 flaws detected/)).toBeVisible();
  if (process.env.VERITY_TEST_RUNNING === "docker") {
    await expect(page.getByRole("row").filter({hasText:"Reference SQL"})).toContainText("104 / 104");
  }
  await click("New query");
  await page.getByRole("checkbox").check();
  await page
    .getByLabel("Question", { exact: true })
    .fill("Revenue in January 2025");
  await click("Resolve");
  await expect(page.getByText(/Do you mean gross/)).toBeVisible();
  await page.getByLabel("Question", { exact: true }).fill("Net");
  await click("Resolve");
  await expect(page.getByLabel("Business question")).toHaveValue(
    /net revenue in January 2025/i,
  );
  expect(errors).toEqual([]);
});
test("mobile layout", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText(/Live database/)).toBeVisible();
  await page.screenshot({ path: "../.tools/mobile.png", fullPage: true });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByText("AI workspace", { exact: true }).first().click();
  await expect(page.locator("textarea")).toBeVisible();
});
