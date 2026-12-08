import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { mkdtemp, readFile, rm, stat, symlink } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, it, beforeEach, afterEach } from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

import { getAutoCapture, setAutoCapture } from "../src/mcp/prefs.mjs";
import { assessPrVisualChange } from "../src/mcp/pr-heuristics.mjs";
import { startCapture } from "../src/helpers/cdp-recorder.mjs";

const execFileAsync = promisify(execFile);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..");
const CLI_PATH = path.join(REPO_ROOT, "src", "cli", "index.mjs");
const MCP_SERVER_PATH = path.join(REPO_ROOT, "src", "mcp", "server.mjs");

const EXPECTED_TOOLS = [
  "capture_doctor",
  "capture_schema",
  "capture_list_sources",
  "capture_screenshot",
  "capture_annotate",
  "capture_record",
  "capture_encode_cdp",
  "capture_inspect_video",
  "capture_validate_screenplay",
  "capture_render_demo",
  "capture_render_frame",
  "capture_stitch_comparison",
  "capture_assess_pr",
  "capture_get_auto_capture",
  "capture_set_auto_capture",
];

describe("prefs.mjs", () => {
  let tmpDir;
  let prevEnv;

  beforeEach(async () => {
    tmpDir = await mkdtemp(path.join(os.tmpdir(), "open-capture-prefs-"));
    prevEnv = process.env.OPEN_CAPTURE_CONFIG_DIR;
    process.env.OPEN_CAPTURE_CONFIG_DIR = tmpDir;
  });

  afterEach(async () => {
    if (prevEnv === undefined) {
      delete process.env.OPEN_CAPTURE_CONFIG_DIR;
    } else {
      process.env.OPEN_CAPTURE_CONFIG_DIR = prevEnv;
    }
    await rm(tmpDir, { recursive: true, force: true });
  });

  it("returns null mode when preferences file does not exist", () => {
    const state = getAutoCapture();
    assert.equal(state.auto_capture, null);
    assert.equal(typeof state.label, "string");
    assert.equal(state.config_path, path.join(tmpDir, "preferences.json"));
  });

  it("persists ask, always, never, and resets with null atomically", async () => {
    for (const mode of ["ask", "always", "never"]) {
      const updated = setAutoCapture(mode);
      assert.equal(updated.auto_capture, mode);
      assert.equal(getAutoCapture().auto_capture, mode);

      const raw = JSON.parse(await readFile(updated.config_path, "utf8"));
      assert.equal(raw.auto_capture, mode);
    }

    const reset = setAutoCapture(null);
    assert.equal(reset.auto_capture, null);
    assert.equal(getAutoCapture().auto_capture, null);
  });

  it("rejects invalid auto_capture modes", () => {
    assert.throws(() => setAutoCapture("sometimes"), /Invalid auto_capture mode/);
    assert.throws(() => setAutoCapture(123), /Invalid auto_capture mode/);
  });
});

