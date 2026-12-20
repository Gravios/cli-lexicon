"""A command line as a tree of commands with options and positionals, from an argparse parser or from a
manifest (TOML, for tools that are not argparse programs, such as ndm's bash front end)."""
from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import sys
from dataclasses import dataclass, field


@dataclass
class Option:
    flags: list
    help: str = ""
    takes_value: bool = False
    choices: list | None = None

    @property
    def long(self):
        return [f for f in self.flags if f.startswith("--")]

    @property
    def short(self):
        return [f for f in self.flags if not f.startswith("--")]


@dataclass
class Positional:
    name: str
    help: str = ""
    choices: list | None = None


@dataclass
class Command:
    path: list
    help: str = ""
    options: list = field(default_factory=list)
    positionals: list = field(default_factory=list)
    subcommands: dict = field(default_factory=dict)      # name -> Command (aliases share the object)

    def walk(self):
        yield self
        seen = set()
        for c in self.subcommands.values():
            if id(c) not in seen:
                seen.add(id(c))
                yield from c.walk()

    def names_of(self, sub):
        return [n for n, c in self.subcommands.items() if c is sub]

    @property
    def where(self):
        return " ".join(self.path)


def from_argparse(parser, path):
    cmd = Command(path=list(path), help=parser.description or "")
    for a in parser._actions:                      # argparse keeps no public list of its arguments
        if isinstance(a, argparse._SubParsersAction):
            helps = {c.dest: c.help or "" for c in a._choices_actions}
            made = {}
            for name, sub in a.choices.items():
                if id(sub) not in made:
                    made[id(sub)] = from_argparse(sub, path + [name])
                    made[id(sub)].help = helps.get(name, "") or made[id(sub)].help
                cmd.subcommands[name] = made[id(sub)]
            continue
        if a.option_strings:
            takes = a.nargs != 0 and not isinstance(
                a, (argparse._StoreConstAction, argparse._CountAction, argparse.BooleanOptionalAction, argparse._HelpAction,
                    argparse._VersionAction))
            cmd.options.append(Option(list(a.option_strings), a.help or "", takes,
                                      [str(c) for c in a.choices] if a.choices else None))
        elif a.nargs != argparse.REMAINDER:
            cmd.positionals.append(Positional(a.metavar if isinstance(a.metavar, str) else a.dest, a.help or "",
                                              [str(c) for c in a.choices] if a.choices else None))
    return cmd


class _Captured(Exception):
    def __init__(self, parser):
        super().__init__("captured")
        self.parser = parser


def capture(target, prog, call_args=None):
    """The parser a command builds: `target` is "module:function".  A function named build_parser /
    make_parser / parser is called and its parser taken; any other (a main) is run with parse_args
    intercepted, so it builds its parser and stops before doing anything."""
    mod, fn = target.split(":")
    f = getattr(importlib.import_module(mod), fn)
    if fn.lstrip("_") in ("build_parser", "make_parser", "parser", "get_parser"):    # _build_parser: ns3sb
        return f()
    real = (argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args)

    def grab(self, *a, **k):
        raise _Captured(self)
    argparse.ArgumentParser.parse_args = grab
    argparse.ArgumentParser.parse_known_args = grab
    argv = sys.argv
    sys.argv = [prog]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            f() if call_args is None else f(call_args)
    except _Captured as c:
        return c.parser
    finally:
        argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args = real
        sys.argv = argv
    raise RuntimeError(f"{target} did not parse a command line")


def from_table(target, tool):
    """A tool whose commands are a table {name: (function, help)} (mufasa's COMMANDS): each function is run
    with no arguments and parse_args intercepted, and its parser becomes the command."""
    mod, attr = target.split(":")
    table = getattr(importlib.import_module(mod), attr)
    root = Command(path=[tool])
    for name, entry in table.items():
        fn, helptext = (entry[0], entry[1]) if isinstance(entry, (tuple, list)) else (entry, "")
        real = (argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args)

        def grab(self, *a, **k):
            raise _Captured(self)
        argparse.ArgumentParser.parse_args = grab
        argparse.ArgumentParser.parse_known_args = grab
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                fn([])
            sub = Command(path=[tool, name])            # no parser: a command without options
        except _Captured as c:
            sub = from_argparse(c.parser, [tool, name])
        except BaseException:                           # noqa: BLE001 - it needed something we do not give
            sub = Command(path=[tool, name])
        finally:
            argparse.ArgumentParser.parse_args, argparse.ArgumentParser.parse_known_args = real
        sub.help = helptext or sub.help
        root.subcommands[name] = sub
    return root


def from_manifest(doc, tool):
    """A Command tree from a manifest:

        [commands."list"]                 # path below the tool, words joined by blanks
        help = "..."
        options = ["--json", "-n/--dry-run", "--session=VALUE"]
        positionals = ["what"]
        words = ["probes", "spikegroups"]  # the values of the first positional
    """
    root = Command(path=[tool], help=doc.get("help", ""))
    for key, spec in (doc.get("commands") or {}).items():
        node = root
        for part in key.split():
            node = node.subcommands.setdefault(part, Command(path=node.path + [part]))
        node.help = spec.get("help", "")
        for o in spec.get("options", []):
            flags, _, val = o.partition("=")
            node.options.append(Option(flags.split("/"), "", bool(val)))
        for p in spec.get("positionals", []):
            node.positionals.append(Positional(p, "", spec.get("words")))
    for o in doc.get("options", []):
        flags, _, val = o.partition("=")
        root.options.append(Option(flags.split("/"), "", bool(val)))
    return root
