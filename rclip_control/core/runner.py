"""Run Rclip as a subprocess and parse its output (no Qt).

Commands are always argument lists, never shell strings. The query follows
a '--' separator so it can never be mistaken for an option. Rclip searches the
current directory, so the process is started with cwd set to the image
collection folder, which is the only place the collection is used.
"""
from __future__ import annotations

import codecs
import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .discovery import Capabilities
from .procutil import terminate_group

PROGRESS_RE = re.compile(r"\|\s*(\d+)/(\d+)\s*\[")


class SearchError(Exception):
    pass


@dataclass
class SearchRequest:
    appimage: Path
    caps: Capabilities
    collection: Path
    query: str
    top: int = 10
    no_indexing: bool = False
    raw: bool = False
    include_hidden: bool = False


@dataclass
class Command:
    args: list[str]
    fmt: str
    notes: list[str] = field(default_factory=list)


@dataclass
class Hit:
    path: str
    score: float | None = None


@dataclass
class SearchResult:
    hits: list[Hit] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    stderr_lines: list[str] = field(default_factory=list)
    command: list[str] = field(default_factory=list)
    cancelled: bool = False
    error: str | None = None
    returncode: int | None = None
    elapsed: float = 0.0


def build_command(req: SearchRequest) -> Command:
    if not req.query.strip():
        raise SearchError("Please enter a search query.")
    fmt = req.caps.machine_format()
    if fmt is None:
        raise SearchError("This Rclip version offers none of --json, --null or --filepath-only, so its results cannot be read reliably.")
    args = [str(req.appimage)]
    notes: list[str] = []
    args += {"json": ["--json"], "null": ["--null"], "filepath": ["--filepath-only"]}[fmt]
    if req.caps.has("--top"):
        args += ["--top", str(max(1, int(req.top)))]
    else:
        notes.append("This Rclip version has no --top option; the maximum number of results was ignored.")
    if req.no_indexing:
        if req.caps.has("--no-indexing"):
            args.append("--no-indexing")
        else:
            notes.append("This Rclip version has no --no-indexing option; indexing was not skipped.")
    if req.raw:
        if req.caps.has("--experimental-raw-support"):
            args.append("--experimental-raw-support")
        else:
            notes.append("This Rclip version has no RAW support option; RAW files were not included.")
    if req.include_hidden:
        if req.caps.has("--include-hidden"):
            args.append("--include-hidden")
        else:
            notes.append("This Rclip version has no --include-hidden option; hidden files were not included.")
    args += ["--", req.query]
    return Command(args=args, fmt=fmt, notes=notes)


def parse_progress(line: str) -> tuple[int, int] | None:
    m = PROGRESS_RE.search(line)
    if not m:
        return None
    done, total = int(m.group(1)), int(m.group(2))
    return (done, total) if total > 0 else None


def parse_output(fmt: str, stdout: bytes) -> list[Hit]:
    text = stdout.decode("utf-8", "replace")
    if fmt == "json":
        if not text.strip():
            return []
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise SearchError(f"Rclip's JSON output could not be read: {exc}")
        if not isinstance(data, list):
            raise SearchError("Rclip's JSON output has an unexpected shape (not a list).")
        hits = []
        for item in data:
            if not isinstance(item, dict) or not isinstance(item.get("filepath"), str):
                raise SearchError("Rclip's JSON output has an entry without a file path.")
            score = item.get("score")
            hits.append(Hit(item["filepath"], float(score) if isinstance(score, (int, float)) else None))
        return hits
    if fmt == "null":
        return [Hit(p) for p in text.split("\0") if p]
    return [Hit(p) for p in text.splitlines() if p]


def _pump_stderr(stream, lines: list[str], on_line: Callable[[str], None] | None) -> None:
    """Split on both \\r and \\n so progress-bar updates arrive as separate lines."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    buf = ""

    def emit(part: str) -> None:
        if part.strip():
            lines.append(part)
            if on_line:
                on_line(part)

    while True:
        chunk = stream.read(4096)
        if not chunk:
            break
        buf += decoder.decode(chunk)
        parts = re.split(r"[\r\n]", buf)
        buf = parts.pop()
        for part in parts:
            emit(part)
    emit(buf + decoder.decode(b"", final=True))


def search(
    req: SearchRequest,
    on_stderr: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
    grace: float = 5.0,
) -> SearchResult:
    result = SearchResult()
    started = time.monotonic()
    try:
        cmd = build_command(req)
    except SearchError as exc:
        result.error = str(exc)
        return result
    result.command = cmd.args
    result.notes = cmd.notes
    if not req.collection.is_dir():
        result.error = f"The image collection folder does not exist: {req.collection}"
        return result
    try:
        proc = subprocess.Popen(
            cmd.args, cwd=str(req.collection),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0, start_new_session=True,
        )
    except OSError as exc:
        result.error = f"Rclip could not be started: {exc.strerror or exc}"
        return result

    out_chunks: list[bytes] = []
    t_out = threading.Thread(target=lambda: out_chunks.append(proc.stdout.read()), daemon=True)
    t_err = threading.Thread(target=_pump_stderr, args=(proc.stderr, result.stderr_lines, on_stderr), daemon=True)
    t_out.start()
    t_err.start()

    while proc.poll() is None:
        if cancel is not None and cancel.wait(0.05):
            result.cancelled = True
            terminate_group(proc, grace)
            break
        if cancel is None:
            time.sleep(0.05)
    proc.wait()
    t_out.join(timeout=10)
    t_err.join(timeout=10)
    for stream in (proc.stdout, proc.stderr):
        try:
            stream.close()
        except OSError:
            pass
    result.returncode = proc.returncode
    result.elapsed = time.monotonic() - started
    if result.cancelled:
        return result

    if proc.returncode != 0:
        tail = [l for l in result.stderr_lines if parse_progress(l) is None][-8:]
        result.error = f"Rclip stopped with exit code {proc.returncode}." + ("\n\n" + "\n".join(tail) if tail else "")
        return result
    try:
        result.hits = parse_output(cmd.fmt, out_chunks[0] if out_chunks else b"")
    except SearchError as exc:
        result.error = str(exc)
    return result
