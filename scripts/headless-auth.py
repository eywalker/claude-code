#!/usr/bin/env python3
"""
Headless OAuth login for Claude Code.

Performs the full OAuth 2.0 PKCE flow without needing a browser on the local
machine. Prints the auth URL for you to open elsewhere, waits for you to paste
back the code#state from the manual redirect page, exchanges it for tokens,
and feeds the refresh token into `claude auth login` so that Claude Code
stores everything in its keychain as if you'd logged in normally.

Usage:
    python3 scripts/headless-auth.py
"""

import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import urllib.parse
import urllib.request

# ── OAuth constants (prod) ──────────────────────────────────────────────────

CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"
AUTHORIZE_URL = "https://claude.com/cai/oauth/authorize"
TOKEN_URL = "https://platform.claude.com/v1/oauth/token"
MANUAL_REDIRECT_URL = "https://platform.claude.com/oauth/code/callback"

ALL_SCOPES = [
    "user:profile",
    "user:inference",
    "user:sessions:claude_code",
    "user:mcp_servers",
    "user:file_upload",
]


# ── PKCE helpers ─────────────────────────────────────────────────────────────

def base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def generate_code_verifier() -> str:
    return base64url(secrets.token_bytes(32))


def generate_code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64url(digest)


def generate_state() -> str:
    return base64url(secrets.token_bytes(32))


# ── OAuth flow ───────────────────────────────────────────────────────────────

def build_auth_url(code_challenge: str, state: str) -> str:
    params = {
        "code": "true",
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": MANUAL_REDIRECT_URL,
        "scope": " ".join(ALL_SCOPES),
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"


def exchange_code_for_tokens(
    authorization_code: str,
    state: str,
    code_verifier: str,
) -> dict:
    body = json.dumps({
        "grant_type": "authorization_code",
        "code": authorization_code,
        "redirect_uri": MANUAL_REDIRECT_URL,
        "client_id": CLIENT_ID,
        "code_verifier": code_verifier,
        "state": state,
    }).encode("utf-8")

    req = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=15) as resp:
        if resp.status != 200:
            raise RuntimeError(f"Token exchange failed: HTTP {resp.status}")
        return json.loads(resp.read())


def install_via_cli(refresh_token: str, scopes: str) -> None:
    """Run `claude auth login` with the refresh token env vars so it stores
    the tokens in the keychain without needing a browser."""
    env = os.environ.copy()
    env["CLAUDE_CODE_OAUTH_REFRESH_TOKEN"] = refresh_token
    env["CLAUDE_CODE_OAUTH_SCOPES"] = scopes

    result = subprocess.run(
        ["claude", "auth", "login"],
        env=env,
    )
    if result.returncode != 0:
        print("Warning: claude auth login exited with code", result.returncode, file=sys.stderr)


def main() -> None:
    code_verifier = generate_code_verifier()
    code_challenge = generate_code_challenge(code_verifier)
    state = generate_state()

    auth_url = build_auth_url(code_challenge, state)

    print("=" * 60)
    print("Open this URL in any browser to authenticate:")
    print()
    print(auth_url)
    print()
    print("After signing in, you'll be redirected to a page that")
    print('displays a code. Copy the full "code#state" string.')
    print("=" * 60)
    print()

    raw = input("Paste the code#state here: ").strip()
    if "#" not in raw:
        print("Error: expected format is <code>#<state>", file=sys.stderr)
        sys.exit(1)

    authorization_code, returned_state = raw.split("#", 1)

    if returned_state != state:
        print("Error: state mismatch — possible CSRF or you pasted the wrong code", file=sys.stderr)
        sys.exit(1)

    print("Exchanging authorization code for tokens...")
    tokens = exchange_code_for_tokens(authorization_code, state, code_verifier)

    refresh_token = tokens.get("refresh_token")
    scopes = tokens.get("scope", " ".join(ALL_SCOPES))

    if not refresh_token:
        print("Error: no refresh_token in response", file=sys.stderr)
        print("Response:", json.dumps(tokens, indent=2), file=sys.stderr)
        sys.exit(1)

    print("Token exchange successful!")
    print()
    print("Installing tokens via `claude auth login`...")
    install_via_cli(refresh_token, scopes)
    print("Done.")


if __name__ == "__main__":
    main()
