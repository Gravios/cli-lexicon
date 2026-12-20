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
# Python 3.9 / 3.10: no tomllib, the tomli backport instead (pyproject's dependency there)
import subprocess  # noqa: E402

code = ("import sys; sys.modules['tomllib'] = None; import cli_lexicon, cli_lexicon._toml as t; "
        "print(t.tomllib.__name__, len(cli_lexicon.load()['verbs']))")
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                   env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src")})
try:
    import tomli  # noqa: F401
    ok(r.returncode == 0 and r.stdout.startswith("tomli "), "without tomllib (Python < 3.11): tomli reads the lexicon")
except ImportError:
    ok("tomli" in r.stderr, "without tomllib and tomli: the error names tomli (install it to run this check)")
# doctor: Python 3.9 is enough (requires-python), so 3.9 and 3.10 are not a problem
code = ("import sys, io, json; from contextlib import redirect_stdout; sys.version_info = (3, 9, 0); "
        "import cli_lexicon.cli as c; b = io.StringIO()\n"
        "with redirect_stdout(b): rc = c.main(['doctor', '--json'])\n"
        "d = json.loads(b.getvalue()); print(rc, [x['level'] for x in d['checks'] if x['what'].startswith('Python')])")
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                   env={**os.environ, "PYTHONPATH": os.path.join(ROOT, "src")})
ok(r.stdout.split() == ["0", "['ok']"], f"doctor on Python 3.9: ok, exit 0 ({r.stdout.strip() or r.stderr[-200:]})")
print(f"test_files: {'PASS' if not fails else 'FAIL'} ({fails} failed)")
sys.exit(1 if fails else 0)
