---
name: mobile-harness-install
description: Install and bootstrap mobile-harness, then connect it to MobAI's running HTTP API.
---

# mobile-harness install

For first-time install or reconnect. For day-to-day usage, read `SKILL.md`.

## Prerequisite

The MobAI desktop app must be running. It owns the HTTP API at
`http://127.0.0.1:8686/api/v1` that this harness talks to. If MobAI is not
installed, follow the MobAI setup first; this harness is a thin client and does
not bootstrap MobAI itself.

## Install

Clone once into a durable location, then install editable so `mobile-harness`
works from any directory:

```bash
git clone <this-repo> ~/Developer/mobile-harness
cd ~/Developer/mobile-harness
uv tool install -e .
command -v mobile-harness
```

When the agent edits `agent-workspace/agent_helpers.py` or files anything under
`agent-workspace/domain-skills/`, the next `mobile-harness` call picks up the
change automatically - no rebuild.

## Verify

```bash
mobile-harness --doctor
```

Expected output:

```text
mobai api: ok ({...})
device: {id: "...", platform: "ios"|"android", ...}
```

If `mobai api: FAIL` - MobAI is not running or not on `127.0.0.1:8686`. Start
the MobAI app, or set `MOBAI_URL` to a different host.

If `devices: none connected` - connect a device or boot a simulator/emulator then re-run

## Pin a device (optional)

With one device connected, primitives default to it. With multiple:

```bash
export MOBAI_DEVICE=<id>
# or, inside python:
mobile-harness -c 'set_default_device("<id>")'
```

## Register SKILL.md with your agent

So new sessions in any directory pick up the harness instructions:

- **Claude Code**: add `@~/Developer/mobile-harness/SKILL.md` to `~/.claude/CLAUDE.md`.
- **Codex**:

  ```bash
  mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills/mobile-harness"
  ln -sf "$PWD/SKILL.md" "${CODEX_HOME:-$HOME/.codex}/skills/mobile-harness/SKILL.md"
  ```

## Verify the loop

```bash
mobile-harness -c '
open_app("com.apple.Preferences")
wait_for(stable=True, timeout_ms=3000)
print(observe(include=["ui_tree"]))
'
```

If that works, the harness is connected. Read `SKILL.md` next.

## Environment

- `MOBAI_URL` - base URL for MobAI HTTP API (default `http://127.0.0.1:8686/api/v1`).
- `MOBAI_DEVICE` - pin a specific device id; primitives default to it.
- `MOBAI_TIMEOUT` - per-request HTTP timeout in seconds (default 60).
- `MOBAI_AGENT_WORKSPACE` - override the location of `agent-workspace/`
  (default: this repo's `agent-workspace/`).