describe("pr-heuristics.mjs", () => {
  it("classifies UI source files as visual and ignores tests/stories/fixtures/build", () => {
    const res = assessPrVisualChange({
      title: "Update button spacing",
      changedFiles: [
        "src/components/ActionButton.tsx",
        "src/components/ActionButton.test.tsx",
        "src/components/ActionButton.stories.tsx",
        "fixtures/demo.tsx",
        "dist/bundle.css",
        "node_modules/pkg/index.jsx",
      ],
    });
    assert.equal(res.eligibility, "visual");
    assert.deepEqual(res.matched_files, ["src/components/ActionButton.tsx"]);
    assert.equal(res.has_existing_media, false);
    assert.ok(res.confidence >= 0.75);
  });

  it("supports iOS Swift, Android Kotlin/XML, Flutter Dart, and XAML UI paths", () => {
    const res = assessPrVisualChange({
      changedFiles: [
        "ios/SettingsView.swift",
        "android/app/src/main/res/layout/activity_main.xml",
        "android/ui/ProfileScreen.kt",
        "lib/pages/home_screen.dart",
        "desktop/MainWindow.xaml",
      ],
    });
    assert.equal(res.eligibility, "visual");
    assert.equal(res.matched_files.length, 5);
    assert.equal(res.suggested_format, "video");
  });

  it("excludes test-only and backend-only diffs", () => {
    const res = assessPrVisualChange({
      title: "Optimize SQL query planner",
      body: "Improves join ordering for large tables.",
      changedFiles: [
        "src/db/planner.ts",
        "src/components/Card.spec.tsx",
        "__mocks__/Modal.jsx",
        "generated/icons.css",
      ],
    });
    assert.equal(res.eligibility, "non_visual");
    assert.equal(res.suggested_format, "none");
    assert.deepEqual(res.matched_files, []);
  });

  it("honors explicit negation override even when UI files are present", () => {
    const res = assessPrVisualChange({
      title: "Refactor props in Sidebar",
      body: "Internal cleanup. No user-visible changes.",
      changedFiles: ["src/Sidebar.tsx"],
    });
    assert.equal(res.eligibility, "non_visual");
    assert.equal(res.suggested_format, "none");
  });

  it("detects existing Markdown images, HTML video/img tags, and GitHub asset URLs", () => {
    assert.equal(
      assessPrVisualChange({
        title: "Update modal animation",
        body: "Demo:\n![preview](https://example.com/demo.png)",
        changedFiles: ["src/Modal.tsx"],
      }).has_existing_media,
      true
    );

    assert.equal(
      assessPrVisualChange({
        title: "Fix tooltip",
        body: "See https://github.com/user-attachments/assets/abc-123-def",
        changedFiles: ["src/Tooltip.tsx"],
      }).has_existing_media,
      true
    );

    assert.equal(
      assessPrVisualChange({
        title: "Fix hover",
        body: '<video src="demo.webm"></video>',
        changedFiles: ["src/Hover.css"],
      }).has_existing_media,
      true
    );
  });

  it("suggests screenshot for pure CSS styling and video for animated/interactive UI", () => {
    const cssOnly = assessPrVisualChange({
      title: "Tweak typography color",
      changedFiles: ["src/styles/typography.css"],
    });
    assert.equal(cssOnly.eligibility, "visual");
    assert.equal(cssOnly.suggested_format, "screenshot");

    const animated = assessPrVisualChange({
      title: "Add slide-in drawer animation",
      changedFiles: ["src/Drawer.css"],
    });
    assert.equal(animated.eligibility, "visual");
    assert.equal(animated.suggested_format, "video");
  });

  it("extracts changed files from diffText when changedFiles is omitted", () => {
    const res = assessPrVisualChange({
      diffText: [
        "diff --git a/src/Banner.svelte b/src/Banner.svelte",
        "+++ b/src/Banner.svelte",
        "+<button onClick={toggle}>Open</button>",
      ].join("\n"),
    });
    assert.equal(res.eligibility, "visual");
    assert.deepEqual(res.matched_files, ["src/Banner.svelte"]);
    assert.equal(res.suggested_format, "video");
  });

  it("matches .html/.htm/.astro UI files, plural UI keywords, and ignores HTML comments or backticked media", () => {
    const htmlCommit = assessPrVisualChange({
      title: "feat(excaliflow): simplify canvas surfaces and dark themes",
      body: "<!-- ![placeholder](https://example.com/template.png) -->\nUpdated `<video>` docs only.",
      changedFiles: [
        "advanced_llm_apps/excaliflow/index.html",
        "tests/fixtures/report.html",
      ],
    });
    assert.equal(htmlCommit.eligibility, "visual");
    assert.deepEqual(htmlCommit.matched_files, ["advanced_llm_apps/excaliflow/index.html"]);
    assert.equal(htmlCommit.has_existing_media, false);

    const pluralOnly = assessPrVisualChange({
      title: "Polish dialogs, buttons, and themes across screens",
      changedFiles: ["src/app.ts"],
    });
    assert.equal(pluralOnly.eligibility, "visual");
    assert.equal(pluralOnly.suggested_format, "video");
  });
});

