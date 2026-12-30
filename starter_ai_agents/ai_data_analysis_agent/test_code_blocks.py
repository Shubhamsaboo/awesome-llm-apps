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

    def test_list_item_fences_do_not_swallow_the_next_block(self):
        for marker in ('- ', '* ', '+ ', '1. ', '1) ', '10. ', '1. - ', '-   '):
            for language, expected in (('sql', 'x = 1'), ('python', 'a = 1\n\nx = 1')):
                with self.subTest(marker=marker, language=language):
                    pad = ' ' * len(marker)
                    response = f'{marker}```{language}\n{pad}a = 1\n{pad}```\n\n```python\nx = 1\n```'
                    self.assertEqual(match_code_blocks(response), expected)

    def test_list_item_wrapper_keeps_quoted_python_out(self):
        response = '- ````markdown\n  ```python\n  values = []\n  ```\n  ````\n\n```python\nx = 1\n```'
        self.assertEqual(match_code_blocks(response), 'x = 1')

    def test_fences_on_list_continuation_lines(self):
        for language, expected in (('sql', 'x = 1'), ('python', 'a = 1\n\nx = 1')):
            for item in ('10. Step:\n', '10. Step:\n\n', '10.\n'):
                with self.subTest(language=language, item=item):
                    response = f'{item}    ```{language}\n    a = 1\n    ```\n\n```python\nx = 1\n```'
                    self.assertEqual(match_code_blocks(response), expected)

    def test_tabs_and_crlf_inside_list_items(self):
        self.assertEqual(match_code_blocks('-\t```python\n\tif a:\n\t\tb = 1\n\t``` \t'), 'if a:\n\tb = 1')
        self.assertEqual(match_code_blocks('- ```python\r\n  if a:\r\n\r\n      b = 1\r\n  ```\r\n'), 'if a:\n\n    b = 1')

    def test_unindented_or_unclosed_list_blocks(self):
        following = '\n\n```python\nx = 1\n```'
        self.assertEqual(match_code_blocks('- ```sql\nSELECT 1\n```' + following), 'x = 1')
        self.assertEqual(match_code_blocks('- ```python\na = 1\n```' + following), 'a = 1\n\nx = 1')
        self.assertEqual(match_code_blocks('- ```sql\n  SELECT 1' + following), 'x = 1')
        self.assertEqual(match_code_blocks('- ```python\n  a =\n- ```python\n  b = 2\n  ```'), 'b = 2')

    def test_blockquotes_and_indented_code_stay_out(self):
        following = '\n\n```python\nx = 1\n```'
        for quoted in (
            '> ```python\n> a = 1\n> ```',
            '> ````markdown\n> ```python\n> a = 1\n> ```\n> ````',
            '> - ```sql\n>   SELECT 1\n>   ```',
            '    ```python\n    a = 1\n    ```',
            '-     ```python\n      a = 1\n      ```',
        ):
            with self.subTest(quoted=quoted):
                self.assertEqual(match_code_blocks(quoted + following), 'x = 1')

    def test_fence_like_text_and_unicode_separators_in_strings_survive(self):
        source = 's = """\n- ```\n    ```\n1. ```sql\na\u2028b\u2029c\x0bd\x0ce\x85f\n"""'
        self.assertEqual(match_code_blocks(f'```python\n{source}\n```'), source)

    def test_only_exact_python_info_strings_are_extracted(self):
        for info in ('python output', 'python traceback', 'pycon', '`python`'):
            with self.subTest(info=info):
                response = f'```{info}\na = 1\n```\n\n```py\nx = 1\n```'
                expected = '' if '`' in info else 'x = 1'
                self.assertEqual(match_code_blocks(response), expected)


if __name__ == '__main__':
    unittest.main()
