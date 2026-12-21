# The command-line lexicon (version 1)

One vocabulary for the command lines of **fk** (fiber-kit), **ndm** (neurosuite-3), **fdlc** (FreeDLC),
**mufasa**, **ns3sb** (ns3-sort-bench) and **gb** (gitbox): the same word means the same thing in each, and the same thing is said with the same word.
`lexicon.toml` is the machine-readable copy; `cli-lexicon check` holds a tool to it.

## 1. Grammar

    TOOL VERB [NOUN] [ARGUMENTS] [OPTIONS]

* A **verb** says what is done (`list`, `run`, `copy`). It is lowercase, words joined by `-`
  (`add-video`, `export-skeleton`).
* A **noun** follows a verb that acts on kinds of things: `list models`, `list steps`,
  `install klusters-plugin`, `install completion`.
* A tool that is a suite of step programs runs a step by its name: `ndm pca …` = `ndm_pca …`,
  `fk autosort …` = `fiber-autosort …`. The tool's own verbs win over step names.
* `TOOL` alone prints the help (or, for a GUI tool, opens it); a misspelt verb is refused with
  exit 2, never taken for something else.

## 2. Core verbs (every tool)

| verb | does | options |
|---|---|---|
| `help [topic]` | the verbs, or one verb's help; the same as `TOOL --help`, `TOOL VERB --help` | |
| `version` | the version, and the contracts kept with other tools; the same as `TOOL --version` | `--json` |
| `doctor` | check the installation and the machine; exit 1 when something required is missing | `--json` |
| `completion bash\|zsh\|powershell` | print the tab-completion script (`install completion` installs it, §11) | |

## 3. Shared verbs (when a tool does this, it uses this word)

| verb | does | options | not |
|---|---|---|---|
| `list <what>` | the things of one kind; the first line says which project / session and how it was found | `--json` | `ls` (alias only) |
| `info <thing>` | what one thing holds (a file, a project, a model) | `--json` | `show`, `describe`, `inspect` |
| `status` | where a run or pipeline is, and what to do next | `--json` | `state`, `progress` |
| `create` | a new project or session | | `new`, `make`; `init` (alias only) |
| `run [steps]` | run steps of a pipeline; `--from STEP`, `--to STEP` a range | `--from`, `--to`, `-n` | |
| `copy OLD NEW` | a copy under a new name | `-n`, `-f` | `cp`, `clone` |
| `diff A B` | how one thing differs from another of its kind | | |
| `compare A B` | two results scored against one reference | | |
| `clean <what>` | delete derived files; destructive | `-n`, `-y` | `rm`, `delete`, `prune`; `purge` (alias only) |
| `install <what>` | put a part where the system finds it (a plugin, GPU builds, `install completion`) | `-n` | `completion install` (the old form: kept, with a note on stderr, until the release after next) |
| `upgrade` | convert a project or session to the current layout | `-n` | |
| `migrate` | make a project of this tool from another tool's (a DeepLabCut project for fdlc) | | |

A tool may have verbs of its own (`train`, `annotate`, `subsession`); the lexicon asks only that they do not
take a word the lexicon gives another meaning.

## 4. Reserved options

A reserved short option means this and nothing else, in every tool and every verb. The long name is the
one to use; the names under "not" mean the same and are not used (an existing one may stay as an alias of
the right one for a while).

| option | short | means | not |
|---|---|---|---|
| `--help` | `-h` | help, and nothing run | |
| `--version` | `-V` | the version (top level) | |
| `--dry-run` | `-n` | say what would be done, do nothing | `--dryrun`, `--simulate` |
| `--yes` | `-y` | do not ask before a destructive step | `--assume-yes`, `--no-confirm` |
| `--force` | `-f` | overwrite what exists; do what would be refused | `--overwrite`, `--clobber` |
| `--jobs N` | `-j` | processes or threads at once | `--workers`, `--nproc`, `--n-jobs` |
| `--verbose` | `-v` | more output | |
| `--quiet` | `-q` | less output | |
| `--out PATH` | `-o` | where the result goes | `--output`, `--out-dir`, `--outdir` |
| `--json` | | machine-readable output on stdout, nothing else there | |
| `--project P` | `-p` | the project (context of fdlc, mufasa) | |
| `--session S` | `-s` | the session (context of ndm, fk) | |
| `--group G` | `-g` | a spike group; repeat for more | `--elec`, `--electrode`, `--shank` |
| `--from STEP`, `--to STEP` | | a range of steps, both ends included | |
| `--config FILE` | | a configuration to use instead of the one found | |
| `--count N` | | how many (frames, spikes, items) | `--num`, `--number`, and `-n` |

