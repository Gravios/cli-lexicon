"""The `doctor` report of LEXICON.md §2: one line per check (ok / warn / FAIL / info), a summary, exit 1 when
something required failed; `--json` gives the same as {"checks": [...], "problems": n, "warnings": n}."""
from __future__ import annotations

import json
import sys

MARKS = {"ok": "ok  ", "warn": "warn", "fail": "FAIL", "info": "    "}


class Report:
    def __init__(self, out=None, as_json=False):
        self.out = out or sys.stdout
        self.as_json = as_json
        self.checks = []

    def __call__(self, level, what, detail=""):
        if level not in MARKS:
            raise ValueError(f"level {level!r}: one of {', '.join(MARKS)}")
        self.checks.append({"level": level, "what": what, "detail": detail})
        if not self.as_json:
            self.out.write(f"  {MARKS[level]} {what}" + (f": {detail}" if detail else "") + "\n")

    @property
    def fails(self):
        return sum(1 for c in self.checks if c["level"] == "fail")

    @property
    def warns(self):
        return sum(1 for c in self.checks if c["level"] == "warn")

    def finish(self, head=""):
        """Write the summary (or the JSON); the exit code."""
        if self.as_json:
            self.out.write(json.dumps({"head": head, "checks": self.checks, "problems": self.fails,
                                       "warnings": self.warns}, indent=1) + "\n")
        else:
            self.out.write(f"{self.fails} problem(s), {self.warns} warning(s)\n")
        return 1 if self.fails else 0