describe("cdp-recorder.mjs", () => {
  let tmpDir;

  beforeEach(async () => {
    tmpDir = await mkdtemp(path.join(os.tmpdir(), "open-capture-cdp-"));
  });

  afterEach(async () => {
    await rm(tmpDir, { recursive: true, force: true });
  });

  it("records screencast PNG frames, trusted pointer events, safe keyboard metadata, and cleans up in finally", async () => {
    const cdpCalls = [];
    const cdpListeners = new Map();
    let detached = false;

    const mockCdp = {
      on(event, fn) {
        cdpListeners.set(event, fn);
      },
      off(event) {
        cdpListeners.delete(event);
      },
      async send(method, params) {
        cdpCalls.push({ method, params });
        return {};
      },
      async detach() {
        detached = true;
      },
    };

    // Minimal simulated browser globals to execute the injected install & cleanup script
    const listeners = new Map();
    const appendedStyles = [];
    const fakeHead = {
      appendChild(el) {
        el.parentNode = {
          removeChild(child) {
            const idx = appendedStyles.indexOf(child);
            if (idx !== -1) appendedStyles.splice(idx, 1);
          },
        };
        appendedStyles.push(el);
      },
    };
    const fakeWindow = {
      innerWidth: 1280,
      innerHeight: 720,
      devicePixelRatio: 2,
      addEventListener(type, fn) {
        listeners.set(type, fn);
      },
      removeEventListener(type) {
        listeners.delete(type);
      },
    };
    const fakeDocument = {
      head: fakeHead,
      createElement(tag) {
        return {
          tagName: tag.toUpperCase(),
          attrs: {},
          setAttribute(k, v) {
            this.attrs[k] = v;
          },
          textContent: "",
        };
      },
    };

    const runInFakeDom = (fn, arg) => {
      const prevWin = globalThis.window;
      const prevDoc = globalThis.document;
      globalThis.window = fakeWindow;
      globalThis.document = fakeDocument;
      try {
        return fn(arg);
      } finally {
        if (prevWin === undefined) delete globalThis.window;
        else globalThis.window = prevWin;
        if (prevDoc === undefined) delete globalThis.document;
        else globalThis.document = prevDoc;
      }
    };

    const mockPage = {
      context: () => ({
        newCDPSession: async () => mockCdp,
      }),
      exposeFunction: async (name, fn) => {
        fakeWindow[name] = fn;
      },
      addInitScript: async () => {},
      evaluate: async (fn, arg) => runInFakeDom(fn, arg),
    };

    const captureDir = path.join(tmpDir, "session-1");
    const session = await startCapture(mockPage, captureDir, { hideCursor: true });

    // Cursor style injected
    assert.equal(appendedStyles.length, 1);
    assert.match(appendedStyles[0].textContent, /cursor:\s*none/i);
    assert.equal(cdpCalls[0].method, "Page.startScreencast");
    assert.deepEqual(cdpCalls[0].params, {
      format: "png",
      maxWidth: 3200,
      maxHeight: 2000,
      everyNthFrame: 1,
    });

    // Simulate 2 screencast frames
    const fakePngBase64 = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).toString(
      "base64"
    );
    const onFrame = cdpListeners.get("Page.screencastFrame");
    assert.equal(typeof onFrame, "function");
    onFrame({
      sessionId: 101,
      data: fakePngBase64,
      metadata: { timestamp: 1700000000.1, deviceWidth: 1280, deviceHeight: 720, pageScaleFactor: 1 },
    });
    onFrame({
      sessionId: 102,
      data: fakePngBase64,
      metadata: { timestamp: 1700000000.5, deviceWidth: 1280, deviceHeight: 720, pageScaleFactor: 1 },
    });

    // Simulate trusted click, untrusted click (must be ignored), shortcut, and password + text typing
    const clickListener = listeners.get("click");
    const keyListener = listeners.get("keydown");
    runInFakeDom(() => {
      clickListener({ isTrusted: false, type: "click", timeStamp: 10, clientX: 1, clientY: 2, button: 0, buttons: 0 });
      clickListener({ isTrusted: true, type: "click", timeStamp: 100, clientX: 420, clientY: 210, button: 0, buttons: 1 });
      keyListener({ isTrusted: true, key: "k", metaKey: true, ctrlKey: false, altKey: false, shiftKey: false, timeStamp: 200, target: { tagName: "BODY" } });
      // Password typing: raw secret must NEVER appear in manifest
      const pwInput = { tagName: "INPUT", type: "password", autocomplete: "current-password" };
      for (const ch of "s3cr3t!") {
        keyListener({ isTrusted: true, key: ch, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, timeStamp: 300, target: pwInput });
      }
    });

    const result = await session.stop("Login flow", "passed");

    assert.equal(result.frameCount, 2);
    assert.equal(detached, true);
    assert.equal(appendedStyles.length, 0, "Cursor-hiding style must be removed on stop");
    assert.equal(listeners.size, 0, "DOM listeners must be removed on stop");

    // Verify ack calls
    const ackCalls = cdpCalls.filter((c) => c.method === "Page.screencastFrameAck");
    assert.equal(ackCalls.length, 2);

    // Verify files on disk
    const frame0Stat = await stat(path.join(captureDir, "frame-000000.png"));
    assert.ok(frame0Stat.size > 0);
    const manifestRaw = await readFile(result.manifestPath, "utf8");
    assert.ok(!manifestRaw.includes("s3cr3t"), "Password characters must NEVER be persisted");

    const manifest = JSON.parse(manifestRaw);
    assert.equal(manifest.task, "Login flow");
    assert.equal(manifest.outcome, "passed");
    assert.equal(manifest.frames.length, 2);
    assert.equal(manifest.firstFrameEpochSeconds, 1700000000.1);

    const clickEv = manifest.events.find((e) => e.type === "click");
    assert.ok(clickEv);
    assert.equal(clickEv.x, 420);
    assert.equal(clickEv.y, 210);

    const shortcutEv = manifest.events.find((e) => e.type === "shortcut");
    assert.ok(shortcutEv);
    assert.equal(shortcutEv.key, "K");
    assert.deepEqual(shortcutEv.modifiers, ["CMD"]);

    const typingEv = manifest.events.find((e) => e.type === "typing");
    assert.ok(typingEv);
    assert.deepEqual(typingEv.display, { mode: "protected" });
  });
});

