"""Tab completion for a tool, generated from its parsers (LEXICON.md §11), shared by fk, ndm, fdlc, mufasa, ns3sb, gb.

The tool hands over a `Spec`: its programs as `Command` trees (`describe(parser, ...)`, with the tool's own
`kind_of` saying what each value completes to), and the shell code that lists the values of its kinds.
The engine writes the bash, zsh and PowerShell scripts and installs them.  bash and zsh: Linux, macOS (bash
3.2 and BSD tools: `bash32_problems` checks a script) and Git Bash.  PowerShell: Windows (5.1 and 7), and
pwsh on macOS and Linux; its script holds the command tree and runs the lookup in Python (`complete`).

Kinds of value (an option's or a positional's):

  ''              nothing to offer
  files, dirs     the shell's own completion
  w:a,b,c         these words
  K               a kind of the tool's: the script calls the tool's helpers --
                    bash  _T_kind_K CUR   (when defined: it fills COMPREPLY itself)
                          _T_values K     (otherwise: prints the words, one per line)
                    zsh   _T_zkind_K      (when defined: a completion function)
                          _T_zvalues K    (otherwise: sets $reply)
  K1+K2           several kinds at one place

`T` is the tool's name with every character that is not a letter or digit as '_'.  A tool's helpers may
use `_T_awk_*` and other variables given in `Spec.variables`.  Completing runs no Python: the helpers
read the disk with globs and awk.

bash splits a word at ':' (COMP_WORDBREAKS); the script joins it again before reading the line, and its
answers keep only what follows the word's last ':', the part bash replaces.  A helper sees the joined
words in COMP_WORDS.

`Spec.aliases` [(word, program)] makes `TOOL word ...` complete as `program ...` (fk autosort ...).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SHELLS = ("bash", "zsh", "powershell")
FILES, DIRS, NOTHING = "files", "dirs", ""
_SAFE = re.compile(r"^[\w.:/@+=-]+$")


@dataclass
class Option:
    flags: list
    help: str
    takes_value: bool
    repeat: bool
    kind: str


@dataclass
class Positional:
    name: str
    help: str
    nargs: object
    kind: str


@dataclass
class Command:
    path: list                       # ["fk"], ["fk", "run"], ["fiber-autosort"]
    help: str = ""
    options: list = field(default_factory=list)
    positionals: list = field(default_factory=list)
    subcommands: list = field(default_factory=list)   # [(names, Command)]
    alias_of: str = ""               # completes as this program


@dataclass
class Spec:
    tool: str                        # the command (fk, fdlc, mufasa, ndm, ns3sb, gb)
    display: str                     # the package in the header: "fiber-kit 0.145.0" is display + version
    version: str
    commands: list                   # [Command]: the tool first, then its other programs
    bash_helpers: str = ""
    zsh_helpers: str = ""
    variables: dict = field(default_factory=dict)      # name -> value, set at the top of both scripts
    aliases: list = field(default_factory=list)        # [(word, program)]
    values: str = ""                 # "module:function" or "/path/file.py:function", called as
                                     # function(kind, cur, words, cword, variables) -> words: the tool's kinds
                                     # in Python, for PowerShell (bash and zsh use the shell helpers).  A file
                                     # is loaded alone, without its package (whose import may be slow).

    @property
    def t(self):
        return re.sub(r"\W", "_", self.tool)


def words(choices):
    """Choices as a `w:` kind (only those a shell word holds as is)."""
    good = [str(c) for c in choices if _SAFE.match(str(c))]
    return ("w:" + ",".join(good)) if good else NOTHING


def describe(parser, path, kind_of=None, help_text=""):
    """The parser as a Command tree.  kind_of(prog, dest, help, metavar, positional) -> kind."""
    kind_of = kind_of or (lambda *a: NOTHING)
    prog = path[0]
    cmd = Command(path=list(path), help=help_text or (parser.description or ""))
    for a in parser._actions:          # argparse keeps no public list of its arguments
        if isinstance(a, argparse._HelpAction):
            cmd.options.append(Option(list(a.option_strings), "show the help", False, False, NOTHING))
            continue
        if isinstance(a, argparse._SubParsersAction):
            helps = {c.dest: c.help or "" for c in a._choices_actions}
            seen = {}
            for name, sub in a.choices.items():
                seen.setdefault(id(sub), []).append(name)
            for names in seen.values():
                sub = a.choices[names[0]]
                cmd.subcommands.append((names, describe(sub, path + [names[0]], kind_of, helps.get(names[0], ""))))
            continue
        if a.option_strings:
            takes = a.nargs != 0 and not isinstance(
                a, (argparse._StoreConstAction, argparse._CountAction, argparse.BooleanOptionalAction,
                    argparse._VersionAction))
            kind = words(a.choices) if a.choices else kind_of(prog, a.dest, a.help or "", a.metavar, False)
            cmd.options.append(Option(list(a.option_strings), a.help or "", takes,
                                      isinstance(a, argparse._AppendAction), kind if takes else NOTHING))
        elif a.nargs != argparse.REMAINDER:
            kind = words(a.choices) if a.choices else kind_of(prog, a.dest, a.help or "", a.metavar, True)
            name = a.metavar if isinstance(a.metavar, str) else a.dest
            cmd.positionals.append(Positional(name, a.help or "", a.nargs, kind))
    return cmd


def short(text, limit=70):
    text = " ".join((text or "").replace("%(default)s", "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def sh_single(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def _variables(spec):
    return "".join(f"{k}={sh_single(v)}\n" for k, v in spec.variables.items())


# ── bash ─────────────────────────────────────────────────────────────────────
_BASH_ENGINE = r'''
_@T@_complete_kind() {  # $1: kind, or kinds joined by +; $2: the word being completed
  local part w
  COMPREPLY=()
  for part in ${1//+/ }; do
    case $part in
      dirs) COMPREPLY+=( $(compgen -d -- "$2") ) ;;
      files) COMPREPLY+=( $(compgen -f -- "$2") ) ;;
      w:*) w=${part#w:}; COMPREPLY+=( $(compgen -W "${w//,/ }" -- "$2") ) ;;
      *) if declare -F "_@T@_kind_$part" >/dev/null; then "_@T@_kind_$part" "$2"
         elif declare -F _@T@_values >/dev/null; then COMPREPLY+=( $(compgen -W "$(_@T@_values "$part")" -- "$2") ); fi ;;
    esac
  done
}

_@T@_complete() {  # bash splits a word at ':' (COMP_WORDBREAKS): lab:/data/x.yaml comes as lab, :, /data/x.yaml
  local -a cw=()
  local j w glue=0 ccw=0 head line=${COMP_LINE:0:COMP_POINT}
  for (( j = 0; j < ${#COMP_WORDS[@]}; j++ )); do
    w=${COMP_WORDS[j]}
    if [[ $w == : ]] && (( ${#cw[@]} > 1 )); then
      cw[${#cw[@]}-1]="${cw[${#cw[@]}-1]}:"; glue=1
    elif (( glue )) && ! [[ $j == "$COMP_CWORD" && -z $w && $line == *[[:space:]] ]]; then
      cw[${#cw[@]}-1]="${cw[${#cw[@]}-1]}$w"; glue=0
    else
      cw+=("$w"); glue=0
    fi
    (( j == COMP_CWORD )) && ccw=$(( ${#cw[@]} - 1 ))
  done
  COMP_WORDS=("${cw[@]}"); COMP_CWORD=$ccw
  _@T@_complete_words
  # bash replaces only what follows the last ':' of the word: the answers lose what precedes it
  if [[ ${cw[ccw]} == *:* ]]; then
    head=${cw[ccw]%"${cw[ccw]##*:}"}
    for (( j = 0; j < ${#COMPREPLY[@]}; j++ )); do COMPREPLY[j]=${COMPREPLY[j]#"$head"}; done
  fi
}

_@T@_complete_words() {  # COMP_WORDS with each word whole
  local cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD-1]} prog=${COMP_WORDS[0]##*/}
  local path="" w i opts subs kind="" repeats=0 vals=""
  local -a pos=()
  # `@TOOL@ <word> ...` completes as the program the word stands for
  if [[ $prog == '@TOOL@' ]] && (( COMP_CWORD >= 2 )); then
    w=""
    case ${COMP_WORDS[1]} in @ALIASES@ esac
    if [[ -n $w ]]; then
      COMP_WORDS=("$w" "${COMP_WORDS[@]:2}"); COMP_CWORD=$((COMP_CWORD - 1)); prog=$w
      cur=${COMP_WORDS[COMP_CWORD]}; prev=${COMP_WORDS[COMP_CWORD-1]}
    fi
  fi
  # the command path: the words naming (sub)commands, before the word being completed
  for (( i = 1; i < COMP_CWORD; i++ )); do
    w=${COMP_WORDS[i]}
    [[ $w == -* ]] && continue
    _@T@_canon "$prog" "$path" "$w"; w=$REPLY
    _@T@_lookup "$prog" "${path:+$path }$w" && path="${path:+$path }$w"
  done
  kind=""
  _@T@_lookup "$prog" "$path" || return
  if [[ -n $kind ]]; then
    [[ $kind == none ]] && { COMPREPLY=(); return; }
    _@T@_complete_kind "$kind" "$cur"; return
  fi
  if [[ $cur == -* ]]; then COMPREPLY=( $(compgen -W "$opts" -- "$cur") ); return; fi
  if [[ -n $subs ]]; then COMPREPLY=( $(compgen -W "$subs" -- "$cur") ); return; fi
  # which positional argument: the plain words after the command path, option values left out
  local npath n=0 seen=0 p
  npath=$(wc -w <<<"$path")
  for (( i = 1; i < COMP_CWORD; i++ )); do
    w=${COMP_WORDS[i]}; p=${COMP_WORDS[i-1]}
    [[ $w == -* || " $vals " == *" $p "* ]] && continue
    if (( seen < npath )); then seen=$((seen + 1)); continue; fi
    n=$((n + 1))
  done
  if (( n >= ${#pos[@]} )); then
    (( repeats && ${#pos[@]} )) && n=$(( ${#pos[@]} - 1 )) || { COMPREPLY=( $(compgen -W "$opts" -- "$cur") ); return; }
  fi
  w=${pos[n]}
  [[ $w == none ]] && { COMPREPLY=( $(compgen -W "$opts" -- "$cur") ); return; }
  _@T@_complete_kind "$w" "$cur"
}
'''


def _bash_entries(prog, command, out):
    if command.alias_of:
        return
    key = " ".join(command.path[1:])
    options = " ".join(f for o in command.options for f in o.flags)
    value_kinds = [f"{flag}) kind='{o.kind or 'none'}' ;;" for o in command.options if o.takes_value for flag in o.flags]
    kinds = [p.kind or "none" for p in command.positionals]
    repeats = 1 if command.positionals and command.positionals[-1].nargs in ("+", "*") else 0
    takes = " ".join(f for o in command.options if o.takes_value for f in o.flags)
    subs = " ".join(a for names, _ in command.subcommands for a in names)
    out.append(f"    '{prog}|{key}')")
    out.append(f"      opts='{options}'; subs='{subs}'; pos=({' '.join(kinds)}); repeats={repeats}; vals='{takes}'")
    out.append(("      case $prev in " + " ".join(value_kinds) + " esac ;;") if value_kinds else "      ;;")
    for _, sub in command.subcommands:
        _bash_entries(prog, sub, out)


def _bash_aliases(prog, command, out):
    """`prog|path|alias) REPLY=name ;;` for a subcommand's other names (extract-frames -> extract)."""
    for names, sub in command.subcommands:
        for alias in names[1:]:
            out.append(f"'{prog}|{' '.join(command.path[1:])}|{alias}') REPLY={names[0]} ;;")
        if not sub.alias_of:
            _bash_aliases(prog, sub, out)


