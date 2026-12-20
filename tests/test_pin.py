"""`cli-lexicon pin [--check]`: a tool's pip pins of cli-lexicon follow its submodule external/cli-lexicon.

A throwaway cli-lexicon repository and a tool that has it as a submodule: unpinned, pinned, the
submodule moved on (not yet added), pinned again, added."""
import io
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from cli_lexicon import cli, pin  # noqa: E402

fails = 0


def ok(cond, what):
    global fails
    print(f"  {'ok  ' if cond else 'FAIL'} {what}")
    if not cond:
        fails += 1


ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(repo, *args):
    # a local path as the submodule's URL: file transport allowed for this test only
    return subprocess.run(["git", "-c", "protocol.file.allow=always", "-C", repo, *args], env=ENV,
                          capture_output=True, text=True, check=True).stdout.strip()


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = cli.main(list(argv))
    return rc, out.getvalue(), err.getvalue()


def read(*parts):
    with open(os.path.join(*parts)) as fh:
        return fh.read()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        lex, tool = os.path.join(tmp, "cli-lexicon"), os.path.join(tmp, "tool")
        for d in (lex, tool):
            os.makedirs(d)
            git(d, "init", "-q", "-b", "main")
        with open(os.path.join(lex, "README.md"), "w") as fh:
            fh.write("one\n")
        git(lex, "add", ".")
        git(lex, "commit", "-qm", "one")
        first = git(lex, "rev-parse", "HEAD")

        with open(os.path.join(tool, "pyproject.toml"), "w") as fh:
            fh.write('dependencies = [\n    "numpy",\n    "cli-lexicon @ git+https://github.com/Gravios/cli-lexicon.git",'
                     '   # the lexicon\n]\n')
        with open(os.path.join(tool, "requirements.lock"), "w") as fh:
            fh.write("cli-lexicon @ git+https://github.com/Gravios/cli-lexicon.git@0123456789abcdef\nnumpy==2.0\n")
        rc, _, err = run("pin", "--check", "--repo", tool)
        ok(rc == 1 and "no submodule external/cli-lexicon" in err, "no submodule: exit 1, says how to add it")

        git(tool, "submodule", "add", "-q", lex, "external/cli-lexicon")
        ok(pin.recorded(tool) == first == pin.checked_out(tool), "the submodule's commit, recorded and checked out")
        rc, _, err = run("pin", "--check", "--repo", tool)
        ok(rc == 1 and "pyproject.toml:3: cli-lexicon pinned to no commit" in err
           and "requirements.lock:1: cli-lexicon pinned to 0123456789abcdef" in err, "unpinned and stale pins: exit 1")
        rc, out, _ = run("pin", "--dry-run", "--repo", tool)
        ok(rc == 0 and f"would write {first[:12]}" in out
           and "@" + first not in read(tool, "pyproject.toml"), "--dry-run changes nothing")

        rc, out, _ = run("pin", "--repo", tool)
        text = read(tool, "pyproject.toml")
        ok(rc == 0 and f'cli-lexicon.git@{first}",   # the lexicon' in text and '"numpy"' in text,
           "pin writes the commit, the rest of the line kept")
        ok(f"cli-lexicon.git@{first}\nnumpy==2.0" in read(tool, "requirements.lock"),
           "and in requirements.lock")
        ok(run("pin", "--check", "--repo", tool)[0] == 0, "--check: exit 0")
        ok(run("pin", "--repo", tool)[1].endswith("(no change)\n"), "a second pin changes nothing")

        # cli-lexicon moves on; the tool takes it: git submodule update --remote
        with open(os.path.join(lex, "README.md"), "w") as fh:
            fh.write("two\n")
        git(lex, "commit", "-qam", "two")
        second = git(lex, "rev-parse", "HEAD")
        git(tool, "submodule", "update", "-q", "--remote", "external/cli-lexicon")
        rc, _, err = run("pin", "--check", "--repo", tool)
        ok(rc == 0 and f"has {second[:12]} checked out, the index records {first[:12]}" in err,
           "updated, not yet added: the pins still match the index, a note says to add it")
        rc, out, _ = run("pin", "--repo", tool)
        ok(rc == 0 and f"pinned to {second[:12]}" in out and "then: git add external/cli-lexicon" in out,
           "pin follows the checkout and says what to add")
        rc, _, err = run("pin", "--check", "--repo", tool)
        ok(rc == 1 and f"the submodule is at {first[:12]}" in err, "before the add: the pins are ahead of the index")
        git(tool, "add", "external/cli-lexicon", "pyproject.toml", "requirements.lock")
        ok(run("pin", "--check", "--repo", tool)[0] == 0, "after the add: exit 0")

        with open(os.path.join(tool, "pyproject.toml"), "w") as fh:
            fh.write(f'dependencies = ["cli-lexicon @ git+https://github.com/Gravios/cli-lexicon.git@{second[:10]}"]\n')
        ok(not pin.check(tool)[0], "an abbreviated commit is a pin of the same commit")
        ok(pin.pins(tool)[0] == ("pyproject.toml", 1, second[:10]), "pins() finds it")


if __name__ == "__main__":
    main()
    print(f"test_pin: {'PASS' if not fails else 'FAIL'} ({fails} failed)")
    sys.exit(1 if fails else 0)