describe("CLI (src/cli/index.mjs)", () => {
  let tmpDir;

  beforeEach(async () => {
    tmpDir = await mkdtemp(path.join(os.tmpdir(), "open-capture-cli-"));
  });

  afterEach(async () => {
    await rm(tmpDir, { recursive: true, force: true });
  });

  it("executes schema, doctor, assess-pr, and prefs with --json", async () => {
    const env = { ...process.env, OPEN_CAPTURE_CONFIG_DIR: tmpDir };

    const { stdout: schemaOut } = await execFileAsync(process.execPath, [CLI_PATH, "schema", "--json"], { env });
    const schema = JSON.parse(schemaOut);
    assert.equal(schema.title, "Screenplay");
    assert.ok(schema.properties.edit);

    const { stdout: docOut } = await execFileAsync(process.execPath, [CLI_PATH, "doctor", "--json"], { env });
    const doc = JSON.parse(docOut);
    assert.equal(doc.ffmpeg.available, true);
    assert.equal(doc.ffprobe.available, true);
    assert.equal(doc.ok, true);
    assert.equal(doc.ready, true);

    const { stdout: prOut } = await execFileAsync(
      process.execPath,
      [
        CLI_PATH,
        "assess-pr",
        "--title",
        "Animate command palette dialog",
        "--files",
        "src/Palette.tsx,src/Palette.test.tsx",
        "--json",
      ],
      { env }
    );
    const pr = JSON.parse(prOut);
    assert.equal(pr.eligibility, "visual");
    assert.equal(pr.suggested_format, "video");
    assert.deepEqual(pr.matched_files, ["src/Palette.tsx"]);

    const { stdout: get1 } = await execFileAsync(process.execPath, [CLI_PATH, "prefs", "get", "--json"], { env });
    assert.equal(JSON.parse(get1).auto_capture, null);

    const { stdout: set1 } = await execFileAsync(process.execPath, [CLI_PATH, "prefs", "set", "always", "--json"], {
      env,
    });
    assert.equal(JSON.parse(set1).auto_capture, "always");

    const { stdout: get2 } = await execFileAsync(process.execPath, [CLI_PATH, "prefs", "get", "--json"], { env });
    assert.equal(JSON.parse(get2).auto_capture, "always");
  });

  it("executes CLI and MCP server cleanly when invoked through a symlinked path", async () => {
    const env = { ...process.env, OPEN_CAPTURE_CONFIG_DIR: tmpDir };
    const linkRoot = path.join(tmpDir, "linked-plugin");
    await symlink(REPO_ROOT, linkRoot);

    const linkedCli = path.join(linkRoot, "src", "cli", "index.mjs");
    const linkedMcp = path.join(linkRoot, "src", "mcp", "server.mjs");

    const { stdout: docOut } = await execFileAsync(process.execPath, [linkedCli, "doctor", "--json"], {
      env,
      cwd: os.tmpdir(),
    });
    const doc = JSON.parse(docOut);
    assert.equal(doc.ok, true);
    assert.equal(doc.ready, true);

    const client = createMcpClient([linkedMcp], env);
    try {
      client.send({ jsonrpc: "2.0", id: 1, method: "ping" });
      const res = await client.nextResponse();
      assert.equal(res.id, 1);
      assert.deepEqual(res.result, {});
    } finally {
      await client.close();
    }
  });
});

