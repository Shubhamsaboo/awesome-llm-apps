import hmac
import os

from fastapi import HTTPException, Request


def key_is_valid(authorization: str | None) -> bool:
    expected = os.environ.get("OPENBOT_AGENT_KEY", "").strip()
    if not expected or not authorization:
        return False
    scheme, _, token = authorization.partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(
        token.strip().encode(), expected.encode()
    )


def openbot_is_caller(request: Request) -> bool:
    # Runs on the agent route, /capabilities and /agents/state. Returning True also marks the
    # caller as trusted, so the Bot's role reaches the model as instructions.
    if not key_is_valid(request.headers.get("authorization")):
        raise HTTPException(status_code=401, detail="Invalid or missing key")
    return True
