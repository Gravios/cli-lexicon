#!/usr/bin/env python3
"""test_files.py -- the package's lexicon.toml is the top-level one, and the CLI keeps its own lexicon."""
import filecmp
import io
import os
import sys
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
from cli_lexicon import cli  # noqa: E402

fails = 0


def ok(cond, what):
    global fails
    print(f"  {'ok  ' if cond else 'FAIL'} {what}")
    if not cond:
        fails += 1


ok(filecmp.cmp(os.path.join(ROOT, "lexicon.toml"), os.path.join(ROOT, "src", "cli_lexicon", "lexicon.toml"), shallow=False),
   "src/cli_lexicon/lexicon.toml is a copy of lexicon.toml")
buf = io.StringIO()
with redirect_stdout(buf):
    rc = cli.main(["check", "--entry", "cli_lexicon.cli:build_parser", "--tool", "cli-lexicon"])
ok(rc == 0 and "0 error(s), 0 warning(s)" in buf.getvalue(), "cli-lexicon check on itself: 0 errors, 0 warnings")
buf = io.StringIO()
with redirect_stdout(buf):
    rc = cli.main(["check", "--manifest", os.path.join(ROOT, "examples", "ndm.toml")])
ok(rc == 1 and "no `ndm version`" in buf.getvalue(), "ndm's manifest: the missing core verbs are errors")
buf = io.StringIO()
with redirect_stdout(buf):
    rc = cli.main(["list", "options"])
ok(rc == 0 and "--dry-run" in buf.getvalue() and "-n" in buf.getvalue(), "list options")
print(f"test_files: {'PASS' if not fails else 'FAIL'} ({fails} failed)")
sys.exit(1 if fails else 0)
