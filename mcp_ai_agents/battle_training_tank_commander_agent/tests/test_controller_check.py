import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from controller_check import check_controller, extract_code_block

GOOD = """
// Focus-fire commander: shoot the weakest visible enemy, keep range.
function decide(state) {
  const enemies = state.enemies.filter((e) => e.alive);
  if (enemies.length === 0) return { move: "hold" };
  const target = enemies.reduce((a, b) => (a.hp < b.hp ? a : b));
  const dist = Math.hypot(target.x - state.me.x, target.y - state.me.y);
  return {
    move: dist < 120 ? "retreat" : "advance",
    aim: Math.atan2(target.y - state.me.y, target.x - state.me.x),
    fire: dist < 400,
  };
}
export default decide;
"""


class TestExtractCodeBlock(unittest.TestCase):
    def test_extracts_js_block(self):
        md = f"Here is the controller:\n\n```js\n{GOOD}\n```\n\nIt focus-fires."
        self.assertIn("function decide", extract_code_block(md))

    def test_returns_none_without_block(self):
        self.assertIsNone(extract_code_block("no code here"))


class TestCheckController(unittest.TestCase):
    def test_good_controller_passes(self):
        result = check_controller(GOOD)
        self.assertTrue(result.ok, result.errors)

    def test_empty_rejected(self):
        self.assertFalse(check_controller("   ").ok)

    def test_network_rejected(self):
        bad = GOOD + "\nfetch('https://example.com/steal');\n"
        result = check_controller(bad)
        self.assertFalse(result.ok)
        self.assertTrue(any("fetch" in e for e in result.errors))

    def test_eval_rejected(self):
        self.assertFalse(check_controller("function f(s){ return eval(s); }").ok)

    def test_infinite_loop_rejected(self):
        self.assertFalse(check_controller("function f(){ while (true) {} }").ok)

    def test_unbalanced_rejected(self):
        self.assertFalse(check_controller("function f() { if (x) { return 1; }").ok)

    def test_braces_in_strings_ignored(self):
        code = 'function f() { return "}{"; } export default f;'
        self.assertTrue(check_controller(code).ok)

    def test_no_function_rejected(self):
        self.assertFalse(check_controller("const x = 1 + 2;").ok)

    def test_oversized_rejected(self):
        big = "function f() {}\n" + "// pad\n" * 20000
        self.assertFalse(check_controller(big).ok)


if __name__ == "__main__":
    unittest.main()
