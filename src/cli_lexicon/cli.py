"""`cli-lexicon`: check a tool's command line against the lexicon, and show the lexicon.

    cli-lexicon check --entry MODULE:FUNCTION --tool NAME [--declare cli-lexicon.toml] [--json]
    cli-lexicon check --manifest ndm.toml [--declare ...]
    cli-lexicon list verbs|options|exit
    cli-lexicon help | version | doctor | completion bash|zsh
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib

from . import __version__, lexicon_path, load, model
from . import check as chk


def build_parser():
    ap = argparse.ArgumentParser(prog="cli-lexicon", description="The command-line lexicon of fk, ndm, fdlc and "
                                                                 "mufasa, and a checker for it.")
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
    p = sub.add_parser("completion", help="tab completion: completion bash|zsh prints it, completion install installs it")
    p.add_argument("shell", choices=["bash", "zsh", "install"], help="the shell, or install")
    p.add_argument("-n", "--dry-run", action="store_true", help="install: say what would be written")
    return ap


COMPLETION = """# {shell} completion for cli-lexicon {version}
_cli_lexicon() {{
  local cur=${{COMP_WORDS[COMP_CWORD]}}
  case $COMP_CWORD in
    1) COMPREPLY=( $(compgen -W "check list help version doctor completion" -- "$cur") ) ;;
    *) case ${{COMP_WORDS[1]}} in
         list) COMPREPLY=( $(compgen -W "verbs options exit --json" -- "$cur") ) ;;
         completion) COMPREPLY=( $(compgen -W "bash zsh install" -- "$cur") ) ;;
         check) COMPREPLY=( $(compgen -W "--entry --manifest --table --tool --declare --path --json --verbose" -- "$cur")
                $(compgen -f -- "$cur") ) ;;
       esac ;;
  esac
}}
{tail}
"""


def _load_declare(path):
    if not path:
        return {}
    with open(path, "rb") as fh:
        return tomllib.load(fh)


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
        except (OSError, RuntimeError, ImportError, tomllib.TOMLDecodeError) as e:
            print(f"cli-lexicon: {e}", file=sys.stderr)
            return 2
    if a.cmd == "list":
        return cmd_list(a)
    if a.cmd == "version":
        lex = load()
        if a.json:
            print(json.dumps(dict(version=__version__, lexicon=lex["version"])))
        else:
            print(f"cli-lexicon {__version__} (lexicon {lex['version']}, {lexicon_path()})")
        return 0
    if a.cmd == "doctor":
        try:
            lex = load()
            ok = all(k in lex for k in ("verbs", "options", "exit", "names"))
        except (OSError, tomllib.TOMLDecodeError) as e:
            ok, lex = False, {"version": "?"}
            print(f"cli-lexicon: {e}", file=sys.stderr)
        if a.json:
            print(json.dumps(dict(ok=ok, lexicon=lex.get("version"), python=sys.version.split()[0])))
        else:
            print(f"  {'ok  ' if ok else 'FAIL'} lexicon {lex.get('version')} ({lexicon_path() if ok else 'unreadable'})")
            print(f"  ok   Python {sys.version.split()[0]}")
        return 0 if ok else 1
    if a.cmd == "completion":
        if a.shell == "install":
            target = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                                  "bash-completion", "completions", "cli-lexicon")
            if a.dry_run:
                print(f"would write {target}")
                return 0
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w") as fh:
                fh.write(COMPLETION.format(shell="bash", version=__version__, tail="complete -F _cli_lexicon cli-lexicon"))
            print(f"wrote {target}")
            return 0
        tail = ("complete -F _cli_lexicon cli-lexicon" if a.shell == "bash"
                else "autoload -Uz bashcompinit && bashcompinit\ncomplete -F _cli_lexicon cli-lexicon")
        sys.stdout.write(COMPLETION.format(shell=a.shell, version=__version__, tail=tail))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