def bash_script(spec):
    entries, canon = [], []
    for c in spec.commands:
        _bash_entries(c.path[0], c, entries)
        _bash_aliases(c.path[0], c, canon)
    names = " ".join(c.path[0] for c in spec.commands)
    aliases = " ".join(f"{w}) w={p} ;;" for w, p in spec.aliases) or "*) ;;"
    engine = _BASH_ENGINE.replace("@T@", spec.t).replace("@TOOL@", spec.tool).replace("@ALIASES@", aliases)
    return (f"# bash completion for {spec.display} {spec.version} ({spec.tool}), made by `{spec.tool} completion bash`;\n"
            f"# make it again after an update (`{spec.tool} install completion`).  Generated by cli-lexicon.\n"
            + _variables(spec) + spec.bash_helpers + engine
            + f"\n_{spec.t}_canon() {{  # $1 program, $2 command path, $3 a word: REPLY = the subcommand's own name\n"
            + '  case "$1|$2|$3" in ' + " ".join(canon) + " *) REPLY=$3 ;; esac\n}\n"
            + f"\n_{spec.t}_lookup() {{  # $1 program, $2 command path: sets opts, subs, pos, repeats, vals and kind\n"
            + '  case "$1|$2" in\n' + "\n".join(entries) + "\n    *) return 1 ;;\n  esac\n}\n\n"
            + f"complete -o default -o bashdefault -F _{spec.t}_complete {names}\n")


