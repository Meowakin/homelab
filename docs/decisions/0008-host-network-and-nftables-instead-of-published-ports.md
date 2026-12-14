# 0008. LAN services use the host network and nftables allowlists, not Docker-published ports

- **Status:** Accepted
- **Date:** 2026-12-07 (PR #28, closes #18; Whisper followed in PR #23)
- **Sources:** PR #13 security notes, #18, PR #28, PR #23, `ansible/hardening.yml`

## Context

Docker-published ports are routed past the host's input chain, so a firewall
rule can't restrict them (PR #13 noted this for `ufw`). The OTLP receivers
had no authentication, so anyone who could reach them could send telemetry
on the homelab's Honeycomb key (#18).

## Decision

- Anything that must be reachable from the LAN runs with
  `network_mode: host` and binds to an address from the inventory. Then the
  nftables input chain (0004) decides who connects, through per-service
  source allowlists in `vars.yml`:
  - `firewall_otlp_allowed_sources`: OTLP 4317/4318 (today: the desktop).
  - `firewall_whisper_allowed_sources`: Whisper 9000 (the home subnet,
    because the iPhone's Wi-Fi address changes; the bearer token keeps other
    devices out).
- Anything local-only is published on `127.0.0.1` only (Ollama, the Docker
  socket proxy, the collector's own metrics).

## Alternatives considered

- `DOCKER-USER` chain rules, or authentication on the receiver (#18).
  Host networking won because the collector needed the host network anyway
  for correct `host_metrics` (0010) **(the reuse for Whisper is stated in
  PR #23)**.

## Consequences

- nftables matches IPs, so allowlisted hosts need DHCP reservations (#11).
- A container in a bridge network that sends to the host's IP is blocked too.
- Adding a LAN-facing service means a firewall rule and an allowlist variable.
