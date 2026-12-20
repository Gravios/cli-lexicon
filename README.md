# cli-lexicon

One command-line vocabulary for **fk** (fiber-kit), **ndm** (neurosuite-3), **fdlc** (FreeDLC),
**mufasa** and **ns3sb** (ns3-sort-bench), and a checker that holds each tool to it.

* [LEXICON.md](LEXICON.md) — the lexicon in prose: grammar, core and shared verbs, reserved options,
  context, exit codes, output, destructive verbs, names, help, completion.
* [lexicon.toml](lexicon.toml) — the same, for programs (the checker reads it).
* [docs/survey-2026-12-19.md](docs/survey-2026-12-19.md) — the first four command lines side by side, what
  each breaks, and the change each needs; ns3sb, which joined on 2026-12-20, at its end.

## Check a tool

```bash
pip install -e .                    # Python >= 3.9 (on 3.9 and 3.10 it needs tomli, installed with it)
cli-lexicon check --entry fiber_kit.plan_steps:main --tool fk --path ~/fiber-kit/src
cli-lexicon check --entry deeplabcut.workspace.cli:build_parser --tool fdlc --path ~/FreeDLC
cli-lexicon check --table mufasa.cli.commands:COMMANDS --tool mufasa --path ~/mufasa
cli-lexicon check --entry ns3_sort_bench.cli.main:_build_parser --tool ns3sb --path ~/ns3-sort-bench/src
cli-lexicon check --manifest examples/ndm.toml             # ndm: a bash front end, described in TOML
cli-lexicon list verbs | options | exit                     # the lexicon itself
```

The checker reads an argparse parser without running the tool (a `build_parser` or `_build_parser` is
called; a `main` runs with `parse_args` intercepted), a table of commands whose functions each build a parser, or a manifest.
Rules L1-L11 are listed in `src/cli_lexicon/check.py`; errors exit 1.

## Shared code

* `cli_lexicon.completion` — tab completion generated from a tool's parsers (§11): the tool describes its
  programs (`describe(parser, path, kind_of)`) and gives the shell helpers that list its values; the engine
  writes the bash, zsh and PowerShell scripts (aliases such as `fk autosort` → `fiber-autosort` included)
  and installs them (`install`): Linux, macOS (bash 3.2, zsh; `bash32_problems` checks a script) and
  Windows (PowerShell 5.1 and 7, Git Bash). For PowerShell a tool gives its kinds of value in Python
  (`Spec.values = "module:function"`, or `"/path/file.py:function"` to load one file without its package,
  called as `function(kind, cur, words, cword, variables)` with the spec's `variables`).
  `stamp(path)` reads the tool and version an installed script was made by.
* `cli_lexicon.report` — the `doctor` report (§2): ok / warn / FAIL lines, `--json`, exit 1 on a failure.

Both have no dependencies; the projects depend on cli-lexicon for them.

## In a project

A project keeps a `cli-lexicon.toml` beside its code:

```toml
tool = "fk"
context = "session"              # or "project"
lexicon = 1                      # the lexicon version it conforms to

[[exempt]]                       # a finding it cannot fix yet
rule = "L2"
where = "fdlc extract"
spelling = "-n"
reason = "-n is the frame count until 0.9; --count from 0.8"
until = "0.9"

[[supplement]]                   # options the capture cannot see
where = "mufasa run"
options = ["--from=STEP", "--to=STEP", "--dry-run"]
```

and a test that runs `cli-lexicon check ... --declare cli-lexicon.toml` (exit 0 when it conforms).

## Changing the lexicon

A change that makes a conforming tool fail is a new `version` in `lexicon.toml` (LEXICON.md §12); the
projects move to it one by one, each with its own patch.