A count is never `-n`: `-n` is the dry run.

## 5. Context: which project or session

A tool works in one kind of context, a **project** (fdlc, mufasa: `project.toml`) or a **session** (ndm, fk:
`SESSION.yaml` and its files). Every verb that needs one finds it the same way:

1. `--project` / `--session` on the line: the file, the folder, or a folder inside it;
2. the folder the command is run in, and its parents: the first with the marker (`project.toml`; a
   `SESSION.yaml` named after its folder);
3. optionally, the last one opened by the tool's GUI.

A listing's first line says which one it used and how (`Project: /data/K7 (the current folder's)`). With
none found, the tool says how to name one and exits 2. A tool never takes the other kind's option.

A tool may have no context: ns3sb works on one plan per user (`$NS3_SORT_BENCH_PLAN`, else
`~/.config/ns3-sort-bench/plan.yaml`), gb on one box of patches (`gb set box DIR`, saved in
`~/.config/gitbox/config.ini`; `$GITBOX_BOX`). Its `cli-lexicon.toml` says `context = "none"`, and it takes neither option.

## 6. Exit codes

| code | meaning |
|---|---|
| 0 | done |
| 1 | ran and found a problem: a check failed (`doctor`), a file was missing (`info`), the user declined |
| 2 | refused before doing anything: unknown verb, wrong options, no context, would overwrite without `-f` |
| other | a step's own code, passed on (`run`, `TOOL <step>`) |

## 7. Output and messages

* Results go to stdout, messages to stderr, each message starting with the tool's name (`fk: …`).
* `--json` puts only JSON on stdout: a list for `list`, an object for `info`, `status`, `version`,
  `doctor`. Keys are lowercase with `_`; paths absolute; times ISO 8601.
* No colour when stdout is not a terminal; a broken pipe (`… | head`) ends quietly with 0.

## 8. Destructive verbs

`clean` (and anything that deletes or overwrites what the user made) lists what it would do, asks
`[y/N]` on a terminal, and needs `--yes` without one. `--dry-run` lists and stops. A file the tool knows to
be a user's curated result (fk's curated sort, fdlc's labels) is refused without `--force`.

## 9. Names the user gives

Step names, stage tags, profile and model names: letters, digits, `_` and `-`. No `.` (Klusters and the
file-name conventions read it as a separator), no blank.

## 10. Help

Every verb and every option has a one-line help. `TOOL help` lists the verbs with one line each, grouped
when there are many; `TOOL help VERB` prints the verb's usage.

## 11. Tab completion

`TOOL install completion` installs it for the user's shell (`--shell` to choose; `$SHELL`'s, else
PowerShell on Windows):

| shell | where | the startup file |
|---|---|---|
| bash (Linux, Git Bash) | `~/.local/share/bash-completion/completions/TOOL` | a sourcing line in `~/.bashrc` only where bash-completion 2 does not load it |
| bash (macOS) | the same | a sourcing line in `~/.bash_profile` (macOS's bash 3.2 has no bash-completion 2) |
| zsh (Linux, macOS) | `~/.zfunc/_TOOL` | the `fpath` line before compinit (and compinit where nothing loads it) |
| PowerShell (Windows 5.1 and 7; pwsh on macOS, Linux) | `%LOCALAPPDATA%\cli-lexicon\completions\TOOL.ps1` (`~/.local/share/powershell/completions/` elsewhere) | a line loading it in the profile PowerShell names (`$PROFILE.CurrentUserAllHosts`) |

A startup file is copied to `FILE.TOOL-backup` before its first change. The script is generated from the
tool's parser and carries the version that made it, so `doctor` can say when it is out of date. bash and
zsh complete values from disk without starting the tool, and their scripts run on macOS's bash 3.2 and BSD
tools (`bash32_problems` checks a script). A value with a colon (`lab:/data/s.yaml`) is one word to the
script, although bash splits it at the colon. PowerShell's script holds the command tree and runs the lookup in
the Python that made it (`python -m cli_lexicon.completion complete`), with the tool's kinds of value from a
light Python function (`Spec.values`, a module's or a single file's), not from the tool's command line.

## 12. Changing the lexicon

`lexicon.toml` has a `version`. A change that makes a conforming tool fail the check is a new version;
each project says in its `cli-lexicon.toml` which version it conforms to, and keeps a test that runs
`cli-lexicon check` on its own command line. A finding a project cannot fix yet is listed there under
`[[exempt]]` with a reason and the version by which it goes.
