import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const source = readFileSync(
  new URL("../extension/content.js", import.meta.url),
  "utf8",
);

function pageFixture() {
  const elements = [],
    controls = new Map(),
    requests = [];
  let containmentChecks = 0;
  function element(text, options = {}) {
    const el = {
      textContent: text,
      parentElement: options.parent || null,
      visibility: options.hidden ? "hidden" : "visible",
      closest: () => (options.excluded ? {} : null),
      getClientRects: () => (options.unrendered ? [] : [{}]),
      contains(other) {
        containmentChecks++;
        for (let node = other; node; node = node.parentElement)
          if (node === el) return true;
        return false;
      },
    };
    // querySelectorAll returns matching elements in this document preorder.
    elements.push(el);
    return el;
  }
  function control(selector) {
    if (!controls.has(selector))
      controls.set(selector, {
        value: "",
        textContent: "",
        classList: { add() {}, remove() {} },
        focus() {},
      });
    return controls.get(selector);
  }
  function load() {
    const host = {
      style: {},
      attachShadow: () => ({ querySelector: control }),
      addEventListener() {},
    };
    vm.runInNewContext(source, {
      document: {
        getElementById: () => null,
        createElement: () => host,
        documentElement: { append() {} },
        querySelectorAll: () => elements,
        addEventListener() {},
      },
      getComputedStyle: (el) => ({ visibility: el.visibility }),
      clearTimeout,
      chrome: {
        runtime: {
          async sendMessage(message) {
            requests.push(JSON.parse(JSON.stringify(message.payload)));
            return { matches: [], elapsedMs: 0 };
          },
        },
      },
    });
  }
  async function search() {
    control("input").value = "find a passage";
    control(".search").onsubmit({ preventDefault() {} });
    await Promise.resolve();
    return requests.at(-1).blocks;
  }
  return {
    element,
    load,
    search,
    checks: () => containmentChecks,
    detail: () => control(".detail").textContent,
  };
}

test("collects the deepest selected passages in document order", async () => {
  const page = pageFixture();
  const outer = page.element(
    "A quotation containing several nested paragraphs.",
  );
  const nested = page.element("A nested quotation containing a paragraph.", {
    parent: outer,
  });
  page.element("The first nested paragraph is searchable.", { parent: nested });
  page.element("The second nested paragraph is searchable.", { parent: outer });
  page.element("A following paragraph with inline formatting is searchable.");
  page.load();
  assert.deepEqual(await page.search(), [
    { id: "b0", text: "The first nested paragraph is searchable." },
    { id: "b1", text: "The second nested paragraph is searchable." },
    {
      id: "b2",
      text: "A following paragraph with inline formatting is searchable.",
    },
  ]);
});

test("excluded descendants do not suppress their readable selected parent", async () => {
  const page = pageFixture();
  const parent = page.element(
    "A readable parent remains when children are filtered.",
  );
  page.element("An excluded navigation paragraph.", { parent, excluded: true });
  page.element("A hidden descendant paragraph.", { parent, hidden: true });
  page.element("An unrendered descendant paragraph.", {
    parent,
    unrendered: true,
  });
  page.element("Too short");
  page.element("x".repeat(2201));
  page.element("The final standalone paragraph is searchable.");
  page.load();
  assert.deepEqual(await page.search(), [
    { id: "b0", text: parent.textContent },
    { id: "b1", text: "The final standalone paragraph is searchable." },
  ]);
  assert.match(page.detail(), /some content omitted/);
});

test("short nested labels do not hide a readable passage", async () => {
  const page = pageFixture();
  const cell = page.element("Standard delivery takes three days. UK only");
  page.element("UK only", { parent: cell });
  const quote = page.element("Note: Keep your receipt for 30 days.");
  page.element("Note:", { parent: quote });
  page.element("Keep your receipt for 30 days.", { parent: quote });
  page.load();

  assert.deepEqual(await page.search(), [
    { id: "b0", text: cell.textContent },
    { id: "b1", text: "Keep your receipt for 30 days." },
  ]);
});

test("large pages stop containment checks at the passage limit", async () => {
  const page = pageFixture();
  for (let i = 0; i < 12000; i++)
    page.element(`Readable paragraph number ${i}.`);
  page.load();
  assert.ok(
    page.checks() <= 161,
    `Initial collection made ${page.checks()} containment checks`,
  );
  const blocks = await page.search();
  assert.equal(blocks.length, 160);
  assert.equal(blocks[0].text, "Readable paragraph number 0.");
  assert.equal(blocks.at(-1).text, "Readable paragraph number 159.");
  assert.ok(
    page.checks() <= 322,
    `Two collections made ${page.checks()} containment checks`,
  );
  assert.match(page.detail(), /some content omitted/);
});
