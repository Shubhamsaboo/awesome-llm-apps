"""Deterministic extraction tests; no generated code is executed."""

import unittest
from code_blocks import match_code_blocks


class CodeBlockTests(unittest.TestCase):
    def test_dependent_blocks_are_kept_in_response_order(self):
        response = 'Load data:\n```python\nvalues = [1, 2, 3]\n```\nThen plot:\n```python\nplot(values)\n```'
        self.assertEqual(match_code_blocks(response), 'values = [1, 2, 3]\n\nplot(values)')

    def test_common_fence_aliases_and_line_endings(self):
        self.assertEqual(match_code_blocks('```Python  \r\nvalue = 3\r\n```'), 'value = 3')
        self.assertEqual(match_code_blocks('  ~~~py\nvalue = 3\n  ~~~\n'), 'value = 3')

    def test_other_languages_prose_and_incomplete_blocks_are_ignored(self):
        for response in (None, '', 'plain prose', '```javascript\nalert(1)\n```', '```python\npartial()'):
            with self.subTest(response=response):
                self.assertEqual(match_code_blocks(response), '')

    def test_python_indentation_and_backticks_in_strings_survive(self):
        source = 'for value in values:\n    print("```", value)'
        self.assertEqual(match_code_blocks('```python\n'+source+'\n```'), source)

    def test_quoted_python_is_excluded_from_the_download(self):
        for wrapper in ('````markdown', '~~~text', '````'):
            with self.subTest(wrapper=wrapper):
                response = '\n'.join([
                    '```python', 'values = [1, 2]', '```',
                    wrapper, '```python', 'values = []', '```', wrapper[0] * 5,
                    '```py', 'plot(values)', '```',
                ])
                self.assertEqual(match_code_blocks(response), 'values = [1, 2]\n\nplot(values)')

    def test_unclosed_outer_block_keeps_its_contents_literal(self):
        response = '````markdown\n```python\nexample = 1\n```'
        self.assertEqual(match_code_blocks(response), '')

    def test_indented_list_fences_remove_shared_code_indentation(self):
        response = '1. Load:\n   ```python\n   values = [1, 2]\n   for value in values:\n       print(value)\n   ```'
        self.assertEqual(match_code_blocks(response), 'values = [1, 2]\nfor value in values:\n    print(value)')

    def test_longer_closing_fences_use_the_opening_character(self):
        for marker in ('`', '~'):
            with self.subTest(marker=marker):
                self.assertEqual(match_code_blocks(marker * 4 + 'python\nx = 1\n' + marker * 5), 'x = 1')
                self.assertEqual(match_code_blocks(marker * 4 + 'python\nx = 1\n' + marker * 3), '')
        self.assertEqual(match_code_blocks('````python\nx = 1\n````~'), '')


if __name__ == '__main__':
    unittest.main()
