import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const scripts = ["text-range.js", "content.js"].map((file) =>
  readFileSync(new URL(`../extension/${file}`, import.meta.url), "utf8"),
);

function openPage(t, html, { reply, segmenter = true } = {}) {
  const { window } = new JSDOM(html, {
    runScripts: "outside-only",
    pretendToBeVisual: true,
  });
  t.after(() => window.close());
  const counts = { contains: 0, style: 0, rects: 0, ancestors: 0 };
  for (const method of ["matches", "closest"]) {
    const original = window.Element.prototype[method];
    window.Element.prototype[method] = function (selector) {
      if (selector.includes("contenteditable")) {
        // closest() searches the entire ancestor chain for these nested quotes.
        for (
          let el = this;
          el;
          el = method === "closest" ? el.parentElement : null
        )
          counts.ancestors++;
      }
      return original.call(this, selector);
    };
  }
  const style = window.getComputedStyle.bind(window);
  // jsdom computes styles but has no layout boxes.
  window.Element.prototype.getClientRects = function () {
    counts.rects++;
    for (let el = this; el; el = el.parentElement)
      if (style(el).display === "none") return [];
    return [{}];
  };
  window.getComputedStyle = (el) => {
    counts.style++;
    return style(el);
  };
  const contains = window.Node.prototype.contains;
  window.Node.prototype.contains = function (other) {
    counts.contains++;
    return contains.call(this, other);
  };
  window.Element.prototype.scrollIntoView = () => {};
  window.matchMedia = () => ({ matches: true });
  window.CSS = { highlights: new Map() };
  window.Highlight = class extends Set {
    constructor(...ranges) {
      super(ranges);
    }
  };
  if (!segmenter) window.Intl.Segmenter = undefined;

  let blocks;
  window.chrome = {
    runtime: {
      async sendMessage({ type, payload }) {
        assert.equal(type, "NEEDLE_SEARCH");
        blocks = structuredClone(payload.blocks);
        return {
          matches: reply?.(blocks, window.document) ?? [],
          elapsedMs: 0,
        };
      },
    },
  };
  for (const script of scripts) window.eval(script);
  const shadow =
    window.document.getElementById("needle-search-host").shadowRoot;
  return {
    window,
    counts,
    detail: () => shadow.querySelector(".detail").textContent,
    async search() {
      blocks = [];
      shadow.querySelector("input").value = "find a passage";
      shadow.querySelector(".search").requestSubmit();
      await new Promise((resolve) => setImmediate(resolve));
      assert.equal(
        shadow.querySelector(".label.error")?.textContent,
        undefined,
      );
      return blocks;
    },
  };
}

test("collects the deepest readable passages in document order", async (t) => {
  const page = openPage(
    t,
    `
    <blockquote>A quotation containing several nested paragraphs.
      <blockquote>A nested quotation containing a paragraph.
        <p>The first nested paragraph is searchable.</p>
      </blockquote>
      <p>The second nested paragraph is searchable.</p>
    </blockquote>
    <p>A following paragraph with <em>inline</em> formatting is searchable.</p>`,
  );
  assert.deepEqual(await page.search(), [
    { id: "b0", text: "The first nested paragraph is searchable." },
    { id: "b1", text: "The second nested paragraph is searchable." },
    {
      id: "b2",
      text: "A following paragraph with inline formatting is searchable.",
    },
  ]);
});

test("excluded descendants neither suppress nor leak into a readable parent", async (t) => {
  const page = openPage(
    t,
    `
    <blockquote>A readable parent remains when children are filtered.
      <nav><p>An excluded navigation paragraph.</p></nav>
      <p style="visibility:hidden">A hidden descendant paragraph.</p>
      <p style="display:none">An unrendered descendant paragraph.</p>
    </blockquote>
    <p>Too short</p><p>${"x".repeat(2201)}</p>
    <p>The final standalone paragraph is searchable.</p>`,
  );
  assert.deepEqual(await page.search(), [
    { id: "b0", text: "A readable parent remains when children are filtered." },
    { id: "b1", text: "The final standalone paragraph is searchable." },
  ]);
  assert.match(page.detail(), /some content omitted/);
});

