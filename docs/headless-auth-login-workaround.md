# Auth Login Fails on Headless Linux (No Manual Code Entry Fallback)

## Problem

`claude auth login` does not work on headless Linux environments (SSH sessions, remote servers, containers) where a browser cannot be opened locally. While the CLI prints a manual-flow URL, it never reads stdin for the resulting authorization code — so the login flow hangs indefinitely.

The interactive `/login` command handles this correctly by showing a paste prompt after 3 seconds, accepting a `code#state` string from the user. The CLI path does not.

## Root Cause

In `src/cli/handlers/auth.ts:195-206`, the `authURLHandler` callback only writes to stdout:

```typescript
const result = await oauthService.startOAuthFlow(
  async url => {
    process.stdout.write('Opening browser to sign in…\n')
    process.stdout.write(`If the browser didn't open, visit: ${url}\n`)
  },
  ...
)
```

It never calls `oauthService.handleManualAuthCodeInput()`, which is the method that resolves the pending promise when a user manually provides the auth code. The `OAuthService` already fully supports this — the CLI handler just doesn't wire it up.

Meanwhile, `openBrowser()` is called with the automatic-flow URL (which uses `redirect_uri=http://localhost:{port}/callback`), but on headless systems `xdg-open` either doesn't exist or fails silently. The `AuthCodeListener` sits waiting for a localhost redirect that will never come.

## Workaround

You can exploit the `BROWSER` environment variable to intercept the automatic-flow URL and complete the login manually.

### 1. Create a capture script

```bash
#!/bin/bash
# ~/bin/capture-browser.sh
echo "Open this URL in a browser:" >&2
echo "$1" >&2
echo "" >&2
echo "After authenticating, your browser will redirect to a localhost URL." >&2
echo "It will fail to load (since you're remote). Copy the full redirect URL from your browser's address bar and run:" >&2
echo '  curl "<the full localhost redirect URL>"' >&2
```

```bash
chmod +x ~/bin/capture-browser.sh
```

### 2. Run auth login with the custom browser

```bash
BROWSER=~/bin/capture-browser.sh claude auth login
```

### 3. Complete the flow

- Copy the printed URL and open it in a browser on any machine.
- Authenticate normally.
- The browser will redirect to `http://localhost:{port}/callback?code=AUTH_CODE&state=STATE`. Since the browser isn't on the same machine, this page will fail to load.
- Copy the full URL from your browser's address bar.
- On the headless machine, run:

```bash
curl "http://localhost:{port}/callback?code=AUTH_CODE&state=STATE"
```

This hits the `AuthCodeListener` running locally, which captures the code and completes the login.

## Recommended Fix

Modify `authLogin()` in `src/cli/handlers/auth.ts` to read from stdin when the browser doesn't open (or after a timeout), and call `oauthService.handleManualAuthCodeInput()` with the pasted `code#state` value — mirroring what `ConsoleOAuthFlow.tsx` already does in the interactive session. The `OAuthService` already supports this; it just needs to be wired up.
