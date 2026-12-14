# 0016. Whisper speech-to-text as our own small service with an upload-and-forget inbox

- **Status:** Accepted
- **Date:** 2026-12-07 (PR #23); inbox 2026-12-08 (PR #34)
- **Sources:** PR #23, PR #34 and comments, #35 comment, `stacks/whisper/README.md`

## Context

iPhone voice notes should become text in the notes repo, privately, without
waiting on the phone and without the recordings leaving the house.

## Decision

- **Our own ~200-line FastAPI app** around faster-whisper
  (`large-v3-turbo`, int8, CPU), not a ready-made server image, because those
  usually download weights from third-party mirrors on first start.
- **Weights converted locally** from OpenAI's model, pinned to a commit, in a
  throwaway container on first deploy; mounted read-only, and the container
  runs offline so it cannot fetch weights.
- **OpenAI-shaped API** (`/v1/audio/transcriptions` returns `{"text": ...}`):
  the simplest contract for the iOS shortcut, and a documented format.
- **Upload and forget:** the phone posts to `/v1/notes` and gets `202` once
  the file is synced to disk. A background worker transcribes one note at a
  time; files move `pending → ready/failed` by atomic rename. The notes repo's
  hourly workflow on trixie's runner fetches and acknowledges transcripts.
- **Two tokens:** the phone's can upload and transcribe; the collector's can
  read and acknowledge. A leaked phone token can't read notes. Whisper holds
  no GitHub credential.
- **Keep the recordings** in `archive/yyyy-MM/` after collection, for
  re-runs and as a test set. Nothing prunes or backs it up yet (#35).
- **Least-privilege container:** non-root, read-only filesystem, all
  capabilities dropped, 3 GB memory cap; host network with an nftables
  allowlist (0008).
- **Privacy:** note content is never logged or sent as telemetry; `/healthz`
  is a wide metrics snapshot with numbers only.
- All Python dependencies pinned, including transitive ones (`av` held back
  because a newer release broke `.m4a` decoding).

## Consequences

- Transcripts reach GitHub within the hour; the audio exists only on trixie
  and the phone/iCloud.
- Remote access is limited to home Wi-Fi (0017).
