"""OAuth 2.1 helper (RFC 9728, RFC 8414, RFC 7591, RFC 7636 PKCE S256, RFC 8707).

Supports open Dynamic Client Registration and PKCE S256 authorization against
Zumpo's hosted MCP server (`https://api.zumpo.io/mcp`).

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx

from .config import ConfigurationError, validate_endpoint_url


class OAuthError(RuntimeError):
    """Raised when an OAuth 2.1 discovery, registration, or token call fails."""


@dataclass(frozen=True)
class PKCEPair:
    """RFC 7636 PKCE verifier and S256 challenge."""

    code_verifier: str
    code_challenge: str
    method: str = "S256"


@dataclass(frozen=True)
class OAuthMetadata:
    """Discovered RFC 9728 resource metadata + RFC 8414 authorization server metadata."""

    resource: str
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str | None = None
    revocation_endpoint: str | None = None


@dataclass(frozen=True)
class OAuthClientRegistration:
    """Result of RFC 7591 public client registration."""

    client_id: str
    redirect_uris: tuple[str, ...]
    registration_access_token: str | None = None
    registration_client_uri: str | None = None


@dataclass(frozen=True)
class OAuthTokenResponse:
    """Opaque OAuth 2.1 tokens issued by the MCP authorization server."""

    access_token: str
    token_type: str = "Bearer"
    expires_in: int | None = None
    refresh_token: str | None = None


def generate_pkce_pair(verifier: str | None = None) -> PKCEPair:
    """Generate a RFC 7636 PKCE verifier (43-128 chars) and S256 challenge."""
    if verifier is None:
        verifier = secrets.token_urlsafe(48)
    if not (43 <= len(verifier) <= 128):
        raise ValueError("PKCE code_verifier must be between 43 and 128 characters.")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return PKCEPair(code_verifier=verifier, code_challenge=challenge, method="S256")


def canonical_resource_uri(mcp_url: str) -> str:
    """Normalize an MCP URL to its canonical RFC 8707 resource URI.

    Per Zumpo's OAuth 2.1 contract, `resource` must have no query string, fragment,
    or trailing slash.
    """
    validated = validate_endpoint_url(mcp_url, label="MCP resource URL")
    parsed = urlparse(validated)
    if parsed.query:
        raise ConfigurationError(
            f"Canonical MCP resource URI must not include a query string: {mcp_url!r}"
        )
    return validated


def validate_redirect_uri(uri: str) -> str:
    """Validate an OAuth redirect URI (HTTPS or loopback HTTP only, no fragments)."""
    cleaned = uri.strip()
    if len(cleaned) > 1024:
        raise ConfigurationError("Redirect URI must be at most 1024 characters.")
    return validate_endpoint_url(cleaned, label="redirect_uri")


class ZumpoOAuthClient:
    """Async OAuth 2.1 client for hosted Streamable HTTP MCP servers."""

    def __init__(
        self,
        mcp_url: str = "https://api.zumpo.io/mcp",
        *,
        timeout: float = 20.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.resource_uri = canonical_resource_uri(mcp_url)
        self.timeout = timeout
        self._external_client = http_client

    def _origin(self) -> str:
        parsed = urlparse(self.resource_uri)
        return f"{parsed.scheme}://{parsed.netloc}"

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if self._external_client is not None:
            response = await self._external_client.request(
                method,
                url,
                json=json_body,
                data=data,
                timeout=self.timeout,
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.request(method, url, json=json_body, data=data)

        if response.status_code >= 400:
            detail = response.text.strip()[:400]
            raise OAuthError(f"{method} {url} failed with HTTP {response.status_code}: {detail}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise OAuthError(f"{method} {url} returned invalid JSON.") from exc
        if not isinstance(payload, dict):
            raise OAuthError(f"{method} {url} did not return a JSON object.")
        return payload

    async def discover(self) -> OAuthMetadata:
        """Discover RFC 9728 protected resource metadata and RFC 8414 AS metadata."""
        parsed = urlparse(self.resource_uri)
        origin = self._origin()
        path = parsed.path.rstrip("/")

        resource_candidates = []
        if path:
            resource_candidates.append(f"{origin}/.well-known/oauth-protected-resource{path}")
        resource_candidates.append(f"{origin}/.well-known/oauth-protected-resource")

        prm: dict[str, Any] | None = None
        last_error: Exception | None = None
        for candidate in resource_candidates:
            try:
                prm = await self._request_json("GET", candidate)
                break
            except OAuthError as exc:
                last_error = exc
        if prm is None:
            raise OAuthError(f"OAuth protected resource discovery failed: {last_error}")

        auth_servers = prm.get("authorization_servers")
        if not isinstance(auth_servers, list) or not auth_servers:
            raise OAuthError("Protected resource metadata is missing authorization_servers.")
        as_base = validate_endpoint_url(str(auth_servers[0]), label="authorization_server")
        asm = await self._request_json("GET", f"{as_base}/.well-known/oauth-authorization-server")

        auth_ep = asm.get("authorization_endpoint")
        token_ep = asm.get("token_endpoint")
        issuer = asm.get("issuer")
        if not all(isinstance(x, str) and x for x in (auth_ep, token_ep, issuer)):
            raise OAuthError("Authorization server metadata is missing required endpoints.")

        return OAuthMetadata(
            resource=str(prm.get("resource") or self.resource_uri),
            issuer=issuer,
            authorization_endpoint=auth_ep,
            token_endpoint=token_ep,
            registration_endpoint=asm.get("registration_endpoint"),
            revocation_endpoint=asm.get("revocation_endpoint"),
        )

    async def register_public_client(
        self,
        metadata: OAuthMetadata,
        *,
        client_name: str = "Social Growth MCP Agent",
        redirect_uri: str = "http://127.0.0.1:8765/callback",
    ) -> OAuthClientRegistration:
        """Register a public PKCE client via RFC 7591 Dynamic Client Registration."""
        if not metadata.registration_endpoint:
            raise OAuthError("Authorization server does not expose a registration_endpoint.")
        validated_redirect = validate_redirect_uri(redirect_uri)
        payload = await self._request_json(
            "POST",
            metadata.registration_endpoint,
            json_body={
                "client_name": client_name,
                "redirect_uris": [validated_redirect],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            },
        )
        client_id = payload.get("client_id")
        if not isinstance(client_id, str) or not client_id:
            raise OAuthError("Dynamic client registration did not return client_id.")
        return OAuthClientRegistration(
            client_id=client_id,
            redirect_uris=(validated_redirect,),
            registration_access_token=payload.get("registration_access_token"),
            registration_client_uri=payload.get("registration_client_uri"),
        )

    def build_authorization_url(
        self,
        metadata: OAuthMetadata,
        *,
        client_id: str,
        redirect_uri: str,
        pkce: PKCEPair,
        state: str,
    ) -> str:
        """Build the browser authorization URL with mandatory PKCE S256 and RFC 8707 resource."""
        validated_redirect = validate_redirect_uri(redirect_uri)
        query = urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": validated_redirect,
                "code_challenge": pkce.code_challenge,
                "code_challenge_method": "S256",
                "resource": metadata.resource,
                "state": state,
            }
        )
        return f"{metadata.authorization_endpoint}?{query}"

    async def exchange_code(
        self,
        metadata: OAuthMetadata,
        *,
        client_id: str,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> OAuthTokenResponse:
        """Exchange a single-use authorization code for opaque MCP OAuth tokens."""
        validated_redirect = validate_redirect_uri(redirect_uri)
        payload = await self._request_json(
            "POST",
            metadata.token_endpoint,
            data={
                "grant_type": "authorization_code",
                "code": code.strip(),
                "client_id": client_id,
                "redirect_uri": validated_redirect,
                "code_verifier": code_verifier,
                "resource": metadata.resource,
            },
        )
        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise OAuthError("Token exchange response did not include access_token.")
        return OAuthTokenResponse(
            access_token=access_token,
            token_type=str(payload.get("token_type") or "Bearer"),
            expires_in=payload.get("expires_in") if isinstance(payload.get("expires_in"), int) else None,
            refresh_token=payload.get("refresh_token") if isinstance(payload.get("refresh_token"), str) else None,
        )

    async def refresh_access_token(
        self,
        metadata: OAuthMetadata,
        *,
        client_id: str,
        refresh_token: str,
    ) -> OAuthTokenResponse:
        """Rotate a refresh token (`zmcp_rt_...`) for a fresh access token."""
        payload = await self._request_json(
            "POST",
            metadata.token_endpoint,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token.strip(),
                "client_id": client_id,
                "resource": metadata.resource,
            },
        )
        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise OAuthError("Refresh response did not include access_token.")
        return OAuthTokenResponse(
            access_token=access_token,
            token_type=str(payload.get("token_type") or "Bearer"),
            expires_in=payload.get("expires_in") if isinstance(payload.get("expires_in"), int) else None,
            refresh_token=payload.get("refresh_token") if isinstance(payload.get("refresh_token"), str) else None,
        )

    async def revoke_token(
        self,
        metadata: OAuthMetadata,
        *,
        client_id: str,
        token: str,
    ) -> None:
        """Revoke an access or refresh token via RFC 7009."""
        if not metadata.revocation_endpoint:
            raise OAuthError("Authorization server does not expose a revocation_endpoint.")
        await self._request_json(
            "POST",
            metadata.revocation_endpoint,
            data={"token": token.strip(), "client_id": client_id},
        )
