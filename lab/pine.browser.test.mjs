import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { chromium } from "playwright";
import { randomUUID } from "node:crypto";
const url = process.env.UCBS_URL || "http://127.0.0.1:8765";
const b = await chromium.launch(
  existsSync(chromium.executablePath()) ? {} : { channel: "msedge" },
);
const p = await b.newPage({
  viewport: { width: 1440, height: 940 },
  locale: "ru-RU",
  permissions: ["clipboard-read", "clipboard-write"],
});
const key = "QA Pine " + randomUUID();
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
p.on("console", (e) => {
  if (e.type() === "error") errors.push(e.text().slice(0, 200));
});
p.on("dialog", (d) =>
  d.accept(d.message().includes("набора") ? "Контроль" : key),
);
p.setDefaultTimeout(9500);
const click = (text) => p.getByText(text, { exact: true }).first().click();
const nav = (text) => p.locator("nav").getByText(text).click();
const send = async (path, method = "GET") =>
  (
    await p.request.fetch(url + "/api/pine/" + path, {
      method,
      headers: { "X-UCBS": "lab" },
    })
  ).json();
const clip = () => p.evaluate(() => navigator.clipboard.readText());
const code = readFileSync("pine/Momentum.pine", "utf8");
const upload = async (code, name = "momentum.pine") =>
  p
    .locator("input[type=file]")
    .setInputFiles({ name, mimeType: "text/plain", buffer: Buffer.from(code) });
const clean = async () => {
  const x = (await send("scripts")).find((x) => x.title === key);
  if (x) await send("scripts/" + x.id + "/" + x.version, "DELETE");
};
const waitResult = async () =>
  p.locator(".pine-metrics").waitFor({ timeout: 30000 });
try {
  await p.goto(url);
  await nav("Редактор Pine");
  await click("Выполнить");
  await p.locator(".pine-graph canvas").first().waitFor();
  assert.equal(await p.locator(".pine-metrics").count(), 0);
  for (const width of [320, 390, 768, 1024, 1366, 1920]) {
    await p.setViewportSize({ width, height: 820 });
    assert.ok(
      await p.evaluate(() => document.body.scrollWidth <= innerWidth),
      "editor overflow " + width,
    );
  }
  await p.setViewportSize({ width: 1440, height: 940 });
  await upload(code);
  await p.getByText("momentum", { exact: true }).waitFor();
  await click("Скопировать код");
  assert.equal(
    (await clip()).replaceAll("\r\n", "\n"),
    code.replaceAll("\r\n", "\n"),
  );
  await click("Параметры");
  await p.locator(".pine-inputs input[type=number]").fill("30");
  await click("С параметрами");
  assert.equal(
    (await clip()).replaceAll("\r\n", "\n"),
    code.replace("input.int(48,", "input.int(30,").replaceAll("\r\n", "\n"),
  );
  await click("Сохранить набор");
  await p.locator("h1").filter({ hasText: key }).waitFor();
  const item = (await send("scripts")).find((x) => x.title === key);
  assert.equal(item.code, code);
  assert.equal(item.sets["Контроль"].in_0, 30);
  await click("По умолчанию");
  await click("Параметры");
  await p.locator(".cm-content").click();
  await p.keyboard.press("Control+End");
  await p.keyboard.press("Enter");
  await p.keyboard.insertText("// Контроль");
  await p.keyboard.press("Control+s");
  await p.locator("h1 small").getByText("v2").waitFor();
  assert.equal((await send("scripts/" + item.id + "/1")).code, code);
  await p.locator(".cm-content").click();
  await p.keyboard.press("Control+Enter");
  await waitResult();
  await click("Сделки");
  assert.ok((await p.locator(".pine-table tbody tr").count()) > 0);
  await nav("Симулятор");
  await p.locator('button[aria-label="Стратегия"]').click();
  await p.locator(".popup button").filter({ hasText: key }).click();
  await p.locator("#capital").fill("250");
  await p.locator("#size").fill("30");
  await click("Запустить симуляцию");
  await waitResult();
  assert.match(await p.locator(".pine-result").innerText(), /250,00/);
  await nav("История");
  await p.locator(".pine-log summary").click();
  assert.equal(await p.locator(".pine-log tbody tr").count(), 2);
  await nav("Стратегии");
  await click("Мои стратегии");
  const card = p.locator(".pine-card").filter({ hasText: key });
  await card.getByTitle("Удалить копию").click();
  await card.waitFor({ state: "detached" });
  await nav("Редактор Pine");
  await upload(
    '//@version=6\nindicator("bad")\nplot(request.security("BTC","240",close))',
    "bad.txt",
  );
  await click("Выполнить");
  assert.match(
    await p.locator(".pine-error").innerText(),
    /Строка 3.*request.security/,
  );
  await upload(
    '//@version=6\nindicator("bad")\nplot(missingVariable)',
    "bad2.txt",
  );
  await click("Выполнить");
  assert.match(
    await p.locator(".pine-error").innerText(),
    /Строка 3.*missingVariable/,
  );
  await nav("Стратегии");
  await p
    .locator(".pine-card")
    .filter({ hasText: "UCBS Lite" })
    .getByText("Протестировать")
    .click();
  await click("Остановить");
  await p.locator(".pine-empty").getByText("График Pine").waitFor();
  await click("Протестировать");
  await waitResult();
  assert.match(await p.locator(".pine-metrics").innerText(), /99,8564/);
  await click("Сделки");
  assert.equal(await p.locator(".pine-table tbody tr").count(), 12);
  assert.deepEqual(errors, []);
  console.log(
    "Chromium · импорт, код, набор, версии SQLite, Ctrl+S/Enter, симулятор, история, удаление, диагностика, остановка, 12 сделок Lite.",
  );
} catch (e) {
  console.log(
    "Ошибки",
    errors,
    (await p.locator("body").innerText()).slice(-560),
  );
  throw e;
} finally {
  await clean().finally(() => b.close());
}
