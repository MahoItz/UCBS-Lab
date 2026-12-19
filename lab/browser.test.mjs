// Read-only interaction test against a running Lab with a saved control calculation.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { existsSync } from "node:fs";
const options = process.env.UCBS_CHROME
  ? { executablePath: process.env.UCBS_CHROME }
  : existsSync(chromium.executablePath())
    ? {}
    : { channel: "msedge" };
const browser = await chromium.launch(options);
try {
  const p = await browser.newPage({
    viewport: { width: 1920, height: 1080 },
    locale: "ru-RU",
  });
  p.setDefaultTimeout(5000);
  const errors = [];
  p.on("pageerror", (err) => errors.push(err.message));
  p.on("console", (e) => {
    if (e.type() === "error") errors.push(e.text());
  });
  const click = (label) => p.getByText(label, { exact: true }).first().click();
  const nav = (label) => p.locator("nav").getByText(label).click();
  await p.goto(process.env.UCBS_URL || "http://127.0.0.1:8765");
  await p.locator(".stats").waitFor();
  await nav("История");
  const row = p
    .locator("tbody tr")
    .filter({ hasText: "Momentum 48" })
    .filter({ hasText: "107,05" })
    .last();
  await row.locator(".link").click();
  await p.locator(".trades tbody tr").first().waitFor();
  assert.match(await p.locator(".stats").innerText(), /12,07%/);
  await p.locator(".trades tbody tr").first().click();
  await p.locator(".selection").waitFor();
  assert.ok(await p.locator(".explain").isVisible());
  await click("Капитал");
  await p.locator(".legend input").uncheck();
  await click("По месяцам");
  await click("%");
  await click("Просадка");
  await click("Цена");
  await p.locator('[aria-label="На весь экран"]').click();
  await p.keyboard.press("Escape");
  await p.locator('[aria-label="Результат"]').selectOption("win");
  await p.locator('[aria-label="Поиск по монете"]').fill("SOL");
  assert.equal(await p.locator(".trades tbody tr").count(), 10);
  const download = p.waitForEvent("download");
  await click("CSV");
  assert.match((await download).suggestedFilename(), /\.csv$/);
  await click("Сбросить");
  await p.locator('[aria-label="Монеты"]').click();
  await p.locator(".popup input").fill("xrp");
  await click("XRP/USDT");
  await click("Готово");
  await p.locator('button[aria-label="Период"]').click();
  await click("7 дней");
  await nav("Стратегии");
  assert.equal(await p.locator("article").count(), 28);
  await click("Исследования UCBS");
  assert.equal(await p.locator("article").count(), 14);
  const card = p.locator("article").filter({ hasText: "V04 · Momentum" });
  await card.getByText("Применить параметры исследования").click();
  assert.equal(await p.locator("#size").inputValue(), "0.5");
  const mode = p.getByLabel("Единица входа");
  assert.equal(await mode.inputValue(), "2");
  await mode.selectOption("1");
  await p.locator("#size").fill("10");
  await click("Применить параметры исследования");
  assert.equal(await mode.inputValue(), "2");
  assert.equal(await p.locator("#size").inputValue(), "0.5");
  await nav("Наблюдение");
  await p.locator(".watch article").first().waitFor({ timeout: 30000 });
  assert.equal(await p.locator(".watch article").count(), 5);
  assert.equal(await p.locator(".watch-chart svg").count(), 5);
  await p
    .locator(".watch article")
    .filter({ hasText: "V08" })
    .getByRole("button")
    .click();
  assert.equal(await mode.inputValue(), "0");
  assert.equal(await p.locator("#size").inputValue(), "25");
  await click("Сбросить");
  await nav("Сравнение");
  await click("Сравнить плечи");
  assert.equal(await p.locator(".variant").count(), 5);
  for (const width of [1920, 1366, 1024, 768, 390, 320]) {
    await p.setViewportSize({ width, height: 800 });
    for (const name of [
      "История",
      "Стратегии",
      "Сравнение",
      "Наблюдение",
      "Симулятор",
    ]) {
      await nav(name);
      assert.ok(
        await p.evaluate(() => document.body.scrollWidth <= innerWidth),
        name + " " + width,
      );
    }
  }
  assert.deepEqual(errors, []);
  console.log(
    "Проверено в Chromium · 5 страниц, 6 ширин, графики, сделки, фильтры, CSV.",
  );
} finally {
  await browser.close();
}
