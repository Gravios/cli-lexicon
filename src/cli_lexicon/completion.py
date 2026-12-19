"""Tab completion for a tool, generated from its parsers (LEXICON.md §11), shared by fk, ndm, fdlc and mufasa.

The tool hands over a `Spec`: its programs as `Command` trees (`describe(parser, ...)`, with the tool's own
`kind_of` saying what each value completes to), and the shell code that lists the values of its kinds.
The engine writes the bash and zsh scripts and installs them.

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

`Spec.aliases` [(word, program)] makes `TOOL word ...` complete as `program ...` (fk autosort ...).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SHELLS = ("bash", "zsh")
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
    tool: str                        # the command (fk, fdlc, mufasa, ndm)
    display: str                     # the package in the header: "fiber-kit 0.145.0" is display + version
    version: str
    commands: list                   # [Command]: the tool first, then its other programs
    bash_helpers: str = ""
    zsh_helpers: str = ""
    variables: dict = field(default_factory=dict)      # name -> value, set at the top of both scripts
    aliases: list = field(default_factory=list)        # [(word, program)]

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

_@T@_complete() {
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
            f"# make it again after an update (`{spec.tool} completion install`).  Generated by cli-lexicon.\n"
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
    dispatch = "\n".join(f"    {n}) {_zsh_name(spec, c)} \"$@\" ;;" for n, c in zip(names, spec.commands, strict=True))
    return ("#compdef " + " ".join(names) + "\n"
            f"# zsh completion for {spec.display} {spec.version} ({spec.tool}), made by `{spec.tool} completion zsh`;\n"
            f"# make it again after an update (`{spec.tool} completion install`).  Generated by cli-lexicon.\n"
            + _variables(spec) + spec.zsh_helpers + _ZSH_ENGINE.replace("@T@", spec.t) + "\n" + body + "\n\n"
            f"_{spec.t}_main() {{\n  case $service in\n" + dispatch + "\n  esac\n}\n\n"
            f"if [[ $zsh_eval_context[-1] == loadautofunc ]]; then\n  _{spec.t}_main \"$@\"\nelse\n"
            f"  compdef _{spec.t}_main " + " ".join(names) + "\nfi\n")


def script(spec, shell):
    if shell == "bash":
        return bash_script(spec)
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


# ── installing ───────────────────────────────────────────────────────────────
_ZSH_LOADERS = re.compile(
    r"^\s*(autoload\b.*\bcompinit\b|compinit\b|(source|\.)\s+\S*oh-my-zsh\.sh\b|zinit\b|antigen\s+apply\b"
    r"|zplug\s+load\b|source\s+\S*(prezto|zim)\S*)", re.M)
_BASH_COMPLETION_V2 = ("/usr/share/bash-completion/bash_completion",
                       "/usr/local/share/bash-completion/bash_completion",
                       "/opt/homebrew/share/bash-completion/bash_completion")


def detect_shell(environ=None):
    name = Path((environ if environ is not None else os.environ).get("SHELL", "")).name
    return name if name in SHELLS else None


def _tilde(path, home):
    try:
        return "~/" + str(Path(path).relative_to(home))
    except ValueError:
        return str(path)


def _add_to_rc(rc, block, mark, tool, before=None, dry_run=False):
    text = rc.read_text(encoding="utf-8") if rc.is_file() else ""
    if mark in text:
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


def targets(tool, shell, home=None, environ=None):
    """Where `install` writes the script for `shell`."""
    environ = os.environ if environ is None else environ
    home = Path(home) if home is not None else Path.home()
    if shell == "zsh":
        return home / ".zfunc" / f"_{tool}"
    data = Path(environ["XDG_DATA_HOME"]) if environ.get("XDG_DATA_HOME") else home / ".local" / "share"
    return data / "bash-completion" / "completions" / tool


def install(tool, text, names=(), shell=None, *, home=None, environ=None, platform=None, dry_run=False):
    """Install the script `text` of `tool` for `shell` (default: the login shell); what was done, as lines.

    zsh: ~/.zfunc/_TOOL, and `fpath=(~/.zfunc $fpath)` in ~/.zshrc before completion is loaded.
    bash: ~/.local/share/bash-completion/completions/TOOL plus a link named after each of `names` (so
    bash-completion 2 loads it when any of them is completed); without bash-completion 2 (or on macOS) a
    line sourcing the file in ~/.bashrc (~/.bash_profile).  A startup file is copied to
    <file>.TOOL-backup before its first change."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    home = Path(home) if home is not None else Path.home()
    shell = shell or detect_shell(environ)
    mark = f"# {tool} tab completion (added by `{tool} completion install`)"
    if platform.startswith("win"):
        raise ValueError("tab completion is for bash and zsh; Windows shells are not supported")
    if shell not in SHELLS:
        raise ValueError(f"cannot tell the shell from $SHELL ({environ.get('SHELL', 'unset')!r}): "
                         f"name one, `{tool} completion install --shell bash` or `--shell zsh`")
    target = targets(tool, shell, home, environ)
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
        done.append(f"then {after}; after an update run `{tool} completion install` again")
    return done