function createMcpClient(cmdArgs, env) {
  const child = spawn(process.execPath, cmdArgs, {
    env,
    stdio: ["pipe", "pipe", "pipe"],
  });

  let stdoutBuf = "";
  let stderrBuf = "";
  const waiters = [];
  const queue = [];

  child.stderr.on("data", (chunk) => {
    stderrBuf += chunk.toString("utf8");
  });

  child.stdout.on("data", (chunk) => {
    stdoutBuf += chunk.toString("utf8");
    while (true) {
      const nl = stdoutBuf.indexOf("\n");
      if (nl === -1) break;
      const line = stdoutBuf.slice(0, nl).trim();
      stdoutBuf = stdoutBuf.slice(nl + 1);
      if (!line) continue;
      const msg = JSON.parse(line);
      if (waiters.length > 0) {
        waiters.shift().resolve(msg);
      } else {
        queue.push(msg);
      }
    }
  });

  function send(msg) {
    child.stdin.write(`${JSON.stringify(msg)}\n`);
  }

  function nextResponse(timeoutMs = 5000) {
    if (queue.length > 0) {
      return Promise.resolve(queue.shift());
    }
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        reject(new Error(`Timed out waiting for MCP response. stderr=${stderrBuf}`));
      }, timeoutMs);
      waiters.push({
        resolve: (msg) => {
          clearTimeout(timer);
          resolve(msg);
        },
      });
    });
  }

  async function close() {
    child.stdin.end();
    await new Promise((resolve) => {
      if (child.exitCode !== null) resolve();
      else child.once("exit", resolve);
    });
  }

  return { send, nextResponse, close, child };
}

