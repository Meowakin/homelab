# traefik

## What it does

The front door for the homelab's web pages. A browser opens
`https://<site>.<domain>`, and Traefik passes the request to the right service.
It adds HTTPS, and a login for pages that have none of their own.

| Site | Goes to | Login |
| --- | --- | --- |
| `jaeger.<domain>` | [Jaeger](jaeger.md)'s web page | Shared login |
| `whisper.<domain>` | [Whisper](whisper.md)'s API | Whisper's own tokens |
| `traefik.<domain>` | Traefik's own dashboard, read-only | Shared login |

## Where it runs

trixie, stack `stacks/traefik/` → `/opt/stacks/traefik/`, deployed by
`ansible/traefik.yml`. One container, `traefik` (pinned), on the host network.

| Address | What |
| --- | --- |
| `traefik_bind_addr`, port 443 | HTTPS, for the addresses in `firewall_https_allowed_sources` |
| `127.0.0.1:8082` | Health check only |

There is no plain HTTP: port 80 stays closed, so addresses need `https://`.

## Configuration

- `stacks/traefik/routes/routes.yml`: which name goes to which service. Traefik
  picks up changes without a restart.
- `stacks/traefik/docker-compose.yml`: everything else, as commented flags.
- Inventory: `traefik_bind_addr`, `traefik_login_user`, `traefik_acme_staging`
  and `firewall_https_allowed_sources`.
- **Names:** [CoreDNS](coredns.md) on trixie points every name under
  `homelab_domain` to Traefik. There is no public record for them.
- **Certificate:** one wildcard certificate from Let's Encrypt, renewed by
  Traefik. Let's Encrypt checks a temporary public DNS record that Traefik adds
  at Cloudflare, so nothing at home has to be reachable from the internet.
- **Time limit:** `readtimeout` in the compose file is how long a request may
  take to arrive. It has to fit the longest voice note on slow Wi-Fi. How long
  the answer takes isn't limited.

## Secrets

From 1Password, written to files only root can read:

- `cloudflare_dns_token`: reads and edits DNS for the one domain. Used for the
  certificate only.
- `traefik_login_password`: only a hash of it is stored on trixie.
- `homelab_domain`: what the sites' names end in. Not secret, but kept out of
  this public repo.

The certificate's private key is in `acme/` in the stack folder. It isn't
backed up: Traefik requests a new certificate if it is lost.

## Depends on

Docker on trixie, CoreDNS for the names, and Cloudflare and Let's Encrypt for
renewals. If Traefik is down, the services behind it keep running but can't be
opened by name.

## Telemetry and health

**In Honeycomb**

- **Dataset `traefik`**: two spans per request, one for its arrival and one for
  the call to the service behind it. The service's own span joins the same
  trace. Headers are not recorded, and the values of query parameters are
  hidden.
- Requests to Traefik's own dashboard send no spans or metrics. Traefik leaves
  its internal pages out by default (`addInternals`).
- A request without the right password gets status 401 and is marked as an
  error. The first visit in a browser always causes one.
- **Dataset `metrics`**: requests and durations per service, and when the
  certificate expires (`traefik_tls_certs_not_after`). The container's CPU,
  memory and Docker health come through `docker_stats`.

**Only on trixie**

- Its log: `docker compose logs traefik` in the stack folder. Certificate
  problems show up here.

## Operating it

- **Add a site:** copy the `jaeger` router and service in `routes.yml`, change
  the names and address, and run the playbook. DNS and the certificate already
  cover it. Leave out `middlewares: [login]` only if the service has its own
  login.
- **First deploy, or after changing certificate settings:** run with
  `-e traefik_acme_staging=true` first. This uses Let's Encrypt's test server,
  so mistakes don't count against its limits. Browsers warn about test
  certificates. Then run it again without the option.
- **Change the password or token:** edit it in 1Password and rerun the
  playbook.
- **A name doesn't open, but the playbook succeeds:** check that the device
  uses trixie for DNS (see [coredns](coredns.md)).

## Decisions

[0041](../decisions/0041-traefik-as-the-https-front-door.md),
[0042](../decisions/0042-local-dns-on-trixie-with-coredns.md),
[0043](../decisions/0043-whisper-only-through-traefik.md),
[0007](../decisions/0007-secrets-in-1password.md),
[0008](../decisions/0008-host-network-and-nftables-instead-of-published-ports.md),
[0032](../decisions/0032-docker-health-checks-every-60-seconds.md),
[0034](../decisions/0034-service-graph-from-the-collector.md),
[0040](../decisions/0040-jaeger-for-local-traces.md)
