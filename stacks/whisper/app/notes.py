"""Voice-note inbox: upload now, transcribe in the background, collect later.

Why this exists: the iPhone shortcut shouldn't wait ~10 s for a transcript it
doesn't read anyway. It uploads the recording, gets "202 Accepted" back in under
a second, and is done. This module saves the recording to disk first (so an
accepted note survives a crash or reboot), transcribes the queue one note at a
time in a background thread, and holds each transcript until the notes repo's
hourly "collect transcripts" workflow fetches it and confirms (acks) that it is
committed. Then the audio and transcript move to archive/, which keeps them for
good: a note can be re-transcribed without the phone, and the recordings double
as a test set if another transcription engine is ever worth comparing.

Each note moves through folders under the data directory (a host folder mounted
read-write into the container):

    incoming/   partial uploads (renamed into pending/ once fully written)
    pending/    <name>.<ext> audio waiting for transcription (+ <name>.prompt)
    ready/      <name>.<ext> audio + <name>.txt transcript, waiting for collection
    failed/     <name>.<ext> audio + <name>.error that couldn't be transcribed
    archive/yyyy-MM/  <name>.<ext> audio + <name>.txt transcript as committed
    collected.log  names already collected, so a resent upload isn't duplicated

A rename within one filesystem is atomic, so a note is always in exactly one
folder, even if the container stops halfway through.

<name> is the note's timestamp from the phone, yyyy-MM-dd_HHmmss: the same name
the notes repo uses for voice-notes/<name>.md.
"""

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import BinaryIO, Callable

log = logging.getLogger("whisper")

# The notes repo's filename contract, also used as the inbox's key. Anything
# else is rejected, which also rules out path tricks like "../".
NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
EXT_RE = re.compile(r"^[a-z0-9]{1,5}$")


