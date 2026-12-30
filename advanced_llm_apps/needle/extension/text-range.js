// Text a reader can see, and server offsets turned into DOM ranges over it.
(() => {
  // Exclude navigation and other non-content regions even inside a passage.
  const CHROME = [
    "nav,header,footer,script,style,noscript,template",
    '[contenteditable="true"],[aria-hidden="true"]',
    ...[
      "navigation",
      "menu",
      "menubar",
      "tablist",
      "toolbar",
      "tree",
      "complementary",
      "banner",
      "contentinfo",
      "search",
    ].map((role) => `[role~="${role}" i]`),
  ].join(",");
  // Blocks that are searched as passages of their own.
  const PASSAGES = "p,li,pre,blockquote,h1,h2,h3,h4,td,figcaption";
  // Controls: their words are labels to press, not prose.
  const CONTROLS = [
    "a,button,summary,label,select,textarea",
    ...["link", "button", "tab", "menuitem", "option"].map(
      (role) => `[role~="${role}" i]`,
    ),
  ].join(",");
  const segmenter = globalThis.Intl?.Segmenter
    ? new Intl.Segmenter(undefined, { granularity: "word" })
    : null;

  // Prune hidden subtrees, but check visibility at the text's parent: a
  // descendant can override visibility:hidden with visibility:visible.
  function textNodes(element, skip = "") {
    const styles = new Map();
    function style(el) {
      if (!styles.has(el)) styles.set(el, getComputedStyle(el));
      return styles.get(el);
    }
    const walker = document.createTreeWalker(
      element,
      NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT,
      (node) => {
        if (node.nodeType === 3) {
          return style(node.parentElement).visibility === "visible"
            ? NodeFilter.FILTER_ACCEPT
            : NodeFilter.FILTER_REJECT;
        }
        return node.hidden ||
          node.matches(CHROME) ||
          (skip && node.matches(skip)) ||
          style(node).display === "none"
          ? NodeFilter.FILTER_REJECT
          : NodeFilter.FILTER_SKIP;
      },
    );
    const nodes = [];
    let node;
    while ((node = walker.nextNode())) nodes.push(node);
    return nodes;
  }
  const join = (nodes) => nodes.map((node) => node.textContent).join("");

  globalThis.NeedleText = {
    CHROME,
    PASSAGES,
    read: (element) => join(textNodes(element)).trim(),
    // A list of short labels must not become a passage by concatenation.
    hasProse(element) {
      const own = join(textNodes(element, `${PASSAGES},${CONTROLS}`))
        .replace(/\s+/g, " ")
        .trim();
      if (own.length < 12) return false;
      if (!segmenter) return own.split(" ").length >= 4;
      let words = 0;
      for (const part of segmenter.segment(own)) {
        if (part.isWordLike && ++words === 4) return true;
      }
      return false;
    },
  };

  // Convert server offsets into a DOM range, including sentences across inline tags.
  globalThis.NeedleTextRange = (element, focus, expectedText) => {
    const nodes = textNodes(element);
    const raw = join(nodes);
    if (
      raw.trim() !== expectedText ||
      !focus ||
      !Number.isInteger(focus.start) ||
      !Number.isInteger(focus.end) ||
      focus.start < 0 ||
      focus.end > expectedText.length ||
      expectedText.slice(focus.start, focus.end) !== focus.text
    )
      return null;
    const padding = raw.length - raw.trimStart().length;
    const start = padding + focus.start,
      end = padding + focus.end;
    if (start < 0 || end <= start || end > raw.length) return null;
    let offset = 0,
      startNode = null,
      endNode = null,
      startOffset = 0,
      endOffset = 0;
    for (const node of nodes) {
      const next = offset + node.textContent.length;
      if (!startNode && start < next) {
        startNode = node;
        startOffset = start - offset;
      }
      if (end <= next) {
        endNode = node;
        endOffset = end - offset;
        break;
      }
      offset = next;
    }
    if (!startNode || !endNode) return null;
    const range = new Range();
    range.setStart(startNode, startOffset);
    range.setEnd(endNode, endOffset);
    return range;
  };
})();
