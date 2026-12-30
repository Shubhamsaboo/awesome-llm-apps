import {test} from "node:test";
import assert from "node:assert/strict";
import {authorize} from "../lib/gate.ts";
import {selectedServers, registerWorkspace, trustedServer} from "../lib/mcp-defaults.ts";

test("builder requires configured credentials and same-origin writes", () => {
  const headers = new Headers({host:"localhost:3000"});
  const check = password => authorize(new Request("http://localhost:3000/api/workspace/exec", {method:"POST", headers}), password)?.status;
  assert.equal(check(""), 503);
  assert.equal(check("password"), 401);
  headers.set("authorization", "Basic " + btoa("builder:password"));
  assert.equal(check("wrong"), 401);
  assert.equal(check("password"), undefined);
  headers.set("origin", "https://other.invalid");
  assert.equal(check("password"), 403);
});
test("server configuration controls destinations and transport", () => {
  const url = "https://test.invalid/mcp";
  process.env.DEFAULT_MCP_SERVERS = JSON.stringify([{url, type:"http"}]);
  const read = value => selectedServers(new Headers({"x-mcp-servers":value}));
  assert.deepEqual(read("{"), []);
  assert.deepEqual(read(JSON.stringify([{url:url+"/other"}])), []);
  assert.equal(read(JSON.stringify([{url,type:"sse"}]))[0].type, "http");
  const temporary = "https://sandbox.invalid/mcp";
  assert.equal(trustedServer(temporary), undefined);
  registerWorkspace(temporary);
  assert.equal(trustedServer(temporary).url, temporary);
});
