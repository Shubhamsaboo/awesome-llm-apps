"""Offline tests for configuration validation and OAuth 2.1 PKCE helpers.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import asyncio
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from social_growth_mcp_agent.config import (
    DEFAULT_DOCS_MCP_URL,
    DEFAULT_OPENAI_MODEL,
    DEFAULT_WORKSPACE_MCP_URL,
    AgentConfig,
    ConfigurationError,
)
from social_growth_mcp_agent.oauth import (
    ZumpoOAuthClient,
    canonical_resource_uri,
    generate_pkce_pair,
)


def test_config_defaults_and_env_overrides() -> None:
    cfg = AgentConfig.from_env({})
    assert cfg.openai_model == DEFAULT_OPENAI_MODEL
    assert cfg.docs_mcp_url == DEFAULT_DOCS_MCP_URL
    assert cfg.workspace_mcp_url == DEFAULT_WORKSPACE_MCP_URL
    assert cfg.workspace_enabled is False

    custom = AgentConfig.from_env(
        {
            "OPENAI_API_KEY": "example-key",
            "OPENAI_MODEL": "gpt-5.4",
            "ZUMPO_MCP_ACCESS_TOKEN": "zmcp_at_example_token_123",
            "MAX_TOOL_CALLS": "5",
        }
    )
    assert custom.openai_model == "gpt-5.4"
    assert custom.workspace_enabled is True
    assert custom.max_tool_calls == 5


def test_config_rejects_static_api_key_for_hosted_mcp() -> None:
    with pytest.raises(ConfigurationError, match="Static REST API keys"):
        AgentConfig.from_env({"ZUMPO_MCP_ACCESS_TOKEN": "sk_live_not_allowed_on_mcp"})


def test_config_enforces_https_or_loopback_urls() -> None:
    with pytest.raises(ConfigurationError, match="must use https://"):
        AgentConfig.from_env({"ZUMPO_MCP_URL": "http://api.example.com/mcp"})

    local_cfg = AgentConfig.from_env({"ZUMPO_MCP_URL": "http://127.0.0.1:4000/mcp/"})
    assert local_cfg.workspace_mcp_url == "http://127.0.0.1:4000/mcp"


def test_pkce_s256_matches_rfc7636_vector() -> None:
    # RFC 7636 Appendix B test vector
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    pair = generate_pkce_pair(verifier)
    assert pair.method == "S256"
    assert pair.code_verifier == verifier
    assert pair.code_challenge == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_canonical_resource_uri_validation() -> None:
    assert canonical_resource_uri("https://api.zumpo.io/mcp/") == "https://api.zumpo.io/mcp"
    with pytest.raises(ConfigurationError, match="query string"):
        canonical_resource_uri("https://api.zumpo.io/mcp?foo=1")


def test_full_oauth_2_1_discovery_dcr_and_token_lifecycle() -> None:
    seen_requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, str(request.url)))
        if request.url.path == "/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(
                200,
                json={
                    "resource": "https://api.zumpo.io/mcp",
                    "authorization_servers": ["https://api.zumpo.io"],
                    "bearer_methods_supported": ["header"],
                },
            )
        if request.url.path == "/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://api.zumpo.io",
                    "authorization_endpoint": "https://api.zumpo.io/oauth/authorize",
                    "token_endpoint": "https://api.zumpo.io/oauth/token",
                    "registration_endpoint": "https://api.zumpo.io/oauth/register",
                    "revocation_endpoint": "https://api.zumpo.io/oauth/revoke",
                    "code_challenge_methods_supported": ["S256"],
                    "token_endpoint_auth_methods_supported": ["none"],
                },
            )
        if request.url.path == "/oauth/register":
            payload = json.loads(request.content.decode("utf-8"))
            assert payload["token_endpoint_auth_method"] == "none"
            assert payload["redirect_uris"] == ["http://127.0.0.1:8765/callback"]
            return httpx.Response(
                201,
                json={
                    "client_id": "zmcp_c_12345",
                    "registration_access_token": "zmcp_rat_999",
                    "registration_client_uri": "https://api.zumpo.io/oauth/register/zmcp_c_12345",
                },
            )
        if request.url.path == "/oauth/token":
            form = parse_qs(request.content.decode("utf-8"))
            assert form["resource"] == ["https://api.zumpo.io/mcp"]
            if form["grant_type"] == ["authorization_code"]:
                assert form["code"] == ["zmcp_ac_once"]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "zmcp_at_first",
                        "refresh_token": "zmcp_rt_first",
                        "token_type": "Bearer",
                        "expires_in": 3600,
                    },
                )
            assert form["grant_type"] == ["refresh_token"]
            assert form["refresh_token"] == ["zmcp_rt_first"]
            return httpx.Response(
                200,
                json={
                    "access_token": "zmcp_at_second",
                    "refresh_token": "zmcp_rt_second",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                },
            )
        if request.url.path == "/oauth/revoke":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"error": "not_found"})

    async def scenario() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            oauth = ZumpoOAuthClient("https://api.zumpo.io/mcp", http_client=http_client)
            metadata = await oauth.discover()
            assert metadata.resource == "https://api.zumpo.io/mcp"

            reg = await oauth.register_public_client(
                metadata, redirect_uri="http://127.0.0.1:8765/callback"
            )
            assert reg.client_id == "zmcp_c_12345"

            pkce = generate_pkce_pair()
            auth_url = oauth.build_authorization_url(
                metadata,
                client_id=reg.client_id,
                redirect_uri="http://127.0.0.1:8765/callback",
                pkce=pkce,
                state="csrf-state-1",
            )
            parsed = urlparse(auth_url)
            params = parse_qs(parsed.query)
            assert params["code_challenge_method"] == ["S256"]
            assert params["resource"] == ["https://api.zumpo.io/mcp"]
            assert params["state"] == ["csrf-state-1"]

            tokens = await oauth.exchange_code(
                metadata,
                client_id=reg.client_id,
                code="zmcp_ac_once",
                redirect_uri="http://127.0.0.1:8765/callback",
                code_verifier=pkce.code_verifier,
            )
            assert tokens.access_token == "zmcp_at_first"
            assert tokens.refresh_token == "zmcp_rt_first"

            rotated = await oauth.refresh_access_token(
                metadata,
                client_id=reg.client_id,
                refresh_token=tokens.refresh_token or "",
            )
            assert rotated.access_token == "zmcp_at_second"
            assert rotated.refresh_token == "zmcp_rt_second"

            await oauth.revoke_token(metadata, client_id=reg.client_id, token=rotated.access_token)

    asyncio.run(scenario())
    assert len(seen_requests) == 6