# ── zsh ──────────────────────────────────────────────────────────────────────
_ZSH_ENGINE = r'''
_@T@_zkind() {  # complete the kinds named in the LAST argument (_arguments puts compadd options before it)
  local part
  local -a alts
  for part in ${(s:+:)${@[-1]}}; do
    case $part in
      files) alts+=( 'files:file:_files' ) ;;
      dirs) alts+=( 'directories:directory:_files -/' ) ;;
      w:*) alts+=( "words:value:(${${part#w:}//,/ })" ) ;;
      *) if (( $+functions[_@T@_zkind_$part] )); then alts+=( "$part:${part%s}:_@T@_zkind_$part" )
         else alts+=( "$part:${part%s}:_@T@_zlist $part" ); fi ;;
    esac
  done
  (( $#alts )) && _alternative $alts
}

_@T@_zlist() { local -a reply; (( $+functions[_@T@_zvalues] )) && _@T@_zvalues ${@[-1]}; compadd "${@[1,-2]}" -a reply }
'''


def _zsh_text(text):
    return re.sub(r"[\[\]:'\\$`]", "", short(text))


def _zsh_name(spec, command):
    path = [command.alias_of] if command.alias_of else command.path
    return f"_{spec.t}_c_" + "_".join(re.sub(r"\W", "_", p) for p in path)


