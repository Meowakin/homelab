# 0043. Reach Whisper only through Traefik

- **Status:** Accepted
- **Date:** 2026-12-31
- **Sources:** #7, [0041](0041-traefik-as-the-https-front-door.md)

## Context

The phone sent voice notes and its token to Whisper over plain HTTP, on a port
of its own. Traefik now gives web pages on the home network a name and HTTPS
([0041](0041-traefik-as-the-https-front-door.md)).

## Decision

- Whisper listens on **loopback only**, and its firewall rule is gone. The
  phone uses `https://whisper.<domain>`.
- **No shared login** in front of it. Whisper checks its own tokens, and the
  phone can't send a login and a token in the same request.
- The notes runner keeps calling Whisper **directly**. It runs on trixie, so
  nothing crosses the network, and collecting notes doesn't depend on Traefik
  or DNS.
- Traefik allows **more time for a request to arrive** than its default, which
  would cut off a long recording on slow Wi-Fi.
- In the architecture diagram, the phone is drawn as calling Traefik, which
  calls Whisper. The phone is still recognized by the token it uses
  ([0036](0036-name-more-of-the-diagram-from-telemetry.md)).

## Alternatives considered

- **Keep the old address open as well:** nothing on the phone would have to
  change, but the token could still be sent unencrypted.
- **Send the notes runner through Traefik too:** one address for everything,
  but one more thing that can stop notes from being collected.

## Consequences

- The phone needs both Traefik and trixie's DNS to send a note. If either is
  down, the recording stays in iCloud and can be sent later.
- Each upload is now one trace that starts in Traefik and continues in Whisper.
