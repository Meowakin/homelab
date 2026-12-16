# 0023. Server-side (homelab) and user-side (callers) instrumentation, joined by traceparent and shared IDs

- **Status:** Accepted
- **Date:** 2026-12-15
- **Sources:** the homelab instrumentation audit and Blake's review of it
  (2026-12-15), the PR that adds this record (Whisper telemetry, plan step B),
  [0011](0011-observability-conventions.md), [0016](0016-whisper-speech-to-text-service.md)

## Context

The homelab runs services (Whisper, Ollama, the workflow timers) that other
things use: the iPhone shortcut and, above all, the private notes repo, whose
workflows upload, collect and process voice notes. Before this, a voice
note's journey was four unconnected traces in Whisper alone, with nothing
from the caller's side and nothing shared between them, so "what happened to
this note?" couldn't be answered from Honeycomb.

Two questions had to be settled: who instruments what, and how the two sides
are tied together. In Blake's words, the split between homelab "server"
instrumentation and notes "user" instrumentation "is a lot like Datadog's
RUM", and "being able to trace the journey across the user side and the
server side is immensely useful for troubleshooting". On shared IDs: "if I
ever have services talking to other services", consider "what threads can
run between them so we can map the individual journeys across services".

## Decision

- **The homelab instruments everything it runs, from the server side.** A
  service the homelab provides reports what it did for every caller, whoever
  the caller is: Whisper's request and background spans, Ollama through a
  small telemetry proxy (the server emits no OpenTelemetry of its own), and
  the workflow timers' dispatches. This lives in this repo.
- **Each user instruments its own work, from the client side.** The notes
  repo records why it called a service and what it did with the answer (for
  example GenAI spans around its Ollama calls). That lives in the notes repo
  and waits for the notes-as-wide-events work.
- **The two sides are joined two ways:**
  - **`traceparent`** (W3C trace context): a caller that sends the header gets
    the server's spans in its own trace. FastAPI picks it up by itself, so
    Whisper needs no change; the Ollama proxy and the workflow dispatches
    should accept and pass it on.
  - **Shared IDs** that both sides record, for steps that aren't one request,
    such as a note that is uploaded, transcribed later, and collected an hour
    after that. For voice notes the ID is the recording name
    (`yyyy-MM-dd_HHmmss`): Whisper records it as `whisper.note.name`
    (`whisper.note.names` on collection and ack), and the notes repo already
    stores it in each note's `recording` field. The notes repo's hashed note
    ID is a bonus if it ever exists when the ack is sent; it isn't needed.
- **On the server side, one wide event per request.** Where a framework
  already traces requests (FastAPI does since 0.165), the service writes its
  own fields onto that request span instead of a child span, so one row has
  route, status, duration and the service's details. Work that outlives a
  request (a background transcription) is its own root span, with a span link
  back to the request that started it.
- **Neither side sends content.** The secrets and note-content limits in
  AGENTS.md apply on both sides; IDs and names are timestamps, not content.

## Alternatives considered

- **Instrument only the callers** (the common pattern for Ollama, whose
  OpenTelemetry integrations all wrap the client): leaves the homelab blind
  to anything that isn't the notes repo, and to what the server itself did
  (model load, queueing).
- **Instrument only the server:** can't say why a call was made or what was
  done with the result.
- **Join by `traceparent` alone:** works for one request, but a note's
  journey spans hours and several separate requests and runs, so a shared ID
  is needed anyway (inferred from how the inbox works).
- **Whisper computing the notes repo's hashed ID:** two repos would have to
  keep the same hashing recipe in step, and the text Whisper hashes may not
  match what the notes repo hashes. The recording name is already shared.

## Consequences

- New homelab services get server-side spans as part of being built, and
  should accept `traceparent` (the plan's definition of done in AGENTS.md is
  separate work).
- The notes repo's side (sending `traceparent` with dispatches, uploads and
  Ollama calls; GenAI spans) is follow-up work there, after the notes
  migration.
- Queries that follow one note across steps filter on the shared ID
  (`whisper.note.name`, or `whisper.note.names contains`), not on a trace ID.
- Whisper's earlier separate `transcribe` and `healthz` spans are gone; their
  fields are on FastAPI's request spans (`POST /v1/audio/transcriptions`,
  `GET /healthz`). `whisper.status` and `whisper.seconds` are retired in
  favour of `http.response.status_code` and `whisper.transcribe_seconds` /
  `duration_ms`, and `whisper.name` became `whisper.note.name`.