def _zsh_action(spec, kind):
    if not kind:
        return " "
    if kind == FILES:
        return "_files"
    if kind == DIRS:
        return "_files -/"
    return f"_{spec.t}_zkind {kind}"


def _zsh_functions(spec, command):
    name = _zsh_name(spec, command)
    specs = []
    for o in command.options:
        value = f":{o.flags[-1].lstrip('-')}:{_zsh_action(spec, o.kind)}" if o.takes_value else ""
        text = f"[{_zsh_text(o.help)}]"
        if len(o.flags) == 1:
            specs.append(f"'{'*' if o.repeat else ''}{o.flags[0]}{text}{value}'")
        else:
            group = "*" if o.repeat else "(" + " ".join(o.flags) + ")"
            specs.append(f"'{group}'{{{','.join(o.flags)}}}'{text}{value}'")
    lines = [f"{name}() {{"]
    if command.subcommands:
        lines += ['  local curcontext="$curcontext" state line ret=1', "  typeset -A opt_args"]
        lines.append("  _arguments -C " + " ".join(specs + ["'1: :->command'", "'*:: :->args'"]) + " && ret=0")
        lines.append("  case $state in")
        described = [f"'{a}:{_zsh_text(sub.help)}'" for names, sub in command.subcommands for a in names]
        lines.append("    command) local -a commands; commands=(" + " ".join(described) + ")")
        lines.append(f"      _describe -t commands '{' '.join(command.path)} command' commands && ret=0 ;;")
        lines.append("    args) case $line[1] in")
        for names, sub in command.subcommands:
            lines.append(f"        {'|'.join(names)}) {_zsh_name(spec, sub)} && ret=0 ;;")
        lines.append("      esac ;;")
        lines.append("  esac")
        lines.append("  return ret")
    else:
        for p in command.positionals:
            text = _zsh_text(p.help) or p.name
            act = _zsh_action(spec, p.kind)
            if p.nargs in ("+", "*"):
                specs.append(f"'*:{text}:{act}'")
            elif p.nargs == "?":
                specs.append(f"'::{text}:{act}'")
            else:
                specs.append(f"':{text}:{act}'")
        lines.append("  _arguments -s -S " + " ".join(specs))
    lines.append("}")
    out = ["\n".join(lines)]
    for _, sub in command.subcommands:
        if not sub.alias_of:
            out += _zsh_functions(spec, sub)
    return out


def zsh_script(spec):
    names = [c.path[0] for c in spec.commands]
    body = "\n\n".join(f for c in spec.commands for f in _zsh_functions(spec, c))
    dispatch = "\n".join(f"    {n}) {_zsh_name(spec, c)} \"$@\" ;;" for n, c in zip(names, spec.commands))
    return ("#compdef " + " ".join(names) + "\n"
            f"# zsh completion for {spec.display} {spec.version} ({spec.tool}), made by `{spec.tool} completion zsh`;\n"
            f"# make it again after an update (`{spec.tool} install completion`).  Generated by cli-lexicon.\n"
            + _variables(spec) + spec.zsh_helpers + _ZSH_ENGINE.replace("@T@", spec.t) + "\n" + body + "\n\n"
            f"_{spec.t}_main() {{\n  case $service in\n" + dispatch + "\n  esac\n}\n\n"
            f"if [[ $zsh_eval_context[-1] == loadautofunc ]]; then\n  _{spec.t}_main \"$@\"\nelse\n"
            f"  compdef _{spec.t}_main " + " ".join(names) + "\nfi\n")


def script(spec, shell):
    if shell == "bash":
        return bash_script(spec)
    if shell == "powershell":
        return powershell_script(spec)
    if shell == "zsh":
        return zsh_script(spec)
    raise ValueError(f"no completion for {shell!r}: use one of {', '.join(SHELLS)}")


