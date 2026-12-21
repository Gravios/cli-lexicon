"""`cli-lexicon`: check a tool's command line against the lexicon, and show the lexicon.

    cli-lexicon check --entry MODULE:FUNCTION --tool NAME [--declare cli-lexicon.toml] [--json]
    cli-lexicon check --manifest ndm.toml [--declare ...]
    cli-lexicon list verbs|options|exit
    cli-lexicon help | version | doctor | completion bash|zsh|powershell
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, lexicon_path, load, model
from . import check as chk
from ._toml import tomllib


def build_parser():
    ap = argparse.ArgumentParser(prog="cli-lexicon", description="The command-line lexicon of fk, ndm, fdlc, "
                                                                 "mufasa, ns3sb and gb, and a checker for it.")
    ap.add_argument("-V", "--version", action="version", version=f"cli-lexicon {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("check", help="check a tool's command line against the lexicon")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--entry", metavar="MODULE:FUNCTION", help="the tool's main or build_parser")
    src.add_argument("--manifest", metavar="FILE", help="a TOML description of a tool that is not argparse")
    src.add_argument("--table", metavar="MODULE:ATTR", help="a table {command: (function, help)} whose functions "
                                                           "each build their parser (mufasa's COMMANDS)")
    p.add_argument("--tool", help="the tool's name (default: the manifest's, or the declaration's)")
    p.add_argument("--declare", metavar="FILE", help="the project's cli-lexicon.toml: context, exemptions")
    p.add_argument("--path", action="append", default=[], metavar="DIR", help="put DIR on sys.path first (a checkout)")
    p.add_argument("--json", action="store_true", help="the findings as JSON")
    p.add_argument("-v", "--verbose", action="store_true", help="the info findings too")
    p = sub.add_parser("list", help="the lexicon: list verbs|options|exit")
    p.add_argument("what", choices=["verbs", "options", "exit"], help="what to list")
    p.add_argument("--json", action="store_true", help="as JSON")
    p = sub.add_parser("help", help="the commands, or one command's help")
    p.add_argument("topic", nargs="?", default="", help="a command")
    p = sub.add_parser("version", help="cli-lexicon's version and the lexicon's")
    p.add_argument("--json", action="store_true", help="as JSON")
    p = sub.add_parser("doctor", help="check that the lexicon loads")
    p.add_argument("--json", action="store_true", help="as JSON")
    p = sub.add_parser("completion", help="tab completion: the script for bash, zsh or PowerShell "
                                          "(`cli-lexicon install completion` installs it)")
    p.add_argument("shell", choices=["bash", "zsh", "powershell", "install"],
                   help="the shell (install: the old form of `cli-lexicon install completion`)")
    p.add_argument("--shell", dest="install_shell", choices=["bash", "zsh", "powershell"], help=argparse.SUPPRESS)
    p.add_argument("-n", "--dry-run", action="store_true", help=argparse.SUPPRESS)
    p = sub.add_parser("install", help="install completion: tab completion where your shell finds it")
    p.add_argument("what", choices=["completion"], help="what to install")
    p.add_argument("--shell", dest="install_shell", choices=["bash", "zsh", "powershell"],
                   help="for this shell (default: $SHELL's; PowerShell on Windows)")
    p.add_argument("-n", "--dry-run", action="store_true", help="say what would be written, write nothing")
    p = sub.add_parser("pin", help="pin cli-lexicon in a tool's pyproject.toml (and requirements.lock) to the "
                                   "commit of its submodule external/cli-lexicon")
    p.add_argument("--check", action="store_true",
                   help="only compare: exit 1 when a pin is not the commit the repository records")
    p.add_argument("--repo", default=".", metavar="DIR", help="the tool's top folder (default: here)")
    p.add_argument("-n", "--dry-run", action="store_true", help="say what would change, change nothing")
    return ap


def cmd_pin(a):
    from . import pin
    if a.check or a.dry_run:
        problems, notes = pin.check(a.repo)
        for line in notes:
            print(f"cli-lexicon: {line}", file=sys.stderr)
        for line in problems:
            print(f"cli-lexicon: {line}", file=sys.stderr)
        if not problems:
            print(f"cli-lexicon is pinned to {pin.recorded(a.repo)[:12]}, the commit of {pin.SUBMODULE}")
        if a.dry_run and problems:
            print(f"cli-lexicon pin would write {(pin.checked_out(a.repo) or pin.recorded(a.repo))[:12]}")
        return 1 if problems and a.check else 0
    sha, changed = pin.write(a.repo)
    print(f"cli-lexicon pinned to {sha[:12]}" + (f" in {', '.join(changed)}" if changed else " (no change)"))
    if pin.recorded(a.repo) != sha:
        print(f"then: git add {pin.SUBMODULE} {' '.join(changed)}")
    return 0


def completion_spec():
    """cli-lexicon's own completion, made by its own engine."""
    from . import completion as comp

    def kind_of(prog, dest, helptext, metavar, positional):
        return comp.FILES if dest in ("manifest", "declare") else (comp.DIRS if dest == "path" else comp.NOTHING)
    cmd = comp.describe(build_parser(), ["cli-lexicon"], kind_of)
    return comp.Spec(tool="cli-lexicon", display="cli-lexicon", version=__version__, commands=[cmd])


CONTEXTS = ("project", "session", "none")       # LEXICON.md 5


def _load_declare(path):
    if not path:
        return {}
    with open(path, "rb") as fh:
        decl = tomllib.load(fh)
    context = decl.get("context", "")
    if context and context not in CONTEXTS:
        raise ValueError(f"{path}: context = {context!r}: one of {', '.join(CONTEXTS)} (LEXICON.md 5)")
    return decl


