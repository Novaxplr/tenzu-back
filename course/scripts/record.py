"""Run a command, preserving output, UTC times, argv, return code and Git state."""

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

parser = argparse.ArgumentParser()
parser.add_argument("label")
parser.add_argument("command", nargs=argparse.REMAINDER)
args = parser.parse_args()
repo = Path(__file__).resolve().parents[2]
logs = repo / "course" / "records"
logs.mkdir(parents=True, exist_ok=True)
cmd = args.command[1:] if args.command[0] == "--" else args.command
start = dt.datetime.now(dt.timezone.utc).isoformat()
head = subprocess.check_output(
    ["git", "rev-parse", "HEAD"], cwd=repo, text=True
).strip()
status = subprocess.check_output(["git", "status", "--porcelain"], cwd=repo, text=True)
path = logs / f"{args.label}.log"
with path.open("w") as out:
    out.write(
        f"START {start}\nHEAD {head}\nCWD {os.getcwd()}\nARGV {json.dumps(cmd, ensure_ascii=False)}\n"
    )
    out.flush()
    p = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    for line in p.stdout:
        out.write(line)
        out.flush()
        print(line, end="", flush=True)
    rc = p.wait()
    end = dt.datetime.now(dt.timezone.utc).isoformat()
    out.write(f"\nEND {end}\nEXIT_CODE {rc}\n")
meta = dict(
    label=args.label,
    started_at=start,
    finished_at=end,
    argv=cmd,
    cwd=os.getcwd(),
    head=head,
    git_status=status,
    exit_code=rc,
    log_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
)
(logs / f"{args.label}.json").write_text(
    json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
)
sys.exit(rc)