def stamp(path):
    """(display, version) from an installed script's header, or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            head = fh.read(400)
    except OSError:
        return None
    m = re.search(r"completion for (\S+) (\S+) \(", head)
    return (m.group(1), m.group(2)) if m else None


# ── PowerShell (Windows; also pwsh on macOS and Linux) ──────────────────────
# PowerShell has no shell code for the tool's kinds, and starting the tool for every key press is slow
# (fk's parsers take seconds), so the script holds the command tree as JSON and hands it, with the words
# of the line, to `python -m cli_lexicon.completion complete` (`complete` below: the same lookup as the
# bash script).  The tool's own kinds come from `Spec.values` (a light Python function); files, folders
# and words need nothing of the tool.

def _command_dict(c):
    return {"path": c.path, "help": c.help, "alias_of": c.alias_of,
            "options": [{"flags": o.flags, "help": o.help, "takes_value": o.takes_value, "kind": o.kind}
                        for o in c.options],
            "positionals": [{"name": p.name, "nargs": p.nargs if isinstance(p.nargs, (int, str)) or p.nargs is None
                             else str(p.nargs), "kind": p.kind} for p in c.positionals],
            "subcommands": [[list(names), _command_dict(sub)] for names, sub in c.subcommands]}


def tree(spec):
    """The spec as plain data (what the PowerShell script holds)."""
    return {"tool": spec.tool, "aliases": [list(a) for a in spec.aliases], "values": spec.values,
            "variables": dict(spec.variables), "commands": [_command_dict(c) for c in spec.commands]}


def tree_json(spec):
    import json
    return json.dumps(tree(spec), ensure_ascii=True, separators=(",", ":"))


_EXTS = (".exe", ".cmd", ".bat", ".ps1", ".py", ".pyw")


def _program(word):
    name = re.split(r"[\\/]", word)[-1]
    low = name.lower()
    for ext in _EXTS:
        if low.endswith(ext):
            return name[: -len(ext)]
    return name


def _paths(cur, dirs_only):
    """Files and folders starting with `cur`: (text, type) with folders ending in a separator."""
    seps = "\\/" if os.sep == "\\" else "/"
    cut = max(cur.rfind(c) for c in seps)
    head, stem = (cur[: cut + 1], cur[cut + 1:]) if cut >= 0 else ("", cur)
    sep = cur[cut] if cut >= 0 else os.sep
    folder = os.path.expanduser(head) if head else "."
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    out = []
    for n in names:
        if not n.startswith(stem) or (n.startswith(".") and not stem.startswith(".")):
            continue
        is_dir = os.path.isdir(os.path.join(folder, n))
        if is_dir:
            out.append((head + n + sep, "ProviderContainer", ""))
        elif not dirs_only:
            out.append((head + n, "ProviderItem", ""))
    return out


def _load_values(ref):
    if not ref:
        return None
    try:
        import importlib
        import importlib.util
        mod, fn = ref.rsplit(":", 1)
        if mod.endswith(".py"):
            spec = importlib.util.spec_from_file_location("_cli_lexicon_values", mod)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return getattr(module, fn)
        return getattr(importlib.import_module(mod), fn)
    except Exception:                                   # noqa: BLE001 - completion never fails loudly
        return None


def _kind(kind, cur, words, cword, values, variables=None):
    out = []
    for part in (kind or "").split("+"):
        if part == FILES:
            out += _paths(cur, False)
        elif part == DIRS:
            out += _paths(cur, True)
        elif part.startswith("w:"):
            out += [(w, "ParameterValue", "") for w in part[2:].split(",") if w and w.startswith(cur)]
        elif part and values is not None:
            try:
                got = values(part, cur, list(words), cword, dict(variables or {}))
            except Exception:                           # noqa: BLE001
                got = []
            out += [(str(w), "ParameterValue", "") for w in got or () if str(w).startswith(cur)]
    seen, unique = set(), []
    for item in out:
        if item[0] not in seen:
            seen.add(item[0])
            unique.append(item)
    return unique


def complete(data, words, cword, values=None):
    """The completions of words[cword], as (text, type, help); `data` is `tree(spec)`.

    The lookup of the bash script: the program (aliases followed), the command path, then the value of
    the option before the word, an option, a subcommand, or the positional argument the word is."""
    words = list(words)
    while len(words) <= cword:                          # PowerShell 5.1 drops an empty last argument
        words.append("")
    cur = words[cword]
    if values is None:
        values = _load_values(data.get("values", ""))
    programs = {c["path"][0]: c for c in data["commands"]}
    prog = _program(words[0])
    if prog == data["tool"] and cword >= 2:
        alias = dict(map(tuple, data.get("aliases", []))).get(words[1])
        if alias:
            words, cword, prog = [alias] + words[2:], cword - 1, alias
    cmd = programs.get(prog)
    if cmd is None:
        return []
    takes = {}

    def value_flags(c):
        return {f: o["kind"] for o in c["options"] if o["takes_value"] for f in o["flags"]}
    takes = value_flags(cmd)
    depth, plain = 0, []
    i = 1
    while i < cword:
        w = words[i]
        if w.startswith("-"):
            if w in takes and "=" not in w:
                i += 1                                  # its value
            i += 1
            continue
        sub = next((s for names, s in cmd["subcommands"] if w in names), None) if not plain else None
        if sub is not None:
            if sub.get("alias_of") and sub["alias_of"] in programs:
                sub = programs[sub["alias_of"]]
            cmd, depth = sub, depth + 1
            takes = value_flags(cmd)
        else:
            plain.append(w)
        i += 1
    prev = words[cword - 1] if cword >= 1 else ""
    if cword >= 1 and prev in takes:
        return _kind(takes[prev], cur, words, cword, values, data.get('variables'))
    options = [(f, "ParameterName", o["help"]) for o in cmd["options"] for f in o["flags"] if f.startswith(cur)]
    if cur.startswith("-"):
        return options
    if cmd["subcommands"] and not plain:
        return [(n, "ParameterValue", s["help"]) for names, s in cmd["subcommands"] for n in names if n.startswith(cur)]
    pos = cmd["positionals"]
    n = len(plain)
    if n >= len(pos):
        if pos and pos[-1]["nargs"] in ("+", "*"):
            n = len(pos) - 1
        else:
            return options
    if not pos[n]["kind"]:
        return options
    return _kind(pos[n]["kind"], cur, words, cword, values, data.get('variables'))


def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


_PS_ENGINE = r'''
Register-ArgumentCompleter -Native -CommandName @(@NAMES@) -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $tree = @'
@TREE@
'@
    $before = @($commandAst.CommandElements | Where-Object { $_.Extent.StartOffset -lt $cursorPosition })
    if ($before.Count -eq 0) { return }
    $words = @($before | ForEach-Object { $_.Extent.Text })
    if ($before[-1].Extent.EndOffset -lt $cursorPosition) { $words += '' } else { $words[-1] = $wordToComplete }
    $cword = $words.Count - 1
    $lines = $tree | & @PYTHON@ -X utf8 -m cli_lexicon.completion complete $cword @words 2>$null
    foreach ($line in @($lines)) {
        $f = "$line" -split "`t", 3
        if ($f.Count -lt 3 -or $f[0] -eq '') { continue }
        $text = $f[0]
        if ($text -match '[\s''"`$&;(){}@,|<>#]') { $text = "'" + ($text -replace "'", "''") + "'" }
        $tip = if ($f[2]) { $f[2] } else { $f[0] }
        [System.Management.Automation.CompletionResult]::new($text, $f[0], $f[1], $tip)
    }
}
'''


def powershell_script(spec, python=None):
    """The PowerShell script: a native argument completer for each program of the spec.  `python` is the
    interpreter that runs the lookup (default: this one, which has cli-lexicon and the tool)."""
    names = []
    for c in spec.commands:
        names += [c.path[0], c.path[0] + ".exe"]
    return (f"# powershell completion for {spec.display} {spec.version} ({spec.tool}), made by "
            f"`{spec.tool} completion powershell`;\n"
            f"# make it again after an update (`{spec.tool} install completion`).  Generated by cli-lexicon.\n"
            + _PS_ENGINE.replace("@NAMES@", ", ".join(_ps_quote(n) for n in names))
            .replace("@PYTHON@", _ps_quote(python or sys.executable))
            .replace("@TREE@", tree_json(spec)))


def _complete_main(argv):
    """python -m cli_lexicon.completion complete [--] CWORD WORDS...: the tree (JSON) on stdin."""
    import json
    if argv and argv[0] == "--":
        argv = argv[1:]
    try:
        cword, words = int(argv[0]), argv[1:]
        data = json.loads(sys.stdin.read())
    except (IndexError, ValueError):
        return 2
    for text, kind, tip in complete(data, words, cword):
        print(f"{text}\t{kind}\t{' '.join(str(tip).split())}")
    return 0


# ── macOS: bash 3.2 ──────────────────────────────────────────────────────────
_BASH4 = [(re.compile(p), what) for p, what in (
    (r"\b(mapfile|readarray)\b", "mapfile/readarray (bash 4)"),
    (r"\b(declare|local|typeset)\s+-[a-zA-Z]*A", "associative arrays (bash 4)"),
    (r"\$\{[^}]*(,,|\^\^)\}", "case conversion ${x,,} (bash 4)"),
    (r"\[-\d+\]\}", "negative array index (bash 4.3)"),
    (r";;&|;&\s", "case fall-through ;& ;;& (bash 4)"),
    (r"\bcoproc\b", "coproc (bash 4)"),
    (r"\bcompopt\b", "compopt (bash 4)"),
    (r"\|&", "|& (bash 4)"),
    (r"shopt -s globstar", "globstar (bash 4)"),
    (r"\bfind\b[^\n|]*-printf", "find -printf (GNU only)"),
    (r"\bstat -c", "stat -c (GNU only)"),
    (r"\bsed -[a-zA-Z]*r", "sed -r (GNU only)"),
    (r"\breadlink -f", "readlink -f (GNU only before macOS 12.3)"),
    (r"\bgrep -[a-zA-Z]*P", "grep -P (GNU only)"),
    (r"\b(gensub|asort|asorti|strftime)\(", "gawk functions"),
)]


def bash32_problems(text):
    """What in a bash script needs more than macOS's bash 3.2 and BSD tools: [(line number, what)]."""
    out = []
    for no, line in enumerate(text.splitlines(), 1):
        code = line.split(" #", 1)[0] if not line.lstrip().startswith("#") else ""
        for rx, what in _BASH4:
            if rx.search(code):
                out.append((no, what))
    return out


