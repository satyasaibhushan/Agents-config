## Check reporting health

Run when asked or when a host goes quiet:

1. Check `GET https://hindsight.bhushan.fun/health` (config only; `/api/v1/feedback` confirms DB availability).
2. Compare latest submission timestamps per API key (`Work Laptop`, `Vmockbox`, `DevBox`) to spot silent or expired keys.
3. Probe live bridge auth on Mac, `vmockbox`, and `devbox` by calling `connectRemote()` from `~/.local/share/hindsight-mcp/bridge.mjs` with the Node binary pinned in `~/.local/bin/hindsight-mcp`. Never run `~/.local/bin/hindsight-auth-headers` directly as a shell diagnostic.
4. Check `~/.config/hindsight/mac-agents.token` mtime for upcoming expiry and `~/.config/hindsight/outbox` on each host for stuck files.
5. On an expired token (`401 invalid_token`), request a fresh `feedback:submit` key via `request_secret` (`delivery: "file"`, `url: "https://hindsight.bhushan.fun/tokens"`) and install with mode `0600` (no trailing whitespace).
6. Ask before replaying stuck outbox files. Replay with `~/.local/bin/hindsight-mcp --replay <request_id>`, spaced about 15s apart to stay under the 20 req/min rate limit.
