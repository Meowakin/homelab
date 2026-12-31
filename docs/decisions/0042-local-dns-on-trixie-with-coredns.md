# 0042. DNS for the home network on trixie, with CoreDNS

- **Status:** Accepted
- **Date:** 2026-12-31
- **Sources:** #7, #3, and the owner's request for local DNS managed as code

## Context

Traefik ([0041](0041-traefik-as-the-https-front-door.md)) chooses a site by its
name, so devices at home have to resolve those names to trixie. The owner
wanted DNS at home anyway (#3), and defined in this repo.

## Decision

- Run **CoreDNS** on trixie. It answers names under `homelab_domain` and
  forwards the rest.
- Forward to **Cloudflare's public DNS over TLS**, so the internet provider
  can't read the lookups **(inferred)**.
- Start with **chosen devices** instead of the whole home: the desktop for the
  sites' names only, and the phone on the home Wi-Fi. A problem on trixie then
  can't take down everyone's internet **(inferred)**.

## Alternatives considered

- **The router's DNS:** already there, but it isn't managed as code.
- **A public DNS record pointing to trixie's home address:** nothing to run,
  but the address becomes public and some routers block such names.
- **dnsmasq:** a Debian package and just as small, but it has no metrics
  endpoint for the collector.
- **Pi-hole or AdGuard Home:** add ad blocking, but are mostly managed through
  a web page, and managing everything as code is a high priority.
- **mDNS (#3):** gives trixie a `.local` name, but not one for each site, and a
  public certificate can't cover `.local`.

## Consequences

- The phone depends on trixie for DNS while on the home Wi-Fi. If trixie is
  down, set the phone's DNS back to Automatic.
- Cloudflare sees the lookups that trixie forwards. Changing `dns_upstreams`
  and `dns_upstream_tls_name` moves them to another provider.
- Setting up each device is manual.
