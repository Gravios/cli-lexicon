"""`cli-lexicon pin`: a tool's pip pins of cli-lexicon follow its submodule.

A tool keeps cli-lexicon twice: as a git submodule (``external/cli-lexicon``, the source at hand: read,
installed editable, run offline) and as a pip dependency pinned to a commit
(``cli-lexicon @ git+https://github.com/Gravios/cli-lexicon.git@<sha>`` in pyproject.toml,
requirements.lock...).  Both name the same commit:

* ``cli-lexicon pin`` writes the commit the submodule has checked out into every pin;
* ``cli-lexicon pin --check`` compares the pins with the commit the repository records for the
  submodule (its gitlink, what a commit stores) and exits 1 when one differs: a tool's test runs it.

Run from the tool's top folder (or ``--repo``).
"""
from __future__ import annotations

import os
import re
import subprocess

SUBMODULE = "external/cli-lexicon"
URL = "https://github.com/Gravios/cli-lexicon"
# the files that may pin cli-lexicon, relative to the repository's top
FILES = ("pyproject.toml", "requirements.lock", "requirements.txt", "requirements-dev.txt",
         "environment.yml", "environment.yaml")
PIN = re.compile(r"(cli-lexicon\s*@\s*git\+https://github\.com/Gravios/cli-lexicon(?:\.git)?)(?:@([0-9a-f]{7,40}))?")


def _git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def recorded(repo=".", path=SUBMODULE):
    """The commit the repository's index records for the submodule (None: no submodule there)."""
    out = _git(repo, "ls-files", "--stage", "--", path)
    if not out:
        return None
    mode, sha, *_ = out.split()
    return sha if mode == "160000" else None


def checked_out(repo=".", path=SUBMODULE):
    """The commit the submodule has checked out (None: not initialized; `git submodule update --init`)."""
    full = os.path.join(repo, path)
    if not os.path.exists(os.path.join(full, ".git")):
        return None
    return _git(full, "rev-parse", "HEAD")


def pins(repo=".", files=None):
    """[(file, line number, the commit pinned or None)] for every pin of cli-lexicon in the files."""
    out = []
    for name in files or FILES:
        path = os.path.join(repo, name)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            for i, line in enumerate(fh, 1):
                for m in PIN.finditer(line):
                    out.append((name, i, m.group(2)))
    return out


def write(repo=".", sha=None, files=None):
    """Pin every reference to ``sha`` (default: the submodule's checked-out commit); the files changed."""
    sha = sha or checked_out(repo) or recorded(repo)
    if not sha:
        raise ValueError(f"no submodule {SUBMODULE} in {os.path.abspath(repo)}")
    changed = []
    for name in files or FILES:
        path = os.path.join(repo, name)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        new = PIN.sub(lambda m: f"{m.group(1)}@{sha}", text)
        if new != text:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
            changed.append(name)
    return sha, changed


def check(repo=".", files=None):
    """(problems, notes): each pin that is not the recorded commit, and whether the submodule's
    checkout differs from it (a `git add` to do)."""
    want = recorded(repo)
    if want is None:
        return [f"no submodule {SUBMODULE}: git submodule add {URL}.git {SUBMODULE}"], []
    found = pins(repo, files)
    problems = [f"{f}:{i}: cli-lexicon pinned to {got or 'no commit'}, the submodule is at {want[:12]}"
                for f, i, got in found if not (got and want.startswith(got))]
    if not found:
        problems.append(f"no pin of cli-lexicon in {', '.join(files or FILES)}")
    notes = []
    have = checked_out(repo)
    if have and have != want:
        notes.append(f"{SUBMODULE} has {have[:12]} checked out, the index records {want[:12]}: "
                     f"git add {SUBMODULE} (or git submodule update {SUBMODULE})")
    return problems, notes
