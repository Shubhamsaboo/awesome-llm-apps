import assert from "node:assert/strict";
import test from "node:test";
import { treeToJsx } from "./tree-to-jsx.ts";

test("exports quoted, multiline attribute values as string expressions", () => {
  const { code } = treeToJsx([
    { input: { props: { value: { placeholder: 'Say "hello"\nC:\\notes' } } } },
  ]);
  assert.ok(code.includes('<Input placeholder={"Say \\"hello\\"\\nC:\\\\notes"} />'));
});

test("preserves text with JSX punctuation instead of emitting JSX markup", () => {
  const { code } = treeToJsx([
    { label: { children: 'Use {name} when x < 5 & y > 2' } },
  ]);
  assert.ok(code.includes('<Label>{"Use {name} when x < 5 & y > 2"}</Label>'));
});

test("preserves text nodes and whitespace in mixed children", () => {
  const { code, importBlock } = treeToJsx([
    { row: { children: ['  first\nsecond  ', { button: { children: 'A & B' } }, '{total}'] } },
  ]);
  assert.ok(code.includes('{"  first\\nsecond  "}'));
  assert.ok(code.includes('<Button>{"A & B"}</Button>'));
  assert.ok(code.includes('{"{total}"}'));
  assert.ok(importBlock.includes('import { Row }'));
  assert.ok(importBlock.includes('import { Button }'));
});

test("retains numeric, boolean, structured, and omitted property behavior", () => {
  const { code } = treeToJsx([
    { input: { props: { value: { value: 0, disabled: false, style: { opacity: 0.5 }, title: null } } } },
  ]);
  assert.ok(code.includes('value={0} disabled={false} style={{"opacity":0.5}}'));
  assert.ok(!code.includes('title='));
});
