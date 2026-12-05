"""Build a RAG document from a quotation verified against a public reference page."""

import re
from urllib.parse import urldefrag, urlsplit

from langchain_core.documents import Document


def load_verified_quote(page_url: str, quote: str) -> Document:
    parsed = urlsplit(page_url)
    if parsed.scheme != "https" or parsed.netloc not in {"www.w3.org", "docs.python.org"}:
        raise ValueError("Choose an HTTPS reference page on www.w3.org or docs.python.org.")

    normalized = " ".join(quote.split())
    if not 20 <= len(normalized) <= 500:
        raise ValueError("Enter a quotation between 20 and 500 characters.")

    try:
        from web_router import WebRouter, WebRouterError
    except ModuleNotFoundError as exc:
        if exc.name != "web_router":
            raise
        raise ValueError("Install the optional webrouter package to verify a quotation.") from exc

    source = urldefrag(page_url).url
    try:
        with WebRouter(use_environment=False) as router:
            response = router.extract(source, format="text", timeout=30)
    except WebRouterError as exc:
        raise ValueError("Could not retrieve the reference page. Try again later.") from exc

    # Keep punctuation and case exact. Accept layout whitespace but reject partial words or numbers.
    pattern = re.escape(normalized)
    if normalized[0].isalnum():
        pattern = r"(?<!\w)" + pattern
    if normalized[-1].isalnum():
        pattern += r"(?!\w)"
    for page in response.documents:
        if urldefrag(page.url).url == source and re.search(pattern, " ".join(page.content.split())):
            return Document(page_content=normalized, metadata={"source": source})
    raise ValueError("This quotation could not be verified on the selected page.")
