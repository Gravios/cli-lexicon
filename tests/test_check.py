#!/usr/bin/env python3
"""test_check.py -- the checker on small parsers, each rule with a parser that breaks it and one that keeps it.

  * a tool that keeps the lexicon has no error (control), and cli-lexicon's own parser is one;
  * L1 a missing core verb; L2 -n as a count, -p for another long option; L3 --overwrite, --output (an
    alias of --out is only info); L4 rm; L5 list without --json; L6 clean without --dry-run / --yes;
    L9 --project in a session tool; an exemption turns an error into exempt;
  * a manifest and a table of commands give the same tree as the parser they describe;
  * the lexicon file and LEXICON.md name the same reserved short options.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from cli_lexicon import check as chk  # noqa: E402
from cli_lexicon import cli, load, model  # noqa: E402

fails = 0


def ok(cond, what):
    global fails
    print(f"  {'ok  ' if cond else 'FAIL'} {what}")
    if not cond:
        fails += 1


def good_parser():
    ap = argparse.ArgumentParser(prog="tool")
    sub = ap.add_subparsers(dest="cmd")
    for v in ("help", "version", "doctor"):
        p = sub.add_parser(v, help=v)
        if v != "help":
            p.add_argument("--json", action="store_true", help="json")
    p = sub.add_parser("completion", help="completion")
    p.add_argument("shell", choices=["bash", "zsh", "install"])
    p = sub.add_parser("list", help="list things")
    p.add_argument("what")
    p.add_argument("--json", action="store_true", help="json")
    p.add_argument("-s", "--session", help="the session")
    p = sub.add_parser("clean", help="delete")
    p.add_argument("-n", "--dry-run", action="store_true", help="dry")
    p.add_argument("-y", "--yes", action="store_true", help="yes")
    p = sub.add_parser("run", help="run")
    p.add_argument("--from", dest="from_", help="from")
    p.add_argument("--to", help="to")
    p.add_argument("-n", "--dry-run", action="store_true", help="dry")
    p.add_argument("-j", "--jobs", type=int, help="jobs")
    p.add_argument("-o", "--out", help="out")
    return ap


def rules(findings, level="error"):
    return sorted({(f.rule, f.spelling) for f in findings if f.level == level and not f.exempt})


def main():
    lex = load()
    decl = {"tool": "tool", "context": "session"}
    root = model.from_argparse(good_parser(), ["tool"])
    f = chk.check(root, lex, decl)
    left = rules(f) + rules(f, "warn")
    ok(not left, f"a tool that keeps the lexicon: no error, no warning ({left})")
    own = model.from_argparse(cli.build_parser(), ["cli-lexicon"])
    ok(not rules(chk.check(own, lex)), "cli-lexicon's own command line keeps the lexicon")

    ap = good_parser()
    sub = next(a for a in ap._actions if isinstance(a, argparse._SubParsersAction))
    del sub.choices["doctor"]
    p = sub.add_parser("extract", help="frames")
    p.add_argument("-n", type=int, help="how many")
    p.add_argument("--overwrite", action="store_true", help="overwrite")
    p.add_argument("-p", "--profile", help="a profile")
    p.add_argument("--project", help="a project")
    p.add_argument("--output", "--out", dest="out", help="out")
    p = sub.add_parser("rm", help="remove")
    p = sub.add_parser("purge", help="delete")
    p.add_argument("--yes", action="store_true", help="yes")
    sub.choices["list"]._actions = [a for a in sub.choices["list"]._actions if "--json" not in a.option_strings]
    root = model.from_argparse(ap, ["tool"])
    f = chk.check(root, lex, decl)
    e = rules(f)
    ok(("L1", "doctor") in e, "L1: a missing core verb")
    ok(("L2", "-n") in e and ("L2", "-p") in e, "L2: -n as a count, -p for --profile")
    ok(("L3", "--overwrite") in e and ("L3", "--output") not in e, "L3: --overwrite; --output beside --out is an alias")
    ok(any(x.rule == "L3" and x.spelling == "--output" and x.level == "info" for x in f), "L3: the alias reported as info")
    ok(("L4", "rm") in e, "L4: rm")
    ok(("L6", "--dry-run") in e and not any(x.rule == "L6" and x.spelling == "--yes" and x.where == "tool purge" for x in f),
       "L6: purge (= clean) without --dry-run; its --yes is there")
    ok(("L5", "--json") in rules(f, "warn"), "L5: list without --json")
    ok(("L9", "--project") in e, "L9: --project in a session tool")
    decl2 = dict(decl, exempt=[{"rule": "L2", "where": "tool extract", "spelling": "-n", "reason": "frames", "until": "2"}])
    f2 = chk.check(root, lex, decl2)
    ok(("L2", "-n") not in rules(f2) and any(x.exempt.startswith("frames") for x in f2), "an exemption")

    man = {"tool": "tool", "options": ["-h/--help"], "commands": {
        "list": {"help": "list", "options": ["--json"], "positionals": ["what"], "words": ["a", "b"]},
        "help": {"help": "h"}, "version": {"help": "v", "options": ["--json"]},
        "doctor": {"help": "d", "options": ["--json"]}, "completion": {"help": "c", "positionals": ["shell"]}}}
    m = model.from_manifest(man, "tool")
    ok(sorted(m.subcommands) == ["completion", "doctor", "help", "list", "version"]
       and m.subcommands["list"].positionals[0].choices == ["a", "b"], "a manifest gives the tree")
    ok(not rules(chk.check(m, lex)), "a manifest that keeps the lexicon: no error")

    def cmd_list(argv):
        p = argparse.ArgumentParser(prog="tool list")
        p.add_argument("--json", action="store_true", help="json")
        return p.parse_args(argv)
    mod = type(sys)("fake_tool")
    mod.COMMANDS = {"list": (cmd_list, "list things"), "help": (lambda argv: 0, "help")}
    sys.modules["fake_tool"] = mod
    t = model.from_table("fake_tool:COMMANDS", "tool")
    ok(t.subcommands["list"].help == "list things" and any(o.long == ["--json"] for o in t.subcommands["list"].options),
       "a table of commands: each command's parser captured, nothing run")

    # a builder named _build_parser (ns3sb's) is called, not run as a main
    mod2 = type(sys)("fake_tool2")
    mod2._build_parser = good_parser
    sys.modules["fake_tool2"] = mod2
    ok(isinstance(model.capture("fake_tool2:_build_parser", "tool"), argparse.ArgumentParser), "_build_parser")

    # the declared context: project, session or none (ns3sb); anything else is refused, exit 2
    import io
    import tempfile
    from contextlib import redirect_stderr, redirect_stdout
    with tempfile.TemporaryDirectory() as tmp:
        for context, want in (("none", 0), ("projetc", 2)):
            path = os.path.join(tmp, f"{context}.toml")
            with open(path, "w") as fh:
                fh.write(f'tool = "tool"\ncontext = "{context}"\n')
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                rc = cli.main(["check", "--entry", "fake_tool2:_build_parser", "--tool", "tool", "--declare", path])
            ok(rc == want and (want == 0 or "one of project, session, none" in err.getvalue()),
               f"context = {context!r}: exit {want} ({rc}, {err.getvalue().strip()[:80]})")

    with open(os.path.join(HERE, "..", "LEXICON.md")) as fh:
        doc = fh.read()
    shorts = {spec["short"] for spec in lex["options"].values() if spec.get("short")}
    rows = set(re.findall(r"^\| `--[a-z-]+[^`]*` \| `(-[a-zA-Z])` \|", doc, re.M))
    ok(rows == shorts, f"LEXICON.md and lexicon.toml reserve the same short options ({sorted(shorts ^ rows)})")


if __name__ == "__main__":
    main()
    print(f"test_check: {'PASS' if not fails else 'FAIL'} ({fails} failed)")
    sys.exit(1 if fails else 0)