# ── installing ───────────────────────────────────────────────────────────────
_ZSH_LOADERS = re.compile(
    r"^\s*(autoload\b.*\bcompinit\b|compinit\b|(source|\.)\s+\S*oh-my-zsh\.sh\b|zinit\b|antigen\s+apply\b"
    r"|zplug\s+load\b|source\s+\S*(prezto|zim)\S*)", re.M)
_BASH_COMPLETION_V2 = ("/usr/share/bash-completion/bash_completion",
                       "/usr/local/share/bash-completion/bash_completion",
                       "/opt/homebrew/share/bash-completion/bash_completion")


def detect_shell(environ=None, platform=None):
    """The user's shell: $SHELL's (bash, zsh; also Git Bash on Windows), else PowerShell on Windows."""
    environ = environ if environ is not None else os.environ
    platform = sys.platform if platform is None else platform
    name = Path(environ.get("SHELL", "")).name
    for ext in (".exe",):
        name = name[: -len(ext)] if name.endswith(ext) else name
    if name in ("bash", "zsh"):
        return name
    if name in ("pwsh", "powershell") or platform.startswith("win"):
        return "powershell"
    return None


def _tilde(path, home):
    """`path` as one word of a startup file: ~/... when it is under home, and quoted when it holds
    anything but letters, digits and _@%+=:,./- ($XDG_DATA_HOME may hold a blank, or $(...))."""
    def word(s):
        return s if re.fullmatch(r"[\w@%+=:,./-]+", s) else sh_single(s)
    try:
        return "~/" + word(str(Path(path).relative_to(home)))
    except ValueError:
        return word(str(path))


