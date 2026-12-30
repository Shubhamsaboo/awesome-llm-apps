import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";
import { registerHooks } from "node:module";

const sdk = registerHooks({
  resolve(id, context, next) {
    if (id !== "e2b") return next(id, context);
    return { url: "data:text/javascript,export const Sandbox={connect(){throw Error('missing fixture')}}", shortCircuit: true };
  },
});
const { Sandbox } = await import("e2b");
const { E2BWorkspaceProvider } = await import("../lib/workspace/e2b.ts");
sdk.deregister();

function sandboxFixture(t, failArchive = false) {
  const root = mkdtempSync(path.join(tmpdir(), "mcp-workspace-export-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const files = {
    "package.json": '{"name":"example"}',
    "src/server.ts": "export const answer = 42;",
    "node_modules/dependency/index.js": "module.exports = 42;",
    "dist/server.js": "console.log('server');",
    ".agent/state.json": '{"session":"active"}',
  };
  for (const [file, contents] of Object.entries(files)) {
    const target = path.join(root, "workspace", file);
    mkdirSync(path.dirname(target), { recursive: true });
    writeFileSync(target, contents);
  }
  let downloads = 0;
  t.mock.method(Sandbox, "connect", async () => ({
    commands: {
      async run(command) {
        if (failArchive && command.includes("tar -")) {
          return { exitCode: 1, stderr: "fixture archive failure", stdout: "" };
        }
        // Map the remote filesystem root into the temporary local sandbox.
        const localCommand = command.replaceAll(
          "/home/user",
          `'${root.replaceAll("'", "'\\''")}'`,
        );
        const stdout = execFileSync("/bin/sh", ["-c", localCommand], {
          encoding: "utf8",
        });
        return { exitCode: 0, stdout, stderr: "" };
      },
    },
    async downloadUrl(archive) {
      assert.equal(archive, "/home/user/workspace.tar.gz");
      assert.ok(existsSync(path.join(root, "workspace.tar.gz")));
      downloads += 1;
      return "https://example.invalid/workspace.tar.gz";
    },
  }));
  return { root, files, downloadCount: () => downloads };
}

test("the export contains source files and excludes heavyweight runtime folders", async (t) => {
  const { root } = sandboxFixture(t);
  const result = await new E2BWorkspaceProvider().prepareDownload("fixture");
  assert.equal(result.downloadUrl, "https://example.invalid/workspace.tar.gz");
  const members = execFileSync(
    "tar",
    ["-tzf", path.join(root, "workspace.tar.gz")],
    { encoding: "utf8" },
  );
  assert.ok(members.includes("workspace/package.json\n"));
  assert.ok(members.includes("workspace/src/server.ts\n"));
  assert.doesNotMatch(members, /workspace\/(node_modules|dist|\.agent)(\/|\n)/);
});

test("downloading preserves every file in the running workspace", async (t) => {
  const { root, files } = sandboxFixture(t);
  await new E2BWorkspaceProvider().prepareDownload("fixture");
  for (const [file, contents] of Object.entries(files)) {
    assert.equal(
      readFileSync(path.join(root, "workspace", file), "utf8"),
      contents,
      file,
    );
  }
});

test("an archive failure preserves runtime files and does not return a download URL", async (t) => {
  const { root, files, downloadCount } = sandboxFixture(t, true);
  await assert.rejects(
    new E2BWorkspaceProvider().prepareDownload("fixture"),
    /fixture archive failure/,
  );
  assert.equal(downloadCount(), 0);
  for (const [file, contents] of Object.entries(files)) {
    assert.equal(
      readFileSync(path.join(root, "workspace", file), "utf8"),
      contents,
      file,
    );
  }
});

test("an existing archive symlink cannot overwrite a workspace source file", async (t) => {
  const { root, files } = sandboxFixture(t);
  const source = path.join(root, "workspace", "package.json");
  symlinkSync(source, path.join(root, "workspace.tar.gz"));
  await new E2BWorkspaceProvider().prepareDownload("fixture");
  assert.equal(readFileSync(source, "utf8"), files["package.json"]);
});
