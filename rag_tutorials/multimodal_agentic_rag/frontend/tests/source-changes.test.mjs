import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright-core";
import { createServer } from "vite";

test("a late answer cannot restore a removed source or its citation", async (t) => {
  const server = await createServer({ server: { host: "127.0.0.1", port: 0 } });
  t.after(() => server.close());
  await server.listen();
  const browser = await chromium.launch({ executablePath: process.env.CHROME });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);

  const source = { id: "a", title: "Atlas", modality: "text", chunks: 1 };
  const space = { sources: [source], points: [] };
  let release;
  const reply = new Promise((resolve) => { release = resolve; });
  await page.route("**/space", (route) => route.fulfill({ json: space }));
  await page.route("**/sources/a", (route) =>
    route.fulfill({ json: { space: { sources: [], points: [] } } }));
  await page.route("**/ask", async (route) => {
    await reply;
    await route.fulfill({ json: {
      space, answer: "Old answer", trace: [], query_point: null,
      matches: [{ ...source, source_id: source.id, text: "Old evidence", score: 1 }],
    } });
  });

  await page.goto(server.resolvedUrls.local[0]);
  const remove = page.getByRole("button", { name: "Remove Atlas" });
  await remove.waitFor();
  const started = page.waitForRequest("**/ask");
  await page.getByRole("button", { name: "Ask question" }).click();
  await started;
  page.once("dialog", (dialog) => dialog.accept());
  await remove.click();
  await page.getByText("Atlas removed.").waitFor();
  release();
  await page.locator(".qa-panel button:enabled").waitFor();

  assert.equal(await remove.count(), 0);
  assert.equal(await page.locator(".citation-row").count(), 0);
  assert.equal(await page.getByText("Old answer").count(), 0);
});
