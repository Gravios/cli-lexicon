#!/usr/bin/env python3
"""test_completion.py -- the completion engine on a small tool.

  * bash and zsh accept the scripts (zsh when installed); the header carries the tool and version (stamp);
  * bash: subcommands, options, choices, a kind with a values helper, a kind with its own completer, several
    kinds at one place, files, positional order with option values left out, an alias rewriting the line;
  * a kind with no helper offers nothing (control);
  * install: bash writes the file and a link per program, a sourcing line only on macOS / without
    bash-completion 2, a backup; zsh writes ~/.zfunc/_TOOL with the fpath line before compinit; a second
    install leaves the startup file alone (also one from the old `completion install`); an unknown shell is refused;
    Windows installs PowerShell; --dry-run writes nothing.
"""
import argparse
import json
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
    p.add_argument("--key", help="a key with a colon")
    p = sub.add_parser("list", aliases=["ls"], help="list")
    p.add_argument("what", choices=["a", "b"])
    st = argparse.ArgumentParser(prog="tl-stage")
    st.add_argument("group", help="a group")
    st.add_argument("--in", dest="in_", help="input stage")
    return ap, st


def kind_of(prog, dest, helptext, metavar, positional):
    return {"group": "groups", "steps": "steps", "from_": "steps", "out": comp.FILES, "in_": "tags",
            "thing": "nohelper+groups", "key": "keys"}.get(dest, comp.NOTHING)


