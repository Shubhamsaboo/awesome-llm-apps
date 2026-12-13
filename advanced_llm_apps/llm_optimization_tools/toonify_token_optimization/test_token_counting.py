"""Exercise both counters with the real tokenizer, without starting either UI."""

import ast
from pathlib import Path

import pytest
import tiktoken


@pytest.fixture(params=["toonify_app.py", "toonify_demo.py"])
def count_tokens(request):
    path = Path(__file__).with_name(request.param)
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "count_tokens"
    )
    namespace = {"tiktoken": tiktoken}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
    return namespace["count_tokens"]


@pytest.mark.parametrize("model", ["gpt-4", "claude-3-sonnet"])
@pytest.mark.parametrize("text", [
    "",
    '{"message": "plain product data"}',
    '{"message": "the literal marker <|endoftext|> occurs in this log"}',
    'items[1]{text}:\n  "示例 <|fim_prefix|> and <|fim_suffix|> 📝"',
])
def test_data_is_counted_as_ordinary_text(count_tokens, model, text):
    encoding = tiktoken.get_encoding("cl100k_base")
    assert count_tokens(text, model) == len(encoding.encode_ordinary(text))


def test_literal_marker_is_not_counted_as_one_control_token(count_tokens):
    assert count_tokens("<|endoftext|>") > 1
