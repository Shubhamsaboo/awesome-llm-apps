import assert from "node:assert/strict";
import { build } from "esbuild";
import { chromium } from "playwright";

const bundle = await build({
  stdin: {
    contents: `
      import { createRoot } from "react-dom/client";
      import { ChartRenderer } from "./src/components/dashboard/charts/chart-renderer";

      const data = [{ day: "Mon", Revenue: 2 }, { day: "Tue", Revenue: 5 }];
      const spec = { type: "line", title: "Sales", x: "day", y: "Revenue" };
      createRoot(document.getElementById("app")).render(<ChartRenderer spec={spec} data={data} />);
    `,
    resolveDir: process.cwd(),
    loader: "tsx",
  },
  bundle: true,
  write: false,
  jsx: "automatic",
  tsconfig: "tsconfig.json",
});

const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
  chromiumSandbox: true,
});
try {
  const page = await browser.newPage({ offline: true });
  await page.setContent('<main id="app"></main>');
  // Supply the chart size and theme color normally provided by the app CSS.
  await page.addStyleTag({
    content: "[data-chart] { width: 480px; height: 250px; --chart-1: #123456; }",
  });
  await page.addScriptTag({ content: bundle.outputFiles[0].text });

  const line = page.locator("path.recharts-line-curve");
  await line.waitFor({ state: "attached", timeout: 5000 });
  assert.equal(await page.locator(".recharts-legend-wrapper").innerText(), "Revenue");
  const stroke = await line.evaluate((el) => getComputedStyle(el).stroke);
  assert.equal(stroke, "rgb(18, 52, 86)");
} finally {
  await browser.close();
}