test("recovers prose beside short labels, including inline formatting, CJK and footnotes", async (t) => {
  const page = openPage(
    t,
    `
    <table><tr><td>Standard <b>delivery</b> takes three days. <p>UK only</p></td>
    <td>标准配送通常需要三个工作日才能送达。<p>仅限英国</p></td></tr></table>
    <blockquote><p>Note:</p><p>Keep your receipt for 30 days.</p></blockquote>
    <ol><li>The claim was disputed by later studies. <ol><li>p. 14</li></ol></li></ol>
    <p>Order <a href="#">#1234</a> shipped via <strong>DHL</strong>.</p>`,
  );
  assert.deepEqual(await page.search(), [
    { id: "b0", text: "Standard delivery takes three days. UK only" },
    { id: "b1", text: "标准配送通常需要三个工作日才能送达。仅限英国" },
    { id: "b2", text: "Keep your receipt for 30 days." },
    { id: "b3", text: "The claim was disputed by later studies. p. 14" },
    { id: "b4", text: "Order #1234 shipped via DHL." },
  ]);
});

const article =
  "<article><p>You can return any item within thirty days.</p></article>";
const expected = [
  { id: "b0", text: "You can return any item within thirty days." },
];

test("ARIA landmarks, role lists and editable regions are excluded while plain asides remain searchable", async (t) => {
  const roles = [
    "NAVIGATION",
    "menu",
    "menubar",
    "region TABLIST",
    "toolbar",
    "tree",
    "complementary",
    "banner region",
    "contentinfo",
    "search",
  ];
  const page = openPage(
    t,
    roles
      .map(
        (role) =>
          `<div role="${role}"><p>Ignore these navigation labels.</p></div>`,
      )
      .join("") +
      `<header><p>Ignore the page header.</p></header><footer><p>Ignore the page footer.</p></footer>
     <div contenteditable="true"><p>Draft text in an editor.</p></div>
     <aside>${article}</aside>`,
  );
  assert.deepEqual(await page.search(), expected);
});

test("nested sidebars, tag clouds and controls cannot supply a parent's prose", async (t) => {
  const controls = [
    "a",
    "button",
    "label",
    "summary",
    "select",
    "textarea",
  ].map(
    (tag) => `<li><${tag}>Read the entire story here</${tag}><p>New</p></li>`,
  );
  const roles = ["link", "button", "tab", "menuitem", "option"].map(
    (role) =>
      `<li><span role="region ${role}">Read the entire story here</span><p>New</p></li>`,
  );
  const page = openPage(
    t,
    `
    <ul><li>Account settings
      <ul><li>Profile</li><li>Billing</li><li>Sign out</li></ul>
    </li>${controls.join("")}${roles.join("")}</ul>
    <table><tr><td><p>js</p><p>css</p><p>html</p><p>react</p></td></tr></table>
    <blockquote><p>Roses red</p><p>Violets</p><p>Sugar</p></blockquote>${article}`,
  );
  assert.deepEqual(await page.search(), expected);
});

test("160 groups of sidebar links leave the article in the search budget", async (t) => {
  const group =
    "<li><a>Shop</a><ul><li><a>Home</a></li><li><a>Orders</a></li><li><a>Help</a></li></ul></li>";
  const page = openPage(t, `<ul>${group.repeat(160)}</ul>${article}`);
  assert.deepEqual(await page.search(), expected);
  assert.doesNotMatch(page.detail(), /omitted/);
  const candidates = 160 * 4 + 1;
  assert.ok(page.counts.contains <= 4 * candidates);
  assert.ok(page.counts.style <= 8 * candidates);
  assert.equal(page.counts.rects, 2 * candidates);
});

test("only visible text is sent, including descendants that restore visibility", async (t) => {
  const page = openPage(
    t,
    `
    <style>.off{display:none}.ghost{visibility:hidden}</style>
    <p>Keep <span hidden>hidden</span><span aria-hidden="true">aria</span><span class="off"><b>off</b></span><span class="ghost">ghost<b style="visibility:visible">these</b></span> words.<script>secret</script><style>.secret{}</style><noscript>secret</noscript><template>secret</template></p>
    <div aria-hidden="true"><p>Hidden dialog content.</p></div>
    <div hidden style="display:block"><p>Hidden by attribute.</p></div>
    <div class="ghost"><p>Invisible by inheritance.</p><p style="visibility:visible">This child is visible.</p></div>
    <blockquote>Delivery takes three working days. <p>UK</p><p hidden>Never send this.</p><span role="menu">secret</span></blockquote>`,
  );
  assert.deepEqual(await page.search(), [
    { id: "b0", text: "Keep these words." },
    { id: "b1", text: "This child is visible." },
    { id: "b2", text: "Delivery takes three working days. UK" },
  ]);
});

