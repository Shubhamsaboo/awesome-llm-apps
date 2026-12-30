import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { registerHooks } from "node:module";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import test, { after } from "node:test";

// Run the real route without installing Next.js or touching the shared upload folder.
const nextServer = "export class NextRequest {}; export const NextResponse = { json: (body) => body };";
registerHooks({
  resolve: (specifier, context, nextResolve) =>
    specifier === "next/server"
      ? { url: `data:text/javascript,${encodeURIComponent(nextServer)}`, shortCircuit: true }
      : nextResolve(specifier, context),
});
const dir = mkdtempSync(join(tmpdir(), "upload-route-"));
process.env.TMPDIR = process.env.TEMP = dir;
after(() => rmSync(dir, { recursive: true, force: true }));
const { POST } = await import("../src/app/api/upload/route.ts");

async function upload(...names) {
  const files = names.map((name) => ({ name, content: `text of ${name}` }));
  const saved = (await POST({ json: async () => ({ files }) })).files;
  assert.ok(saved.every(({ path }) => dirname(path) === join(dir, "knowledge-explorer-uploads")));
  assert.deepEqual(saved.map(({ path }) => readFileSync(path, "utf-8")), files.map((f) => f.content));
  // The agent drops the leading digits and dash to get the document name.
  return saved.map(({ path }) => basename(path).replace(/^\d+-/, ""));
}

test("keeps every file when names differ only in non-ASCII letters", async () => {
  assert.deepEqual(await upload("报告.md", "计划.md", "预算.md"), ["报告.md", "计划.md", "预算.md"]);
  assert.deepEqual(await upload("कि.md", "कु.md"), ["कि.md", "कु.md"]);
});

test("keeps every file when the saved names are the same", async () => {
  await upload(...Array.from({ length: 50 }, (_, i) => (i % 2 ? "my notes.md" : "my_notes.md")));
});

test("leaves other names as they were and stays inside the upload folder", async () => {
  assert.deepEqual(
    await upload("2024-report v2.md", "src/lib/utils.ts", "../../etc/passwd.txt"),
    ["2024-report_v2.md", "src_lib_utils.ts", ".._.._etc_passwd.txt"],
  );
});

test("shortens names that are too long for the file system", async () => {
  const [ascii, chinese] = await upload(`${"a".repeat(300)}.md`, `${"文".repeat(300)}.md`);
  assert.match(ascii, /^a+\.md$/);
  assert.match(chinese, /文+\.md$/);
});