def supplement(root, decl):
    """Options a capture cannot see (a subcommand parsed further down), from the declaration:
    [[supplement]] where = "mufasa run", options = ["--from=STEP", "--dry-run"]."""
    for sup in decl.get("supplement", []) or []:
        node = root
        for part in sup.get("where", "").split()[1:]:
            node = node.subcommands.setdefault(part, model.Command(path=node.path + [part]))
        have = {f for o in node.options for f in o.flags}
        for o in sup.get("options", []):
            flags, _, val = o.partition("=")
            fl = flags.split("/")
            if not set(fl) & have:
                node.options.append(model.Option(fl, "(declared)", bool(val)))


def cmd_check(a, out=None):
    out = out or sys.stdout
    lex = load()
    decl = _load_declare(a.declare)
    for d in reversed(a.path):
        sys.path.insert(0, os.path.abspath(d))
    if a.manifest:
        with open(a.manifest, "rb") as fh:
            doc = tomllib.load(fh)
        tool = a.tool or doc.get("tool") or decl.get("tool") or "tool"
        root = model.from_manifest(doc, tool)
    elif a.table:
        tool = a.tool or decl.get("tool") or a.table.split(":")[0].split(".")[0]
        root = model.from_table(a.table, tool)
    else:
        tool = a.tool or decl.get("tool") or a.entry.split(":")[0].split(".")[0]
        root = model.from_argparse(model.capture(a.entry, tool), [tool])
    supplement(root, decl)
    findings = chk.check(root, lex, decl)
    n = chk.summary(findings)
    if a.json:
        out.write(json.dumps(dict(tool=tool, lexicon=lex["version"], summary=n,
                                  findings=[x.as_dict() for x in findings]), indent=1) + "\n")
    else:
        out.write(f"{tool}: lexicon {lex['version']}, {sum(1 for _ in root.walk())} commands\n")
        for x in sorted(findings, key=lambda x: (chk.LEVELS.index(x.level), x.rule, x.where)):
            if x.level == "info" and not a.verbose:
                continue
            tag = "exempt" if x.exempt else x.level
            out.write(f"  {tag:<6s} {x.rule:<4s} {x.where:<28s} {x.spelling:<14s} {x.message}"
                      + (f"  [{x.exempt}]" if x.exempt else "") + "\n")
        out.write(f"{n['error']} error(s), {n['warn']} warning(s), {n['exempt']} exempt\n")
    return 1 if n["error"] else 0


def cmd_list(a, out=None):
    out = out or sys.stdout
    lex = load()
    if a.what == "exit":
        data = lex["exit"]
        if a.json:
            out.write(json.dumps(data, indent=1) + "\n")
        else:
            for k, v in data.items():
                out.write(f"  {k:<6s} {v}\n")
        return 0
    table = lex[a.what]
    if a.json:
        out.write(json.dumps(table, indent=1) + "\n")
        return 0
    for name, spec in table.items():
        extra = []
        if spec.get("short"):
            extra.append(spec["short"])
        if spec.get("core"):
            extra.append("core")
        if spec.get("aliases"):
            extra.append("alias " + ", ".join(spec["aliases"]))
        if spec.get("avoid"):
            extra.append("not " + ", ".join(spec["avoid"]))
        out.write(f"  {name:<14s} {spec.get('meaning', '')}" + (f"  ({'; '.join(extra)})" if extra else "") + "\n")
    return 0


def main(argv=None):
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.cmd in (None, "help"):
        topic = getattr(a, "topic", "")
        if topic:
            return main([topic, "-h"])
        ap.print_help()
        return 0
    if a.cmd == "check":
        try:
            return cmd_check(a)
        except (OSError, RuntimeError, ImportError, ValueError, tomllib.TOMLDecodeError) as e:
            print(f"cli-lexicon: {e}", file=sys.stderr)
            return 2
    if a.cmd == "list":
        return cmd_list(a)
    if a.cmd == "pin":
        try:
            return cmd_pin(a)
        except (OSError, ValueError) as e:
            print(f"cli-lexicon: {e}", file=sys.stderr)
            return 2
    if a.cmd == "version":
        lex = load()
        if a.json:
            print(json.dumps(dict(version=__version__, lexicon=lex["version"])))
        else:
            print(f"cli-lexicon {__version__} (lexicon {lex['version']}, {lexicon_path()})")
        return 0
    if a.cmd == "doctor":
        from .report import Report
        r = Report(as_json=a.json)
        try:
            lex = load()
            ok = all(k in lex for k in ("verbs", "options", "exit", "names"))
            r("ok" if ok else "fail", f"lexicon {lex.get('version')}", lexicon_path())
        except (OSError, tomllib.TOMLDecodeError) as e:
            r("fail", "lexicon", str(e))
        r("ok" if sys.version_info >= (3, 9) else "fail", f"Python {sys.version.split()[0]}", sys.executable)
        return r.finish(f"cli-lexicon {__version__}")
    if a.cmd in ("completion", "install"):
        from . import completion as comp
        spec = completion_spec()
        if a.cmd == "completion" and a.shell == "install":
            print("cli-lexicon: " + comp.OLD_FORM.format(tool="cli-lexicon"), file=sys.stderr)
        if a.cmd == "install" or a.shell == "install":
            try:
                for line in comp.install("cli-lexicon", comp.script(spec, a.install_shell or comp.detect_shell() or "bash"),
                                         shell=a.install_shell, dry_run=a.dry_run):
                    print(line)
            except ValueError as e:
                print(f"cli-lexicon: {e}", file=sys.stderr)
                return 2
            return 0
        sys.stdout.write(comp.script(spec, a.shell))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
