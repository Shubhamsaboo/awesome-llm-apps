import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { build } from "esbuild";
import { chromium } from "playwright";

async function search(t) {
  const dir = mkdtempSync(join(tmpdir(), "moment-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const videos = [128, 160].map((width, i) => {
    const filename = i + ".webm";
    const path = join(dir, filename);
    execFileSync("ffmpeg", [
      "-loglevel", "error", "-f", "lavfi", "-i", `testsrc2=size=${width}x96:rate=10:duration=10`,
      "-c:v", "libvpx", "-g", "10", path,
    ]);
    return {
      video_id: String(i), filename, duration: 10, total_frames: 10,
      video_url: "video/webm;base64," + readFileSync(path, "base64"),
    };
  });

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
  await page.evaluate((videos) => {
    const moments = [5, 2].map((timestamp, i) => ({
      video_id: videos[i].video_id, video_filename: videos[i].filename, timestamp,
      frame_num: timestamp, time_formatted: "0:0" + timestamp, score: 1, frame_url: "image/svg+xml,<svg/>",
    }));
    window.fetch = async (url) => {
      if (url.endsWith("/videos")) return Response.json({ videos });
      if (url.endsWith("/find-moment-text")) return Response.json({ moments });
      throw new Error("Unexpected request: " + url);
    };
  }, videos);
  await page.addScriptTag({ content: bundle.outputFiles[0].text });
  await page.waitForFunction(() => document.querySelector("video")?.readyState >= 2);
  await page.getByText("Text Search").click();
  await page.getByRole("textbox").fill("moving shapes");
  await page.getByRole("button", { name: "Find", exact: true }).click();
  await page.getByRole("button", { name: /0:05/ }).waitFor();
  return page;
}

test("the first hit plays in the already loaded default video", async (t) => {
  const page = await search(t);
  await page.getByRole("button", { name: /0:05/ }).click();
  await page.waitForFunction(() => {
    const video = document.querySelector("video");
    return !video.paused && video.currentTime >= 5 && video.currentTime < 6;
  });
});

test("a rapid switch keeps the second video at its own hit", async (t) => {
  const page = await search(t);
  // Control the old 100 ms timer independently of Chromium's media loading.
  await page.clock.install({ time: new Date(0) });
  await page.clock.pauseAt(new Date(1000));
  await page.getByRole("button", { name: /0:05/ }).evaluate(button => button.click());
  await page.clock.runFor(35);
  await page.getByRole("button", { name: /0:02/ }).evaluate(button => button.click());
  await page.waitForFunction(() => {
    const video = document.querySelector("video");
    return video.videoWidth === 160 && !video.paused && video.currentTime >= 2 && video.currentTime < 3;
  });
  await page.clock.runFor(100);
  const time = await page.locator("video").evaluate(video => video.currentTime);
  assert.equal(Math.floor(time), 2);
});
