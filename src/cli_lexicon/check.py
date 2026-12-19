"""Check a command line against the lexicon.

Rules (each finding names its rule, the command and the spelling):

  L1 core verbs       the tool has help, version, doctor and completion
  L2 reserved short   a reserved short option (-n, -p, -y, ...) means only its long option
  L3 avoided option   a long option the lexicon spells otherwise (--overwrite -> --force)
  L4 avoided verb     a verb the lexicon spells otherwise (rm -> clean); an alias without its verb
  L5 --json           list, info, status, version and doctor take --json
  L6 destructive      clean / purge take --dry-run and --yes
  L7 names            verbs and options are lowercase words joined by '-'
  L8 help             every command has a one-line help
  L9 context          the context option is --project or --session as the tool declares, never the other
  L10 run range       run takes --from and --to
  L11 dry run         copy, install, upgrade and run take --dry-run (and copy --force)

A project's cli-lexicon.toml may exempt a finding ([[exempt]] rule, where, spelling, reason, until): it is
reported as exempt and does not fail the check.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

LEVELS = ("error", "warn", "info")


@dataclass
class Finding:
    rule: str
    level: str
    where: str
    spelling: str
    message: str
    exempt: str = ""          # the reason, when the project exempts it

    def as_dict(self):
        return dict(rule=self.rule, level=self.level, where=self.where, spelling=self.spelling,
                    message=self.message, exempt=self.exempt)


def _avoid_index(table):
    out = {}
    for canon, spec in table.items():
        for a in spec.get("avoid", []) or []:
            out[a] = canon
    return out


def check(root, lex, declare=None):
    """[Finding] for the Command tree `root` against the lexicon `lex` (lexicon.toml as a dict) and the
    project's declaration `declare` (its cli-lexicon.toml as a dict, or None)."""
    declare = declare or {}
    verbs, opts = lex["verbs"], lex["options"]
    short_of = {long: spec["short"] for long, spec in opts.items() if spec.get("short")}
    long_of_short = {s: long for long, s in short_of.items()}
    avoid_opt, avoid_verb = _avoid_index(opts), _avoid_index(verbs)
    alias_of = {a: v for v, spec in verbs.items() for a in spec.get("aliases", []) or []}
    verb_re = re.compile(lex["names"]["verb"])
    opt_re = re.compile(lex["names"]["option"])
    context = declare.get("context", "")
    other = {"project": "--session", "session": "--project"}.get(context)
    f = []

    def add(rule, level, cmd, spelling, msg):
        f.append(Finding(rule, level, cmd.where, spelling, msg))

    # L1: the core verbs at the top
    top = set(root.subcommands)
    for v, spec in verbs.items():
        if spec.get("core") and v not in top:
            alt = {"help": "-h/--help", "version": "--version"}.get(v)
            have_alt = alt and any(set(alt.split("/")) & set(o.flags) for o in root.options)
            add("L1", "warn" if have_alt else "error", root, v,
                f"no `{root.path[0]} {v}`" + (f" (only {alt})" if have_alt else ""))
    for cmd in root.walk():
        # L2 / L3 / L7 / L9: options
        for o in cmd.options:
            for s in o.short:
                want = long_of_short.get(s)
                if want and want not in o.long:
                    add("L2", "error", cmd, s, f"{s} is reserved for {want}; here it means "
                        + ("/".join(o.long) if o.long else "a value of its own"))
            for lg in o.long:
                canon = avoid_opt.get(lg)
                if canon:
                    if canon in o.long:
                        add("L3", "info", cmd, lg, f"{lg} kept as an alias of {canon}")
                    else:
                        add("L3", "error", cmd, lg, f"{lg} is spelt {canon}")
                if not opt_re.match(lg):
                    add("L7", "warn", cmd, lg, "an option is lowercase words joined by '-'")
                if other and lg == other:
                    add("L9", "error", cmd, lg, f"the tool's context is the {context}: --{context}, not {lg}")
                want_s = short_of.get(lg)
                if want_s and o.short and want_s not in o.short:
                    add("L2", "warn", cmd, "/".join(o.short), f"{lg}'s short option is {want_s}")
        # L4 / L7 / L8: subcommands
        for name, sub in cmd.subcommands.items():
            if len(cmd.path) == 1 or cmd.path[-1] in verbs:      # verbs: the tool's own words, not list nouns
                canon = avoid_verb.get(name)
                if canon:
                    add("L4", "error", cmd, name, f"`{name}` is spelt `{canon}`")
                if name in alias_of and alias_of[name] not in cmd.subcommands and len(cmd.path) == 1:
                    add("L4", "warn", cmd, name, f"`{name}` is an alias of `{alias_of[name]}`, which is missing")
            if not verb_re.match(name) and not name.startswith("fiber-") and len(cmd.path) == 1:
                add("L7", "warn", cmd, name, "a verb is lowercase words joined by '-'")
            if not (sub.help or "").strip():
                add("L8", "warn", cmd, name, "no help")
        # L5 / L6 / L10: what a verb takes
        verb = cmd.path[1] if len(cmd.path) > 1 else ""
        verb = alias_of.get(verb, verb)
        if len(cmd.path) == 2 and verb in verbs:
            have = {lg for o in cmd.options for lg in o.long}
            for need in verbs[verb].get("options", []) or []:
                if need in have:
                    continue
                if need == "--json" and verb not in ("list", "info", "status", "version", "doctor"):
                    continue
                if cmd.subcommands:                       # list probes / list steps: the options are below
                    below = all(need in {lg for o in s.options for lg in o.long} for s in cmd.subcommands.values())
                    if below:
                        continue
                destructive = verbs[verb].get("destructive")
                rule = {"--json": "L5", "--from": "L10", "--to": "L10"}.get(need)
                if rule is None:
                    rule = "L6" if destructive and need in ("--dry-run", "--yes") else "L11"
                level = "error" if rule == "L6" else ("info" if rule == "L11" and need == "--force" else "warn")
                add(rule, level, cmd, need, f"`{verb}` takes {need}")
    # exemptions
    for x in declare.get("exempt", []) or []:
        for fi in f:
            if fi.rule == x.get("rule") and fi.where == x.get("where", fi.where) \
                    and fi.spelling == x.get("spelling", fi.spelling) and not fi.exempt:
                fi.exempt = x.get("reason", "exempt") + (f" (until {x['until']})" if x.get("until") else "")
    return f


def summary(findings):
    n = {lv: sum(1 for x in findings if x.level == lv and not x.exempt) for lv in LEVELS}
    n["exempt"] = sum(1 for x in findings if x.exempt)
    return n
