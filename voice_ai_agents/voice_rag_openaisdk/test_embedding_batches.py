"""Test ingestion without loading models, audio devices, or the Streamlit UI."""
import ast
from pathlib import Path
from types import SimpleNamespace
import uuid

import numpy as np
import pytest


def ingestion_function():
    # Execute the production function. Only the embedding/transport boundary
    # is replaced; importing the app would load several model/UI frameworks.
    source = Path(__file__).with_name("rag_voice.py")
    tree = ast.parse(source.read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "store_embeddings")
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), function], type_ignores=[])
    namespace = {"uuid": uuid, "models": SimpleNamespace(PointStruct=lambda **data: data)}
    exec(compile(ast.fix_missing_locations(module), str(source), "exec"), namespace)
    return namespace["store_embeddings"]


class Embedder:
    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.append(list(texts))
        return (np.array([float(text.split()[-1]), 1.0]) for text in texts)


class Client:
    def __init__(self):
        self.calls = []

    def upsert(self, **kwargs):
        self.calls.append(kwargs)


def documents(count):
    return [SimpleNamespace(page_content=f"chunk {i}", metadata={"file_name": "manual.pdf", "page": i}) for i in range(count)]


def test_large_document_uses_bounded_batches_with_aligned_payloads():
    client, embedder = Client(), Embedder()
    ingestion_function()(client, embedder, documents(130), "test-documents")
    assert [len(call) for call in embedder.calls] == [64, 64, 2]
    assert [len(call["points"]) for call in client.calls] == [64, 64, 2]
    assert all(call["collection_name"] == "test-documents" for call in client.calls)
    points = [point for call in client.calls for point in call["points"]]
    assert len({point["id"] for point in points}) == 130
    for i, point in enumerate(points):
        assert point["vector"] == [float(i), 1.0]
        assert point["payload"] == {"content": f"chunk {i}", "file_name": "manual.pdf", "page": i}


def test_missing_embedding_refuses_the_batch_before_publishing_any_points():
    client = Client()
    embedder = SimpleNamespace(embed=lambda texts: iter([np.array([1.0, 2.0])]))
    with pytest.raises(ValueError, match="embedding"):
        ingestion_function()(client, embedder, documents(2), "test-documents")
    assert client.calls == []


def test_empty_document_does_not_call_the_model_or_database():
    client, embedder = Client(), Embedder()
    ingestion_function()(client, embedder, [], "test-documents")
    assert client.calls == embedder.calls == []