BASH = r'''
_tl_values() { case $1 in groups) printf '%s\n' 5 7 9 ;; steps) printf '%s\n' detect sort sortb ;;
                          keys) printf '%s\n' lab:x lab:y sim ;; esac; }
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

        def t(*words, line=None):
            drive = (f"source {sp}\nCOMP_WORDS=(" + " ".join(f"'{w}'" for w in words) + ")\n"
                     + (f"COMP_LINE='{line}'; COMP_POINT=${{#COMP_LINE}}\n" if line is not None else "")
                     + "COMP_CWORD=$(( ${#COMP_WORDS[@]} - 1 )); COMPREPLY=(); _tl_complete\n"
                     + "printf '%s\\n' \"${COMPREPLY[@]}\"\n")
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
        # bash splits a word at ':' (COMP_WORDBREAKS): lab:x comes as lab, :, x
        ok(t("tl", "run", "7", "--key", "la") == ["lab:x", "lab:y"], "a value with a colon")
        ok(t("tl", "run", "7", "--key", "lab", ":") == ["x", "y"], "after the colon: what follows it")
        ok(t("tl", "run", "7", "--key", "lab", ":", "y") == ["y"], "a word split at ':' is one word")
        ok(t("tl", "run", "--key", "lab", ":", "x", "--mode", "") == ["fast", "slow"],
           "an option after a value with a colon")
        ok(sorted(t("tl", "run", "--key", "lab", ":", "x", "")) == ["5", "7", "9"],
           "a value with a colon is not a positional")
        ok(t("tl", "run", "7", "--key", "lab", ":", "", line="tl run 7 --key lab: ") == ["detect", "sort", "sortb"],
           "a blank after the colon ends the word (control)")

        # the lookup in Python (PowerShell's), the same answers as bash's
        def values(kind, cur, words, cword, variables):
            return {"groups": ["5", "7", "9"], "steps": ["detect", "sort", "sortb"], "tags": ["fc_a", "fc_b"]}.get(kind, [])
        data = comp.tree(spec)

        def c(*words, vals=values):
            return [x[0] for x in comp.complete(data, list(words), len(words) - 1, vals)]
        ok(c("tl", "") == ["run", "list", "ls"], "py: subcommands, aliases too")
        ok(c("tl.exe", "run", "") == ["5", "7", "9"], "py: a positional's kind; tl.exe is tl")
        ok(c("tl", "run", "7", "so") == ["sort", "sortb"], "py: the next positional")
        ok(c("tl", "run", "7", "--mode", "") == ["fast", "slow"], "py: choices")
        ok(c("tl", "run", "7", "--from", "d") == ["detect"], "py: an option's kind")
        ok(c("tl", "run", "--mode", "fast", "") == ["5", "7", "9"], "py: an option's value is not a positional")
        ok("--from" in c("tl", "run", "--"), "py: options")
        ok(c("tl", "ls", "") == ["a", "b"], "py: a subcommand's alias")
        ok(c("tl", "stage", "7", "--in", "") == ["fc_a", "fc_b"], "py: an alias completes as its program")
        ok(c("tl", "run", "7", "--out", tmp + "/tl.") == [tmp + "/tl.bash"], "py: files")
        Path(tmp, "sub").mkdir()
        ok(c("tl", "run", "7", "--out", tmp + "/su") == [tmp + "/sub/"], "py: a folder, with its separator")
        ok(c("/opt/bin/tl.exe", "li") == ["list"], "py: a path to the program")
        ok(comp.complete(data, ["tl", "run", "7"], 3, values)[:3] == [("detect", "ParameterValue", ""),
           ("sort", "ParameterValue", ""), ("sortb", "ParameterValue", "")], "py: a dropped empty last word")
        ok(c("tl", "run", "", vals=None) == [], "py control: no values function, no values")
        mod = Path(tmp, "tlvalues.py")
        mod.write_text("def values(kind, cur, words, cword, variables):\n"
                       "    return ['5', '7', variables['_tl_x']] if kind == 'groups' else []\n")
        spec.values = "tlvalues:values"
        alone = Path(tmp, "sub", "standalone.py")
        alone.write_text("import sys\ndef values(kind, cur, words, cword, variables):\n"
                         "    return ['from-file'] if 'tlvalues' not in sys.modules else []\n")
        ok([x[0] for x in comp.complete({**data, "values": f"{alone}:values"}, ["tl", "run", ""], 2)] == ["from-file"],
           "py: values from a file, loaded alone")
        ps = comp.powershell_script(spec, python="C:\\py\\python.exe")
        ok(ps.startswith("# powershell completion for toolkit 1.2.3 (tl)") and "Register-ArgumentCompleter -Native" in ps
           and "'tl', 'tl.exe', 'tl-stage', 'tl-stage.exe'" in ps and "& 'C:\\py\\python.exe' -X utf8" in ps,
           "PowerShell: the script")
        tree_line = ps.split("@'\n", 1)[1].split("\n'@", 1)[0]
        ok(json.loads(tree_line)["values"] == "tlvalues:values" and "\n'@" not in tree_line, "PowerShell: the tree, one line")
        Path(sp + ".ps1").write_text(ps)
        ok(comp.stamp(sp + ".ps1") == ("toolkit", "1.2.3"), "PowerShell: the stamp")
        r = subprocess.run([sys.executable, "-m", "cli_lexicon.completion", "complete", "--", "2", "tl", "run"],
                           input=tree_line, capture_output=True, text=True, cwd=tmp,
                           env={**os.environ, "PYTHONPATH": os.path.join(HERE, "..", "src") + os.pathsep + tmp})
        ok(r.stdout.splitlines() == ["5\tParameterValue\t", "7\tParameterValue\t", "it's\tParameterValue\t"],
           "PowerShell: python -m ... complete, with the spec's variables"
           + (f": {r.stdout!r} {r.stderr[-300:]!r}" if r.returncode or r.stdout.count("\n") != 3 else ""))
        spec.values = ""

        # macOS: bash 3.2 and BSD tools
        ok(comp.bash32_problems(b) == [], "macOS: the engine's bash needs no bash 4")
        bad = "x=$(mapfile -t a)\ndeclare -A m\necho ${x,,}\nfind . -printf '%f'\n# mapfile in a comment\n"
        ok([n for n, _ in comp.bash32_problems(bad)] == [1, 2, 3, 4], "macOS control: bash 4 and GNU-only found")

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
        old = Path(tmp, "old-home")
        old.mkdir()
        (old / ".bash_profile").write_text("# tl tab completion (added by `tl completion install`)\n. x\n")
        lines = comp.install("tl", "# script\n", ["tl"], "bash", home=old, environ=env, platform="darwin")
        ok("already has" in " ".join(lines) and (old / ".bash_profile").read_text().count("tl tab completion") == 1,
           "a line from `tl completion install` (the old form) counts: no second line")
        ok("`tl install completion`" in " ".join(lines), "the messages name `tl install completion`")
        r = subprocess.run([sys.executable, "-m", "cli_lexicon.cli", "install", "completion", "--shell", "bash", "-n"],
                           capture_output=True, text=True, env={**os.environ, "HOME": str(old),
                                                                "PYTHONPATH": os.path.join(HERE, "..", "src")})
        ok(r.returncode == 0 and r.stdout.startswith("would write"), "cli-lexicon install completion -n")
        r = subprocess.run([sys.executable, "-m", "cli_lexicon.cli", "completion", "install", "--shell", "bash", "-n"],
                           capture_output=True, text=True, env={**os.environ, "HOME": str(old),
                                                                "PYTHONPATH": os.path.join(HERE, "..", "src")})
        ok(r.returncode == 0 and "is now `cli-lexicon install completion`" in r.stderr and "would write" in r.stdout,
           "the old form still works, with a note")
        zrc = home / ".zshrc"
        zrc.write_text("export X=1\nautoload -Uz compinit && compinit\n")
        comp.install("tl", "#compdef tl\n", ["tl"], "zsh", home=home, environ={}, platform="linux")
        text = zrc.read_text()
        ok((home / ".zfunc" / "_tl").is_file() and text.index("fpath=(~/.zfunc $fpath)") < text.index("autoload -Uz compinit"),
           "zsh: _tl and the fpath line before compinit")
        ok(text.count("compinit") == 2 and Path(str(zrc) + ".tl-backup").is_file(), "zsh: no second compinit, a backup")
        try:
            comp.install("tl", "x", home=home, environ={"SHELL": "/bin/fish"}, platform="linux")
            ok(False, "an unknown shell refused")
        except ValueError:
            ok(True, "an unknown shell refused")
        ok(comp.detect_shell({}, "win32") == "powershell" and comp.detect_shell({"SHELL": "/usr/bin/bash"}, "win32") == "bash"
           and comp.detect_shell({"SHELL": "/bin/zsh"}, "darwin") == "zsh" and comp.detect_shell({}, "linux") is None,
           "the shell: $SHELL's, else PowerShell on Windows")
        prof = Path(tmp, "Documents", "PowerShell", "profile.ps1")
        winenv = {"LOCALAPPDATA": str(Path(tmp, "AppData", "Local"))}
        comp.install("tl", "# ps\n", ["tl"], home=home, environ=winenv, platform="win32", profiles=[prof])
        target = Path(tmp, "AppData", "Local", "cli-lexicon", "completions", "tl.ps1")
        ok(target.read_text() == "# ps\n" and f". '{target}'" in prof.read_text(), "PowerShell: the script, the profile line")
        comp.install("tl", "# ps\n", ["tl"], home=home, environ=winenv, platform="win32", profiles=[prof])
        ok(prof.read_text().count("tl tab completion") == 1, "PowerShell: a second install leaves the profile alone")
        ok(comp.targets("tl", "powershell", home, {}, "darwin") == home / ".local/share/powershell/completions/tl.ps1",
           "pwsh on macOS: its place")
        ok(comp.powershell_profiles(home, {"PATH": ""}, "win32") == [home / "Documents/PowerShell/profile.ps1"],
           "no PowerShell found: the usual profile")

        def fake(argv, **kw):
            class R:
                returncode, stdout = 0, "C:\\Users\\j\\OneDrive\\Documents\\PowerShell\\profile.ps1\n"
            return R()
        bindir = Path(tmp, "bin")
        bindir.mkdir()
        exe = bindir / "pwsh"
        exe.write_text("#!/bin/sh\n")
        exe.chmod(0o755)
        ok(comp.powershell_profiles(home, {"PATH": str(bindir)}, "win32", run=fake)
           == [Path("C:\\Users\\j\\OneDrive\\Documents\\PowerShell\\profile.ps1")], "the profile PowerShell names")
        # the startup file's line is one word whatever the path holds: sourced by a real bash, a
        # $XDG_DATA_HOME with a blank and $(...) loads the script and runs nothing
        if shutil.which("bash"):
            qhome = Path(tmp, "qhome")
            qhome.mkdir()
            xdg = Path(tmp, "data $(touch PWNED) x")
            comp.install("tl", "TL_LOADED=1\n", ["tl"], "bash", home=qhome, environ={"XDG_DATA_HOME": str(xdg)},
                         platform="darwin")
            line = [ln for ln in (qhome / ".bash_profile").read_text().splitlines() if ln.startswith("[ -f")][0]
            r = subprocess.run(["bash", "-c", line + '\necho "loaded=$TL_LOADED"'], capture_output=True, text=True,
                               cwd=tmp, env={**os.environ, "HOME": str(qhome)})
            ok("loaded=1" in r.stdout and not Path(tmp, "PWNED").exists(),
               f"bash: a path with a blank and $(...) is one word: loaded, nothing run ({line})")
            bare = xdg / "bash-completion" / "completions" / "tl"
            r = subprocess.run(["bash", "-c", f"[ -f {bare} ] && . {bare}"], capture_output=True, text=True, cwd=tmp)
            ok(Path(tmp, "PWNED").exists(), "control: the path written bare runs the $(...)")
            Path(tmp, "PWNED").unlink(missing_ok=True)
        ok(comp._tilde(home / ".zfunc", home) == "~/.zfunc" and comp._tilde("/opt/a b", home) == "'/opt/a b'",
           "a plain path stays bare, one with a blank is quoted")
        lines = comp.install("tl", "x", shell="bash", home=Path(tmp, "dry"), environ=env, platform="linux", dry_run=True)
        ok(lines[0].startswith("would write") and not Path(tmp, "dry").exists(), "--dry-run writes nothing")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"test_completion: {'PASS' if not fails else 'FAIL'} ({fails} failed)")
    sys.exit(1 if fails else 0)