class Inbox:
    def __init__(self, data_dir: str, transcribe: Callable[[str, str], dict],
                 max_bytes: int, span: Callable):
        self.root = Path(data_dir)
        self.dirs = {d: self.root / d for d in ("incoming", "pending", "ready", "failed")}
        for d in self.dirs.values():
            d.mkdir(parents=True, exist_ok=True)
        self.collected_log = self.root / "collected.log"
        self.collected_log.touch(exist_ok=True)
        self.transcribe = transcribe  # (audio_path, prompt) -> {"text", "audio_seconds", ...}
        self.max_bytes = max_bytes
        self.span = span
        # One lock for every move between folders, so the worker, uploads and
        # acks never race on the same note.
        self.lock = threading.Lock()
        self.wake = threading.Event()
        # Partial uploads from before a crash are useless: the phone got an
        # error, not a 202, so nothing was promised. Clear them out.
        for leftover in self.dirs["incoming"].iterdir():
            leftover.unlink(missing_ok=True)

    # --- helpers ---------------------------------------------------------------
    def _audio(self, folder: str, name: str) -> Path | None:
        for p in self.dirs[folder].glob(f"{name}.*"):
            if p.suffix not in (".txt", ".error", ".prompt"):
                return p
        return None

    def _collected(self, name: str) -> bool:
        return name in self.collected_log.read_text().split()

    def counts(self) -> dict:
        return {
            "pending": sum(1 for p in self.dirs["pending"].iterdir() if p.suffix != ".prompt"),
            "ready": len(list(self.dirs["ready"].glob("*.txt"))),
            "failed": len(list(self.dirs["failed"].glob("*.error"))),
        }

    def stats(self) -> dict:
        """Sizes of everything on disk, for /healthz. Numbers only: no note
        names or text, since /healthz needs no token. Walking a few thousand
        files is a few milliseconds, cheap enough for every health check."""
        def folder(path: Path, pattern: str = "*") -> dict:
            files = [p for p in path.glob(pattern) if p.is_file()]
            return {"files": len(files), "bytes": sum(p.stat().st_size for p in files)}

        out = {name: folder(path) for name, path in self.dirs.items()}
        out["notes"] = self.counts()
        # How long the oldest note has waited for transcription: should stay
        # near zero; a growing number means the worker is stuck.
        waiting = [p.stat().st_mtime for p in self.dirs["pending"].iterdir() if p.suffix != ".prompt"]
        out["pending"]["oldest_seconds"] = round(time.time() - min(waiting)) if waiting else 0
        archive = self.root / "archive"
        out["archive"] = folder(archive, "*/*")
        out["archive"]["notes"] = len(list(archive.glob("*/*.txt")))
        out["archive"]["months"] = sum(1 for p in archive.glob("*") if p.is_dir())
        out["collected_total"] = len(self.collected_log.read_text().split())
        return out

    # --- upload (phone) --------------------------------------------------------
    def accept(self, name: str, filename: str | None, stream: BinaryIO, prompt: str) -> str:
        """Save an upload into pending/. Returns "accepted" or "duplicate"."""
        if not NAME_RE.match(name):
            raise ValueError("name must look like yyyy-MM-dd_HHmmss")
        ext = (Path(filename or "").suffix.lstrip(".").lower() or "audio")
        if not EXT_RE.match(ext):
            ext = "audio"

        # Write to incoming/ under a random name first, then rename. The note
        # only "exists" once the whole file is on disk.
        tmp = self.dirs["incoming"] / uuid.uuid4().hex
        size = 0
        with open(tmp, "wb") as out:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > self.max_bytes:
                    out.close()
                    tmp.unlink(missing_ok=True)
                    raise OverflowError("file too large")
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())  # on disk before we answer 202

        with self.lock:
            # The phone may resend after a dropped connection. Same name = same
            # note, so keep the first copy and say so instead of duplicating it.
            if any(self._audio(f, name) for f in ("pending", "ready", "failed")) or self._collected(name):
                tmp.unlink(missing_ok=True)
                return "duplicate"
            if prompt.strip():
                (self.dirs["pending"] / f"{name}.prompt").write_text(prompt.strip())
            tmp.rename(self.dirs["pending"] / f"{name}.{ext}")
        self.wake.set()
        log.info(json.dumps({"event": "note_accepted", "name": name, "bytes": size}))
        return "accepted"

    # --- background worker -----------------------------------------------------
    def start(self) -> None:
        threading.Thread(target=self._run, name="notes-worker", daemon=True).start()

    def _next_pending(self) -> tuple[str, Path] | None:
        audio = sorted(p for p in self.dirs["pending"].iterdir() if p.suffix != ".prompt")
        return (audio[0].stem, audio[0]) if audio else None

    def _run(self) -> None:
        while True:
            item = self._next_pending()
            if item is None:
                # Sleep until an upload arrives (or check again in a minute).
                self.wake.wait(timeout=60)
                self.wake.clear()
                continue
            name, audio = item
            prompt_file = self.dirs["pending"] / f"{name}.prompt"
            prompt = prompt_file.read_text() if prompt_file.exists() else ""
            started = time.monotonic()
            with self.span("transcribe_note") as s:
                try:
                    result = self.transcribe(str(audio), prompt)
                except Exception as exc:  # undecodable audio, mostly
                    with self.lock:
                        (self.dirs["failed"] / f"{name}.error").write_text(f"{type(exc).__name__}: {exc}\n")
                        audio.rename(self.dirs["failed"] / audio.name)
                        prompt_file.unlink(missing_ok=True)
                    log.info(json.dumps({"event": "note_failed", "name": name,
                                         "error": type(exc).__name__}))
                    if s is not None:
                        s.set_attribute("whisper.note_status", "failed")
                    continue

                # The notes contract is one plain-text string per note, so fold
                # any line breaks into spaces.
                text = " ".join(result["text"].split()) or "(Whisper heard no speech in this recording.)"
                with self.lock:
                    tmp = self.dirs["ready"] / f".{name}.txt.tmp"
                    tmp.write_text(text + "\n")
                    audio.rename(self.dirs["ready"] / audio.name)
                    tmp.rename(self.dirs["ready"] / f"{name}.txt")
                    prompt_file.unlink(missing_ok=True)
                info = {"name": name, "audio_seconds": result["audio_seconds"],
                        "seconds": round(time.monotonic() - started, 2), "chars": len(text)}
                # The transcript itself is never logged or sent as telemetry.
                log.info(json.dumps({"event": "note_transcribed", **info}))
                if s is not None:
                    s.set_attribute("whisper.note_status", "ready")
                    for key, value in info.items():
                        s.set_attribute(f"whisper.{key}", value)

    # --- collection (notes repo workflow) ----------------------------------------
    def ready(self) -> list[dict]:
        notes = []
        for txt in sorted(self.dirs["ready"].glob("*.txt")):
            notes.append({"name": txt.stem, "text": txt.read_text().strip()})
        return notes

    def ack(self, names: list[str]) -> list[str]:
        """Archive notes the workflow has committed. Returns the names moved."""
        done = []
        with self.lock:
            for name in names:
                if not NAME_RE.match(name):
                    continue
                txt = self.dirs["ready"] / f"{name}.txt"
                if not txt.exists():
                    continue
                with open(self.collected_log, "a") as f:
                    f.write(name + "\n")
                # Keep, don't delete: archive/<yyyy-MM>/ (from the name) keeps
                # any one folder small. Same filesystem, so these are renames.
                month = self.root / "archive" / name[:7]
                month.mkdir(parents=True, exist_ok=True)
                audio = self._audio("ready", name)
                if audio:
                    audio.rename(month / audio.name)
                txt.rename(month / txt.name)
                done.append(name)
        if done:
            log.info(json.dumps({"event": "notes_archived", "count": len(done)}))
        return done
