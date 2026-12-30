import {mock, test} from "node:test";
import assert from "node:assert/strict";

const listed = "https://listed.invalid/mcp", local = "http://localhost:3108/mcp";
process.env.NEXT_PUBLIC_DEFAULT_MCP_SERVERS = JSON.stringify([
  {endpoint: listed, serverId: "listed"}, {endpoint: "http://remote.invalid/mcp"}]);
process.env.DEFAULT_MCP_SERVERS = JSON.stringify([
  {url: "https://untyped.invalid/mcp"}, null, {url: local, type: "http"}, {url: "http://user:secret@localhost/mcp", type: "http"},
  {url: "http://remote.invalid/mcp", type: "http"}, {url: "https://ok.invalid/mcp", type: "sse"}]);
const warnings = [];
console.warn = (...args) => warnings.push(args.join(" "));
const {allowedUrl, getDefaultMcpServers, registerServer, registerWorkspace, selectedServers, trustedServer} =
  await import("../lib/mcp-defaults.ts");

test("plain http is accepted only for this machine", () => {
  for (const url of [local, "http://127.0.0.1:3109/mcp", "http://127.1/mcp", "http://[::1]:3108/mcp",
    "HTTP://LOCALHOST/mcp", "https://example.com/mcp"]) assert.equal(allowedUrl(url), true, url);
  for (const url of ["http://example.com/mcp", "http://localhost.example.com/mcp", "http://127.0.0.1.example.com/mcp",
    "http://192.168.1.5/mcp", "http://169.254.169.254/", "http://0.0.0.0/mcp", "http://localhost@example.com/mcp",
    "https://user:pw@example.com/mcp", "file:///etc/passwd", "oops", "", null, undefined, 7, {}])
    assert.equal(allowedUrl(url), false, String(url));
});
test("configured localhost servers are kept and rejected entries are reported without their URL", () => {
  assert.deepEqual(getDefaultMcpServers().map(s => s.url), [local, "https://ok.invalid/mcp"]);
  assert.deepEqual(warnings.map(w => w.match(/entry (\d)/)[1]), ["1", "2", "4", "5"]);
  assert.doesNotMatch(warnings.join(), /secret|remote/);
});
test("servers listed in the sidebar by default are trusted by the API", () => {
  assert.equal(trustedServer(listed)?.type, "http");
  registerWorkspace(listed);
  mock.timers.enable({apis: ["Date"], now: Date.now() + 7200000});
  assert.ok(trustedServer(listed), "a workspace refresh must not shorten an existing trust");
  mock.timers.reset();
  assert.equal(trustedServer("http://remote.invalid/mcp"), undefined);
});
test("an added server reaches chat, and one that was never added does not", () => {
  const added = "https://added.invalid/mcp";
  const chat = () => selectedServers(new Headers({"x-mcp-servers": JSON.stringify([{url: added, serverId: "mine"}])}));
  assert.deepEqual(chat(), []);
  assert.equal(registerServer("http://169.254.169.254/"), false);
  assert.equal(registerServer(undefined), false);
  assert.equal(registerServer(added), true);
  assert.deepEqual(chat(), [{url: added, type: "http", serverId: "mine"}]);
  assert.equal(trustedServer("http://169.254.169.254/"), undefined);
});