describe("Stdio MCP Server (src/mcp/server.mjs & cli mcp)", () => {
  let tmpDir;

  beforeEach(async () => {
    tmpDir = await mkdtemp(path.join(os.tmpdir(), "open-capture-mcp-"));
  });

  afterEach(async () => {
    await rm(tmpDir, { recursive: true, force: true });
  });

  it("handles initialize, notifications/initialized, tools/list, and tools/call cleanly over stdio", async () => {
    const client = createMcpClient([MCP_SERVER_PATH], {
      ...process.env,
      OPEN_CAPTURE_CONFIG_DIR: tmpDir,
    });

    try {
      // 1. initialize
      client.send({
        jsonrpc: "2.0",
        id: 1,
        method: "initialize",
        params: {
          protocolVersion: "2024-11-05",
          capabilities: {},
          clientInfo: { name: "test-client", version: "1.0.0" },
        },
      });
      const initRes = await client.nextResponse();
      assert.equal(initRes.id, 1);
      assert.equal(initRes.result.protocolVersion, "2024-11-05");
      assert.equal(initRes.result.serverInfo.name, "open-capture");
      assert.equal(initRes.result.serverInfo.version, "0.1.0");
      assert.ok(initRes.result.capabilities.tools);

      // 2. notifications/initialized (must not emit a response)
      client.send({ jsonrpc: "2.0", method: "notifications/initialized" });

      // 3. ping
      client.send({ jsonrpc: "2.0", id: 2, method: "ping" });
      const pingRes = await client.nextResponse();
      assert.equal(pingRes.id, 2);
      assert.deepEqual(pingRes.result, {});

      // 4. tools/list
      client.send({ jsonrpc: "2.0", id: 3, method: "tools/list", params: {} });
      const listRes = await client.nextResponse();
      assert.equal(listRes.id, 3);
      const toolNames = listRes.result.tools.map((t) => t.name);
      assert.deepEqual(toolNames, EXPECTED_TOOLS);
      for (const tool of listRes.result.tools) {
        assert.equal(tool.inputSchema.type, "object");
      }

      // 5. tools/call -> capture_doctor
      client.send({
        jsonrpc: "2.0",
        id: 4,
        method: "tools/call",
        params: { name: "capture_doctor", arguments: {} },
      });
      const docRes = await client.nextResponse();
      assert.equal(docRes.id, 4);
      assert.notEqual(docRes.result.isError, true);
      const docPayload = JSON.parse(docRes.result.content[0].text);
      assert.equal(docPayload.ffmpeg.available, true);
      assert.equal(docPayload.ok, true);

      // 6. tools/call -> capture_assess_pr
      client.send({
        jsonrpc: "2.0",
        id: 5,
        method: "tools/call",
        params: {
          name: "capture_assess_pr",
          arguments: {
            title: "Add hover popover tooltip",
            changed_files: ["src/Tooltip.tsx"],
          },
        },
      });
      const prRes = await client.nextResponse();
      assert.equal(prRes.id, 5);
      const prPayload = JSON.parse(prRes.result.content[0].text);
      assert.equal(prPayload.eligibility, "visual");
      assert.equal(prPayload.suggested_format, "video");

      // 7. tools/call -> capture_get_auto_capture & capture_set_auto_capture
      client.send({
        jsonrpc: "2.0",
        id: 6,
        method: "tools/call",
        params: { name: "capture_get_auto_capture", arguments: {} },
      });
      const prefGet1 = await client.nextResponse();
      assert.equal(JSON.parse(prefGet1.result.content[0].text).auto_capture, null);

      client.send({
        jsonrpc: "2.0",
        id: 7,
        method: "tools/call",
        params: { name: "capture_set_auto_capture", arguments: { mode: "ask" } },
      });
      const prefSet = await client.nextResponse();
      assert.equal(JSON.parse(prefSet.result.content[0].text).auto_capture, "ask");

      client.send({
        jsonrpc: "2.0",
        id: 8,
        method: "tools/call",
        params: { name: "capture_get_auto_capture", arguments: {} },
      });
      const prefGet2 = await client.nextResponse();
      assert.equal(JSON.parse(prefGet2.result.content[0].text).auto_capture, "ask");

      // 8. Invalid tool arguments return isError: true without crashing server
      client.send({
        jsonrpc: "2.0",
        id: 9,
        method: "tools/call",
        params: { name: "capture_set_auto_capture", arguments: { mode: "invalid_mode" } },
      });
      const errRes = await client.nextResponse();
      assert.equal(errRes.id, 9);
      assert.equal(errRes.result.isError, true);
      assert.match(JSON.parse(errRes.result.content[0].text).error, /Invalid auto_capture mode/);

      // Server is still alive after error
      client.send({ jsonrpc: "2.0", id: 10, method: "ping" });
      const aliveRes = await client.nextResponse();
      assert.equal(aliveRes.id, 10);
      assert.deepEqual(aliveRes.result, {});
    } finally {
      await client.close();
    }
  });

  it("supports Content-Length framing via `open-capture mcp`", async () => {
    const child = spawn(process.execPath, [CLI_PATH, "mcp"], {
      env: { ...process.env, OPEN_CAPTURE_CONFIG_DIR: tmpDir },
      stdio: ["pipe", "pipe", "pipe"],
    });

    const req = JSON.stringify({
      jsonrpc: "2.0",
      id: 42,
      method: "initialize",
      params: { protocolVersion: "2024-11-05", capabilities: {} },
    });
    const framed = `Content-Length: ${Buffer.byteLength(req, "utf8")}\r\n\r\n${req}`;

    const responseText = await new Promise((resolve, reject) => {
      let buf = "";
      const timer = setTimeout(() => reject(new Error("Timed out waiting for Content-Length MCP reply")), 5000);
      child.stdout.on("data", (chunk) => {
        buf += chunk.toString("utf8");
        const sep = buf.indexOf("\r\n\r\n");
        if (sep !== -1) {
          const match = buf.slice(0, sep).match(/Content-Length:\s*(\d+)/i);
          if (match) {
            const len = Number.parseInt(match[1], 10);
            const body = buf.slice(sep + 4);
            if (Buffer.byteLength(body, "utf8") >= len) {
              clearTimeout(timer);
              resolve(body.slice(0, len));
            }
          }
        }
      });
      child.stdin.write(framed);
    });

    const parsed = JSON.parse(responseText);
    assert.equal(parsed.id, 42);
    assert.equal(parsed.result.serverInfo.name, "open-capture");

    child.stdin.end();
    await new Promise((resolve) => child.once("exit", resolve));
  });
});
