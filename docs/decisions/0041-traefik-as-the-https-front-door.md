# 0041. Traefik as the HTTPS front door, with a real domain

- **Status:** Accepted
- **Date:** 2026-12-31
- **Sources:** #7, and the owner's choices in the discussion of it

## Context

Jaeger's page has no login and could only be opened through an SSH tunnel
([0040](0040-jaeger-for-local-traces.md)), and more web pages are planned.
Whisper receives voice notes and its token over plain HTTP. Nothing may be
exposed to the internet (principle 4).

## Decision

- Run **Traefik** on trixie as the one way in to web pages from the home
  network. Jaeger is the first site and Whisper is next.
- Keep **routes in a file** in this repo. Traefik gets no access to Docker's
  API.
- Use a **real domain**, with a wildcard certificate from Let's Encrypt through
  a DNS check at Cloudflare. The domain's name stays out of this repo.
- Put the sites **one level down**, like `jaeger.home.example.com`, so the rest
  of the domain stays free for public use later.
- Resolve the names with **DNS on trixie**
  ([0042](0042-local-dns-on-trixie-with-coredns.md)), not with public records.
- Put **one shared login** in front of pages that have none.

## Alternatives considered

- **Caddy:** simpler to configure, and it can issue its own certificates. It
  only records the request it receives, not its call to the service behind it,
  so the architecture diagram
  ([0034](0034-service-graph-from-the-collector.md)) couldn't draw that link.
- **Traefik's Docker discovery:** finds containers from their labels. It needs
  Docker's API, where full access is effectively root and read-only access can
  show secrets in containers' variables.
- **No domain, with `.local` names:** free, but Traefik can't issue trusted
  certificates itself, and every device would need a private root certificate
  installed.
- **nginx, Nginx Proxy Manager, HAProxy, Envoy:** more setup for certificates
  and tracing, configuration kept in a web page, or built for bigger setups.
- **Cloudflare Tunnel:** gives services a public address, against principle 4.

## Consequences

- One more tool, and a small yearly cost for the domain.
- If Traefik is down, every site behind it is too.
- The Cloudflare token on trixie can change the domain's DNS, so it is limited
  to that one domain. It is still needed with local DNS, because Let's Encrypt
  checks a public record.
- A new web page needs a route instead of a firewall rule.
