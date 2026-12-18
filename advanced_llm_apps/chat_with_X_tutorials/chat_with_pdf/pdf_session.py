"""Session-owned PDF indexes and complete, short-lived upload files."""

import hashlib
import tempfile
from pathlib import Path


def add_pdf(app, data):
    """Close the complete upload before the document loader opens it."""
    with tempfile.TemporaryDirectory(prefix="chat-pdf-upload-") as directory:
        path = Path(directory) / "upload.pdf"
        path.write_bytes(data)
        app.add(str(path), data_type="pdf_file")


def get_pdf_app(uploaded_file, state, create_app, configuration):
    """Reuse a successful index only for the same PDF and provider configuration."""
    data = uploaded_file.getvalue()
    identity = (
        hashlib.sha256(data).hexdigest(),
        hashlib.sha256(configuration.encode()).hexdigest(),
    )
    current = state.get("pdf_index")
    if current is not None and current["identity"] == identity:
        return current["app"]

    database = tempfile.TemporaryDirectory(prefix="chat-pdf-index-", ignore_cleanup_errors=True)
    try:
        app = create_app(database.name)
        add_pdf(app, data)
    except Exception:
        database.cleanup()
        raise

    state["pdf_index"] = {"identity": identity, "app": app, "database": database}
    return app
