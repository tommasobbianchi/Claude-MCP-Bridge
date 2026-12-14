"""Normalise Dynamic Client Registration requests before the MCP SDK sees them.

The SDK's /register handler (mcp 1.26) is stricter than RFC 7591 in two places
that standard OAuth 2.1 clients trip over:

- ``grant_types`` must contain BOTH ``authorization_code`` and ``refresh_token``;
  a client that sends only ``["authorization_code"]`` gets a 400.
- ``scope`` is defaulted only when the key is absent/null; an empty string is
  kept as-is, leaving the client registered with no scope at all.

This middleware rewrites the JSON body of ``POST /register`` so that both cases
land on the SDK's happy path. Everything else — other paths, other methods,
bodies that are not a JSON object — passes through byte-for-byte.

It deliberately does NOT touch ``redirect_uris`` (the SDK and the provider accept
any valid URL, which is what loopback and Google redirect hosts need) and does
NOT rewrite unknown scopes (those still get the SDK's 400).
"""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# A registration document is a few hundred bytes; Gemini Web sends several
# redirect URIs. Anything past this is not a registration — let the SDK reject it.
_MAX_BODY = 64 * 1024


def normalise_registration(doc: object) -> tuple[object, bool]:
    """Return (document, changed). Only a JSON object is ever modified."""
    if not isinstance(doc, dict):
        return doc, False
    changed = False

    # scope: "" / whitespace / null -> absent, so the SDK applies default_scopes.
    if "scope" in doc:
        scope = doc["scope"]
        if scope is None or (isinstance(scope, str) and not scope.strip()):
            del doc["scope"]
            changed = True

    # grant_types: authorization_code without refresh_token -> add refresh_token.
    grants = doc.get("grant_types")
    if (
        isinstance(grants, list)
        and "authorization_code" in grants
        and "refresh_token" not in grants
    ):
        doc["grant_types"] = [*grants, "refresh_token"]
        changed = True

    return doc, changed


class RegisterCompatMiddleware:
    def __init__(self, app: ASGIApp, path: str = "/register") -> None:
        self.app = app
        self.path = path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != self.path
        ):
            await self.app(scope, receive, send)
            return

        # Buffer the body. Every message consumed is kept so it can be replayed
        # untouched if we decide not to rewrite.
        consumed: list[Message] = []
        body = b""
        complete = False
        while True:
            message = await receive()
            consumed.append(message)
            if message["type"] != "http.request":
                break  # disconnect: replay as-is
            body += message.get("body", b"")
            if len(body) > _MAX_BODY:
                break
            if not message.get("more_body", False):
                complete = True
                break

        new_body: bytes | None = None
        if complete:
            try:
                doc, changed = normalise_registration(json.loads(body))
                if changed:
                    new_body = json.dumps(doc).encode()
            except (ValueError, UnicodeDecodeError):
                pass  # not JSON: the SDK answers invalid_client_metadata

        if new_body is None:
            pending = iter(consumed)

            async def replay() -> Message:
                for message in pending:
                    return message
                return await receive()

            await self.app(scope, replay, send)
            return

        headers = [
            (k, v) for k, v in scope["headers"] if k.lower() != b"content-length"
        ]
        headers.append((b"content-length", str(len(new_body)).encode()))
        new_scope = {**scope, "headers": headers}
        sent = False

        async def rewritten() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": new_body, "more_body": False}
            return await receive()

        await self.app(new_scope, rewritten, send)
