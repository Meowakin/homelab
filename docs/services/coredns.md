# coredns

## What it does

DNS for the home network. It answers every name under `homelab_domain` with
[Traefik](traefik.md)'s address, and passes all other lookups to a public DNS
server over an encrypted connection.

## Where it runs

trixie, stack `stacks/coredns/` → `/opt/stacks/coredns/`, deployed by
`ansible/coredns.yml`. One container on the host network, built on trixie from
the pinned `coredns/coredns` image plus a shell for the health check.

| Address | What |
| --- | --- |
| `dns_bind_addr`, port 53 (UDP and TCP) | DNS, for the addresses in `firewall_dns_allowed_sources` |
| `127.0.0.1:9153` | Metrics, for the [collector](otel-collector.md) |

## Configuration

- `stacks/coredns/Corefile`: what it answers itself and what it forwards.
- Inventory: `dns_bind_addr`, `dns_upstreams`, `dns_upstream_tls_name` and
  `firewall_dns_allowed_sources`. The sites' names point to
  `traefik_bind_addr`.
- trixie itself keeps using the router's DNS, so it can still download images
  when CoreDNS is down.

## Secrets

None. `homelab_domain` comes from 1Password because this repo is public.

## Depends on

Docker on trixie, and the servers in `dns_upstreams` for names that aren't
ours. If CoreDNS is down, devices that use it for everything can't open any
website by name.

## Telemetry and health

**In Honeycomb**

- **Dataset `metrics`**: `coredns_*` counts of lookups, answers, errors and
  cache hits, and how long lookups took. They never include the names that were
  looked up.
- The Docker health check looks up one of our own names, so an internet outage
  doesn't make the container unhealthy. The unhealthy-container alert covers
  it.
- No spans: it isn't in the [architecture diagram](../architecture.md).

**Only on trixie**

- Its log: `docker compose logs coredns` in the stack folder. Lookups that fail
  are logged there with their names. Successful ones aren't logged.

## Operating it

Each device has to be told to use it. This is a manual step.

- **Windows desktop:** send only the sites' names to trixie, from an admin
  PowerShell. Everything else keeps using the router, so the desktop doesn't
  depend on trixie:

```
Add-DnsClientNrptRule -Namespace ".<homelab_domain>" -NameServers "<trixie's address>"
```

- **iPhone:** in Settings > Wi-Fi, tap the (i) next to the home network, then
  Configure DNS > Manual, and leave only trixie's address. This applies to that
  network only. All of the phone's lookups at home then go through trixie.
- **Every device at once:** set trixie as the DNS server in the router's DHCP
  settings. Then the whole home depends on trixie for DNS, and trixie needs a
  DNS server of its own that isn't itself.
- **Test it:** `nslookup jaeger.<homelab_domain> <trixie's address>` should
  return Traefik's address.

## Decisions

[0042](../decisions/0042-local-dns-on-trixie-with-coredns.md),
[0041](../decisions/0041-traefik-as-the-https-front-door.md),
[0008](../decisions/0008-host-network-and-nftables-instead-of-published-ports.md),
[0032](../decisions/0032-docker-health-checks-every-60-seconds.md)