OLD_FORM = "`{tool} completion install` is now `{tool} install completion`"


def _add_to_rc(rc, block, mark, tool, before=None, dry_run=False):
    text = rc.read_text(encoding="utf-8") if rc.is_file() else ""
    if f"# {tool} tab completion (added by" in text:          # this line, or one by `TOOL completion install`
        return f"{rc} already has the completion line"
    found = before.search(text) if before is not None else None
    lines = block.rstrip("\n") + "\n"
    new = (text[:found.start()] + lines + "\n" + text[found.start():] if found
           else text + ("\n" if text and not text.endswith("\n") else "") + ("\n" if text else "") + lines)
    if dry_run:
        return f"would add to {rc}:\n{lines}"
    if text:
        backup = rc.with_name(rc.name + f".{tool}-backup")
        if not backup.exists():
            backup.write_text(text, encoding="utf-8")
    rc.parent.mkdir(parents=True, exist_ok=True)
    rc.write_text(new, encoding="utf-8")
    return f"added to {rc}" + (" (before completion is loaded)" if found else "") + f":\n{lines}"


def targets(tool, shell, home=None, environ=None, platform=None):
    """Where `install` writes the script for `shell`."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path(home) if home is not None else Path.home()
    if shell == "powershell":
        if platform.startswith("win"):
            base = Path(environ["LOCALAPPDATA"]) if environ.get("LOCALAPPDATA") else home / "AppData" / "Local"
            return base / "cli-lexicon" / "completions" / f"{tool}.ps1"
        data = Path(environ["XDG_DATA_HOME"]) if environ.get("XDG_DATA_HOME") else home / ".local" / "share"
        return data / "powershell" / "completions" / f"{tool}.ps1"
    if shell == "zsh":
        return home / ".zfunc" / f"_{tool}"
    data = Path(environ["XDG_DATA_HOME"]) if environ.get("XDG_DATA_HOME") else home / ".local" / "share"
    return data / "bash-completion" / "completions" / tool


def powershell_profiles(home=None, environ=None, platform=None, run=None):
    """The PowerShell profiles (all hosts, this user) to add the line to: asked of pwsh and of Windows
    PowerShell where they are installed (Documents may be in OneDrive), else the usual place."""
    import shutil
    import subprocess
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path(home) if home is not None else Path.home()
    run = run or subprocess.run
    found = []
    for exe in ("pwsh", "powershell"):
        path = shutil.which(exe, path=environ.get("PATH"))
        if not path:
            continue
        try:
            r = run([path, "-NoLogo", "-NoProfile", "-Command", "$PROFILE.CurrentUserAllHosts"],
                    capture_output=True, text=True, timeout=20)
            line = (r.stdout or "").strip().splitlines()
            if r.returncode == 0 and line and line[-1].strip() and Path(line[-1].strip()) not in found:
                found.append(Path(line[-1].strip()))
        except (OSError, subprocess.SubprocessError):
            continue
    if not found:
        found = [home / "Documents" / "PowerShell" / "profile.ps1" if platform.startswith("win")
                 else home / ".config" / "powershell" / "profile.ps1"]
    return found


def _install_powershell(tool, text, target, home, environ, platform, dry_run, profiles):
    mark = f"# {tool} tab completion (added by `{tool} install completion`)"
    profiles = [Path(p) for p in (profiles if profiles is not None
                                  else powershell_profiles(home, environ, platform))]
    done = []
    if dry_run:
        done.append(f"would write {target}")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        done.append(f"wrote {target}")
    quoted = "'" + str(target).replace("'", "''") + "'"
    block = f"{mark}\nif (Test-Path {quoted}) {{ . {quoted} }}\n"
    for rc in profiles:
        done.append(_add_to_rc(rc, block, mark, tool, dry_run=dry_run))
    if not dry_run:
        done.append("then open a new PowerShell; if it says running scripts is disabled: "
                    "Set-ExecutionPolicy -Scope CurrentUser RemoteSigned")
        done.append(f"after an update run `{tool} install completion` again")
    return done


def install(tool, text, names=(), shell=None, *, home=None, environ=None, platform=None, dry_run=False,
            profiles=None):
    """Install the script `text` of `tool` for `shell` (default: the login shell); what was done, as lines.

    zsh: ~/.zfunc/_TOOL, and `fpath=(~/.zfunc $fpath)` in ~/.zshrc before completion is loaded.
    bash: ~/.local/share/bash-completion/completions/TOOL plus a link named after each of `names` (so
    bash-completion 2 loads it when any of them is completed); without bash-completion 2 (or on macOS) a
    line sourcing the file in ~/.bashrc (~/.bash_profile).
    powershell: %LOCALAPPDATA%\\cli-lexicon\\completions\\TOOL.ps1 (on macOS and Linux
    ~/.local/share/powershell/completions/TOOL.ps1), and a line loading it in the PowerShell profiles
    (`profiles`, default `powershell_profiles()`).  A startup file is copied to <file>.TOOL-backup before
    its first change."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path(home) if home is not None else Path.home()
    mark = f"# {tool} tab completion (added by `{tool} install completion`)"
    shell = shell or detect_shell(environ, platform)
    if shell not in SHELLS:
        raise ValueError(f"cannot tell the shell from $SHELL ({environ.get('SHELL', 'unset')!r}): "
                         f"name one, `{tool} install completion --shell bash`, `zsh` or `powershell`")
    target = targets(tool, shell, home, environ, platform)
    if shell == "powershell":
        return _install_powershell(tool, text, target, home, environ, platform, dry_run, profiles)
    folder = target.parent
    if shell == "zsh":
        zdot = environ.get("ZDOTDIR")
        rc = (Path(zdot) if zdot else home) / ".zshrc"
        block = f"{mark}\nfpath=({_tilde(folder, home)} $fpath)\n"
        rc_text = rc.read_text(encoding="utf-8") if rc.is_file() else ""
        if not _ZSH_LOADERS.search(rc_text):
            block += "autoload -Uz compinit && compinit\n"
        after = "open a new shell (if it still completes the old way: rm -f ~/.zcompdump*; exec zsh)"
        links = []
    else:
        macos = platform == "darwin"
        rc = home / (".bash_profile" if macos else ".bashrc")
        loader = next((p for p in _BASH_COMPLETION_V2 if Path(p).is_file()), None)
        src = _tilde(target, home)
        block = None if loader and not macos else f"{mark}\n[ -f {src} ] && . {src}\n"
        after = "open a new shell"
        links = [n for n in names if n != tool]
    done = []
    if dry_run:
        done.append(f"would write {target}" + (f" and {len(links)} links beside it" if links else ""))
    else:
        folder.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        for n in links:
            lk = folder / n
            if lk.is_symlink() or lk.exists():
                if not lk.is_symlink():
                    continue                    # a file of someone else's: left alone
                lk.unlink()
            lk.symlink_to(tool)
        done.append(f"wrote {target}" + (f" and {len(links)} links beside it (one per command)" if links else ""))
    if block is not None:
        done.append(_add_to_rc(rc, block, mark, tool, before=_ZSH_LOADERS if shell == "zsh" else None, dry_run=dry_run))
    elif shell == "bash":
        done.append("bash-completion loads it from there by itself")
    if not dry_run:
        done.append(f"then {after}; after an update run `{tool} install completion` again")
    return done


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "complete":
        sys.exit(_complete_main(sys.argv[2:]))
    print("usage: python -m cli_lexicon.completion complete [--] CWORD WORDS...  (the tree as JSON on stdin)",
          file=sys.stderr)
    sys.exit(2)
