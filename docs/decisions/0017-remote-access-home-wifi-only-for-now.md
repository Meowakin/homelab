# 0017. Remote access to Whisper: home Wi-Fi only for now

- **Status:** Accepted, to be revisited (#32)
- **Date:** 2026-12-07
- **Sources:** PR #23 "Decisions", #32, `stacks/whisper/README.md` "Networking and remote access"

## Context

The iPhone shortcut can only reach Whisper on the home network. Principle 4
says nothing is exposed to the internet.

## Decision

Home Wi-Fi only for now. Away from home the recording stays in iCloud and is
sent later. **Plain WireGuard** is the current favourite and is pinned for a
fuller write-up (#32) before deciding.

## Alternatives considered

| Option | Why not (yet) |
| --- | --- |
| Tailscale | Free, no open ports, but adds an outside account and agent on both ends |
| Plain WireGuard | Needs one UDP port forwarded, key management and possibly dynamic DNS |
| Cloudflare Tunnel | A public URL, which conflicts with principle 4 |

## Consequences

When this changes, write a new record that supersedes this one, and update
the firewall (`wg0` and which services peers can reach).
