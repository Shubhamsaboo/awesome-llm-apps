from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
from firecrawl import V1FirecrawlApp

from company_profile import import_profile


def test_profile_keeps_the_submitted_source():
    client = create_autospec(V1FirecrawlApp, instance=True)
    client.extract.return_value = SimpleNamespace(success=True, data={
        "company_name": "Acme", "company_description": "Maps", "product_features": ["Routes"],
    })
    url = "https://example.com/product"
    assert import_profile(client, url).splitlines() == ["Acme", "Maps", "Features: Routes", f"Source: {url}"]
    assert client.extract.call_args.args == ([url],)


def test_invalid_and_empty_profiles():
    client = create_autospec(V1FirecrawlApp, instance=True)
    with pytest.raises(ValueError):
        import_profile(client, "example.com")
    client.extract.assert_not_called()
    client.extract.return_value = SimpleNamespace(success=False, data=None)
    with pytest.raises(ValueError):
        import_profile(client, "https://example.com")