test("highlight offsets follow visible text and stale matches are discarded", async (t) => {
  const focus = { start: 9, end: 35, text: "delivery takes three days." };
  const page = openPage(
    t,
    "<p>  Standard <span hidden>secret</span>delivery takes <b>three</b> days.  </p>",
    {
      reply: () => [{ id: "b0", focus }],
    },
  );
  const { document, CSS, NeedleTextRange } = page.window;
  const [block] = await page.search();
  const [range] = CSS.highlights.get("needle-active");
  assert.equal(range.startContainer.data, "delivery takes ");
  assert.equal(range.startOffset, 0);
  assert.equal(range.endContainer.data, " days.  ");
  assert.equal(range.endOffset, 6);
  const p = document.querySelector("p");
  p.querySelector("span").hidden = false;
  assert.equal(NeedleTextRange(p, focus, block.text), null);
  assert.match((await page.search())[0].text, /secret/);
  assert.equal(CSS.highlights.get("needle-active").size, 0);
});

test("a DOM change while waiting for search prevents stale context highlights", async (t) => {
  const page = openPage(t, article, {
    reply: (_, document) => {
      document.querySelector("p").textContent =
        "A different passage now occupies this node.";
      return [{ id: "b0" }];
    },
  });
  await page.search();
  assert.equal(page.window.CSS.highlights.get("needle-matches").size, 0);
});

test("fallback word counting requires four words and twelve characters of prose", async (t) => {
  const page = openPage(
    t,
    `<ul><li>One two three<p>New</p></li><li>A B C D<p>Updated</p></li>
    <li>A   full sentence here.<p>UK</p></li></ul>`,
    { segmenter: false },
  );
  assert.deepEqual(await page.search(), [
    { id: "b0", text: "A   full sentence here.UK" },
  ]);
});

test("page size stops at 60,000 characters and oversized children stay omitted", async (t) => {
  const text = "z".repeat(2000);
  const page = openPage(
    t,
    `<blockquote>Do not send the parent.<p>${"x".repeat(2201)}</p></blockquote>` +
      `<p>${text}</p>`.repeat(31),
  );
  const blocks = await page.search();
  assert.equal(blocks.length, 30);
  assert.ok(blocks.every((block) => block.text === text));
  assert.match(page.detail(), /some content omitted/);
});

test("large pages stop containment, layout and style checks at the passage limit", async (t) => {
  const paragraphs = Array.from(
    { length: 12000 },
    (_, i) => `<p>Readable paragraph number ${i}.</p>`,
  ).join("");
  for (const wrapper of [false, true]) {
    const page = openPage(
      t,
      wrapper ? `<table><tr><td>${paragraphs}</td></tr></table>` : paragraphs,
    );
    const limit = wrapper ? 322 : 161;
    assert.ok(page.counts.contains <= limit);
    const blocks = await page.search();
    assert.equal(blocks.length, 160);
    assert.equal(blocks[0].text, "Readable paragraph number 0.");
    assert.equal(blocks.at(-1).text, "Readable paragraph number 159.");
    assert.ok(page.counts.contains <= 2 * limit);
    assert.ok(page.counts.rects <= 324);
    assert.ok(page.counts.style <= 648);
    assert.match(page.detail(), /some content omitted/);
  }
});

test("deep quotes reuse ancestor checks and keep intervening navigation out", async (t) => {
  const depth = 40;
  const page = openPage(
    t,
    "<blockquote>".repeat(depth) +
      "<div role='menu'><p>Hidden navigation in a quote.</p></div>" +
      article +
      "</blockquote>".repeat(depth),
  );
  assert.deepEqual(await page.search(), expected);
  assert.ok(page.counts.ancestors <= 2 * (depth + 10));
  assert.ok(page.counts.contains <= 2 * (depth + 2));
});
