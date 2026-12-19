#!/usr/bin/env python3
"""test_completion.py -- the completion engine on a small tool.

  * bash and zsh accept the scripts (zsh when installed); the header carries the tool and version (stamp);
  * bash: subcommands, options, choices, a kind with a values helper, a kind with its own completer, several
    kinds at one place, files, positional order with option values left out, an alias rewriting the line;
  * a kind with no helper offers nothing (control);
  * install: bash writes the file and a link per program, a sourcing line only on macOS / without
    bash-completion 2, a backup; zsh writes ~/.zfunc/_TOOL with the fpath line before compinit; a second
    install leaves the startup file alone; Windows and an unknown shell are refused; --dry-run writes nothing.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from cli_lexicon import completion as comp  # noqa: E402

fails = 0


def ok(cond, what):
    global fails
    print(f"  {'ok  ' if cond else 'FAIL'} {what}")
    if not cond:
        fails += 1


def parsers():
    ap = argparse.ArgumentParser(prog="tl")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="run steps")
    p.add_argument("group", help="a group")
    p.add_argument("steps", nargs="*", help="steps")
    p.add_argument("--from", dest="from_", help="first step")
    p.add_argument("--mode", choices=["fast", "slow"], help="mode")
    p.add_argument("--out", help="output file")
    p.add_argument("--thing", help="a thing")
    p = sub.add_parser("list", aliases=["ls"], help="list")
    p.add_argument("what", choices=["a", "b"])
    st = argparse.ArgumentParser(prog="tl-stage")
    st.add_argument("group", help="a group")
    st.add_argument("--in", dest="in_", help="input stage")
    return ap, st


def kind_of(prog, dest, helptext, metavar, positional):
    return {"group": "groups", "steps": "steps", "from_": "steps", "out": comp.FILES, "in_": "tags",
            "thing": "nohelper+groups"}.get(dest, comp.NOTHING)


BASH = r'''
_tl_values() { case $1 in groups) printf '%s\n' 5 7 9 ;; steps) printf '%s\n' detect sort sortb ;; esac; }
_tl_kind_tags() { COMPREPLY+=( $(compgen -W "fc_a fc_b" -- "$1") ); }
'''
ZSH = r'''
_tl_zvalues() { case $1 in groups) reply=(5 7 9) ;; steps) reply=(detect sort sortb) ;; esac }
'''


def main():
    ap, st = parsers()
    cmds = [comp.describe(ap, ["tl"], kind_of), comp.describe(st, ["tl-stage"], kind_of)]
    spec = comp.Spec(tool="tl", display="toolkit", version="1.2.3", commands=cmds, bash_helpers=BASH,
                     zsh_helpers=ZSH, variables={"_tl_x": "it's"}, aliases=[("stage", "tl-stage")])
    b, z = comp.bash_script(spec), comp.zsh_script(spec)
    r = subprocess.run(["bash", "-n"], input=b, capture_output=True, text=True)
    ok(r.returncode == 0, "bash -n" + (f": {r.stderr[:200]}" if r.returncode else ""))
    if shutil.which("zsh"):
        r = subprocess.run(["zsh", "-n"], input=z, capture_output=True, text=True)
        ok(r.returncode == 0, "zsh -n" + (f": {r.stderr[:200]}" if r.returncode else ""))
    tmp = tempfile.mkdtemp(prefix="lexcomp-")
    try:
        sp = os.path.join(tmp, "tl.bash")
        Path(sp).write_text(b)
        ok(comp.stamp(sp) == ("toolkit", "1.2.3"), "the stamp")

        def t(*words):
            drive = (f"source {sp}\nCOMP_WORDS=(" + " ".join(f"'{w}'" for w in words) + ")\n"
                     "COMP_CWORD=$(( ${#COMP_WORDS[@]} - 1 )); COMPREPLY=(); _tl_complete; printf '%s\\n' \"${COMPREPLY[@]}\"\n")
            r = subprocess.run(["bash", "-c", drive], cwd=tmp, capture_output=True, text=True)
            return [w for w in r.stdout.split("\n") if w]
        ok(t("tl", "") == ["run", "list", "ls"], "subcommands, aliases too")
        ok(sorted(t("tl", "run", "")) == ["5", "7", "9"], "a positional's kind (values helper)")
        ok(t("tl", "run", "7", "so") == ["sort", "sortb"], "the next positional (steps)")
        ok(t("tl", "run", "7", "--mode", "") == ["fast", "slow"], "choices")
        ok(t("tl", "run", "7", "--from", "d") == ["detect"], "an option's kind")
        ok(t("tl", "run", "--mode", "fast", "") == ["5", "7", "9"], "an option's value is not a positional")
        ok("--from" in t("tl", "run", "--"), "options")
        ok(t("tl", "list", "") == ["a", "b"], "positional choices")
        ok(t("tl", "ls", "") == ["a", "b"], "a subcommand's alias completes as the subcommand")
        ok(sorted(t("tl", "run", "7", "--thing", "")) == ["5", "7", "9"], "kinds joined by +, one without a helper")
        ok(t("tl", "stage", "7", "--in", "") == ["fc_a", "fc_b"], "an alias completes as its program (own completer)")
        ok(t("tl-stage", "") == ["5", "7", "9"], "the program itself")
        ok("tl.bash" in t("tl", "run", "7", "--out", "tl."), "files")
        nohelp = comp.Spec(tool="tl", display="toolkit", version="1", commands=cmds)
        Path(sp).write_text(comp.bash_script(nohelp))
        ok(t("tl", "run", "") == [], "control: no helpers, no values")

        home = Path(tmp, "home")
        home.mkdir()
        env = {"SHELL": "/bin/bash", "XDG_DATA_HOME": str(home / "data")}
        comp.install("tl", "# script\n", ["tl", "tl-stage"], "bash", home=home, environ=env, platform="darwin")
        folder = home / "data" / "bash-completion" / "completions"
        ok((folder / "tl").read_text() == "# script\n" and os.readlink(folder / "tl-stage") == "tl", "bash: file and links")
        prof = home / ".bash_profile"
        ok("tl tab completion" in prof.read_text(), "bash on macOS: the sourcing line")
        comp.install("tl", "# script\n", ["tl"], "bash", home=home, environ=env, platform="darwin")
        ok(prof.read_text().count("tl tab completion") == 1, "a second install leaves the startup file alone")
        zrc = home / ".zshrc"
        zrc.write_text("export X=1\nautoload -Uz compinit && compinit\n")
        comp.install("tl", "#compdef tl\n", ["tl"], "zsh", home=home, environ={}, platform="linux")
        text = zrc.read_text()
        ok((home / ".zfunc" / "_tl").is_file() and text.index("fpath=(~/.zfunc $fpath)") < text.index("autoload -Uz compinit"),
           "zsh: _tl and the fpath line before compinit")
        ok(text.count("compinit") == 2 and Path(str(zrc) + ".tl-backup").is_file(), "zsh: no second compinit, a backup")
        for what, kw in (("Windows", {"platform": "win32"}), ("an unknown shell", {"environ": {"SHELL": "/bin/fish"}})):
            try:
                comp.install("tl", "x", home=home, **kw)
                ok(False, f"{what} refused")
            except ValueError:
                ok(True, f"{what} refused")
        lines = comp.install("tl", "x", shell="bash", home=Path(tmp, "dry"), environ=env, platform="linux", dry_run=True)
        ok(lines[0].startswith("would write") and not Path(tmp, "dry").exists(), "--dry-run writes nothing")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"test_completion: {'PASS' if not fails else 'FAIL'} ({fails} failed)")
    sys.exit(1 if fails else 0)
