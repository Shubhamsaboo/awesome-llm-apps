"""Cache successful PDF ingestion within one saved configuration."""

import hashlib
import tempfile
from pathlib import Path


def process_uploaded_document(uploaded_file, config, state, index_document) -> bool:
    """Index each successful upload once for the current configuration."""
    if config is None:
        return False
    if state.get("upload_config") is not config:
        state["upload_config"] = config
        state["processed_uploads"] = set()

    data = uploaded_file.getvalue()
    identity = (uploaded_file.name, hashlib.sha256(data).hexdigest())
    if identity in state["processed_uploads"]:
        return True

    with tempfile.TemporaryDirectory(prefix="hybrid-rag-") as directory:
        path = Path(directory) / Path(uploaded_file.name).name
        path.write_bytes(data)
        if not index_document(str(path)):
            return False
    state["processed_uploads"].add(identity)
    return True


