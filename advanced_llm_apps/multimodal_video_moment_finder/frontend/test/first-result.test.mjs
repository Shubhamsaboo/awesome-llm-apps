import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { build } from "esbuild";
import { chromium } from "playwright";

test("the first result plays when the default video has already loaded", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "moment-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const clip = join(dir, "clip.webm");
  execFileSync("ffmpeg", [
    "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=128x96:rate=10:duration=10",
    "-c:v", "libvpx", "-g", "10", clip,
  ]);

  const bundle = await build({
    stdin: {
      contents: `import { createRoot } from "react-dom/client";
        import Home from "./app/page.tsx";
        createRoot(document.body).render(<Home />);`,
      resolveDir: process.cwd(), loader: "tsx",
    },
    bundle: true, write: false, jsx: "automatic",
    define: { "process.env.NEXT_PUBLIC_API_URL": '"data:"' },
  });

  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, chromiumSandbox: true });
  t.after(() => browser.close());
  const page = await browser.newPage({ offline: true });
  page.setDefaultTimeout(4000);
  // Use data URLs so Chromium can seek in the clip without a media server.
  await page.evaluate((base64) => {
    const video = {
      video_id: "one", filename: "clip.webm", duration: 10, total_frames: 10,
      video_url: "video/webm;base64," + base64,
    };
    const hit = {
      video_id: "one", video_filename: "clip.webm", frame_num: 5, timestamp: 5,
      time_formatted: "0:05", score: 1, frame_url: "image/svg+xml,<svg/>",
    };
    window.fetch = async (url) => {
      if (url.endsWith("/videos")) return Response.json({ videos: [video] });
      if (url.endsWith("/find-moment-text")) return Response.json({ moments: [hit] });
      throw new Error("Unexpected request: " + url);
    };
  }, readFileSync(clip, "base64"));
  await page.addScriptTag({ content: bundle.outputFiles[0].text });

  await page.waitForFunction(() => document.querySelector("video")?.readyState >= 2);
  await page.getByText("Text Search").click();
  await page.getByRole("textbox").fill("moving shapes");
  await page.getByRole("button", { name: "Find", exact: true }).click();
  await page.getByRole("button", { name: /0:05/ }).click();
  await page.waitForFunction(() => {
    const player = document.querySelector("video");
    return !player.paused && player.currentTime >= 5 && player.currentTime < 6;
  }, null, { timeout: 2000 });
});
