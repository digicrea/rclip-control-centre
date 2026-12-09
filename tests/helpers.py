"""Test helpers: a stand-in for the Rclip AppImage that mimics the CLI behaviour
observed on the real rclip 4.1.3 (clean JSON on stdout, tqdm-style progress on stderr)."""
from __future__ import annotations

import os
import stat
from pathlib import Path

HELP_TEXT = (Path(__file__).parent / "fixtures" / "rclip_help_4.1.3.txt").read_text()

FAKE_TEMPLATE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
VERSION = @VERSION@
HELP = @HELP@
args = sys.argv[1:]
if "--version" in args or "-v" in args:
    print("rclip " + VERSION); sys.exit(0)
if "--help" in args or "-h" in args:
    print(HELP); sys.exit(0)
fmt = "plain"; query = None; raw = False; hidden = False; skip_index = False; top = 10
i = 0
while i < len(args):
    a = args[i]
    if a == "--":
        query = " ".join(args[i+1:]); break
    elif a == "--json": fmt = "json"
    elif a == "--null": fmt = "null"
    elif a in ("--filepath-only", "-f"): fmt = "filepath"
    elif a in ("--top", "-t"): i += 1; top = int(args[i])
    elif a in ("--no-indexing", "-n"): skip_index = True
    elif a == "--experimental-raw-support": raw = True
    elif a == "--include-hidden": hidden = True
    else: query = a
    i += 1
if os.environ.get("FAKE_FAIL"):
    sys.stderr.write("boom: model could not be loaded\n"); sys.exit(3)
if os.environ.get("FAKE_HANG"):
    child = subprocess.Popen(["sleep", "60"])
    Path(os.environ["FAKE_PIDFILE"]).write_text(str(child.pid))
    sys.stderr.write("checking images\n"); sys.stderr.flush()
    child.wait(); sys.exit(0)
exts = {".jpg", ".jpeg", ".png"} | ({".orf"} if raw else set())
files = []
for root, dirs, names in os.walk("."):
    if not hidden:
        dirs[:] = [d for d in dirs if not d.startswith(".")]
    for n in sorted(names):
        if n.startswith(".") and not hidden: continue
        if Path(n).suffix.lower() in exts:
            files.append(str(Path(os.getcwd()) / root / n))
files = sorted(os.path.normpath(f) for f in files)
if not skip_index:
    sys.stderr.write("checking images in the current directory for changes; use \"--no-indexing\" to skip this\n")
    n = len(files)
    for k in range(1, n + 1):
        sys.stderr.write("\r%3d%%|##########| %d/%d [00:00<00:00, 12.76images/s]" % (100 * k // max(n, 1), k, n))
        sys.stderr.flush(); time.sleep(float(os.environ.get("FAKE_STEP", "0")))
    sys.stderr.write("\n")
if query == "nothing": files = []
files = files[:top]
scores = [round(0.3 - 0.01 * k, 3) for k in range(len(files))]
if fmt == "json":
    print(json.dumps([{"score": s, "filepath": f} for s, f in zip(scores, files)]))
elif fmt == "null":
    sys.stdout.write("".join(f + "\0" for f in files))
else:
    print("\n".join(files))
'''


def make_fake_rclip(path: Path, version: str = "4.1.3", help_text: str | None = None) -> Path:
    body = FAKE_TEMPLATE.replace("@VERSION@", repr(version)).replace(
        "@HELP@", repr(HELP_TEXT if help_text is None else help_text))
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def make_photos(folder: Path, names: list[str]) -> list[Path]:
    out = []
    for n in names:
        p = folder / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        out.append(p)
    return out
