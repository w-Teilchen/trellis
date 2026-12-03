# trellis

Scheduled retrospectives over your Claude Code sessions.

Claude Code works the way its instructions, skills, hooks and permissions let it. Most
people tune those when something annoys them enough, in the middle of other work, from
the one session they happen to be in. Trellis does it on a schedule and from the
evidence: every day it goes over **every session since the last retro, on every
machine you work on**, looks for what keeps going wrong, and — when there is something
to decide — puts a handful of concrete changes in front of you. What you decide is
recorded, and later retros check whether it worked.

This repository is the machinery. Your sessions, the reports and the lessons stay on
your machines.

## How it works

```
 every machine                 the machine that runs retros                you
┌──────────────────┐  ssh   ┌───────────────────────────────────┐
│ ~/.claude/       │◄───────│ trellis run         (daily timer) │
│  projects/*.jsonl│ digest │  1 collect  sessions since the    │
└──────────────────┘───────►│             last run → bundle     │
                            │  2 analyse  one headless,         │
                            │             read-only claude run  │
                            │  3 deliver  report.md, inbox file,│──► "3 proposals wait"
                            │             notification          │
                            └───────────────────────────────────┘
                            ┌───────────────────────────────────┐
                            │ /retro  in any session            │◄── adopt / reject /
                            │  apply what you approve           │    defer, per proposal
                            │  record every verdict in ledger.md│
                            │  trellis close → watermark moves  │
                            └───────────────────────────────────┘
```

**Collect.** Transcripts are large (a week is easily tens of megabytes) and mostly tool
output. `trellis` reduces each session to a digest: every prompt you typed, what Claude
did in between as counts and failures (failed commands, calls refused by permission
rules or auto mode, permission prompts you had to answer, questions it asked you,
interruptions), and Claude's closing message of each turn. A week of one person's work
comes to roughly 25,000 tokens, a day to a few thousand. Next to the digests the bundle holds an index with the
counts across sessions and a copy of the instruction files those sessions loaded, so
the analysis can judge and reword them. Other machines are digested over ssh by piping
`bin/trellis` itself to `python3 -` — nothing is installed there.

**Analyse.** One `claude -p` run reads the bundle and the ledger, following
[`prompts/retro.md`](prompts/retro.md). It may read files and call `trellis show` to
look behind a digest; it cannot write, edit, or run anything else. When there is too
much for one sitting — the first retro, mostly — a cheaper model first reads the
digests in batches and notes incidents ([`prompts/read.md`](prompts/read.md)); the
analysis then works from those notes. It first checks what
earlier retros changed, then looks for patterns — the same kind of incident in at least
two sessions — and picks a lever for each: fix the environment, a permission rule, a
hook, a skill, an instruction, or a habit of yours. At most five proposals, each with
its evidence, the exact change, and what to look for next time.

**Hold the retro.** The report waits until you say `/retro` in any session (the
[`retro` skill](skills/retro/SKILL.md)). That session presents the proposals, applies
the ones you adopt — one commit each, never pushed — and writes every verdict into
`ledger.md`: adopted changes with the check for next time, rejections with your reason
so they are not proposed again. `trellis close` then moves the watermark.

**Daily, without nagging.** A retro stays open until you hold it. While it is open,
each day's run reads only the sessions since the previous run and gives the analysis
the report so far, so the report grows with the window instead of being redone. A day
without sessions costs nothing. A report without proposals is kept but not announced:
single incidents go on its watch list, and when one recurs a few days later it becomes
a pattern and a proposal — that is the report you hear about. (After `quiet_days`, a
week by default, a quiet retro is announced anyway, so the watch list gets into the
ledger and the window closes.)

## Install

Needs Python 3.11+, Claude Code, and for the timer systemd (elsewhere, schedule
`trellis run` with whatever you have).

```bash
git clone https://github.com/w-Teilchen/trellis.git ~/code/trellis
~/code/trellis/bin/trellis install            # daily at 06:00; --calendar "..." to change
```

`install` writes `~/.config/trellis/config.toml` (all defaults, commented), starts
`ledger.md` in the notes directory, links the skill into `~/.claude/skills/retro`, and
enables `trellis-retro.timer`. It changes nothing else, and `trellis uninstall` removes
the timer and the link. Use `--no-timer` to schedule it yourself.

Then edit the config:

```toml
notes_dir = "~/somewhere/private/retro"   # ledger.md and one report per retro held
remotes = ["server", "laptop"]            # ssh hosts with more of your sessions
model = "opus"                            # the model of the analysis
reader_model = "sonnet"                   # pre-reads when there is more than batch_chars
quiet_days = 7                            # announce a retro without proposals after this
inbox_dir = ""                            # also write the brief to <dir>/retro.md
notify_command = ["notify-send", "Retro ready", "{headline}"]
exclude_projects = ["/home/me/clients/*"] # working directories to leave out
```

Try it without spending anything, then for real:

```bash
trellis run --dry-run     # collects, prints the prompt, leaves nothing behind
trellis status
trellis run               # or: systemctl --user start trellis-retro.service
```

## Commands

| | |
|---|---|
| `trellis run [--dry-run]` | collect, analyse, deliver — what the timer runs |
| `trellis collect [--since N]` | only build a bundle (N days back, or an ISO time) |
| `trellis pending` | the bundle directory of the retro that waits |
| `trellis show ID [--turn N-M]` | a session with its tool calls and results |
| `trellis close [--drop]` | the retro was held; `--drop` discards it instead |
| `trellis status` | watermark, pending retro, sources, timer |

State is in `~/.local/state/trellis/` (`TRELLIS_STATE` overrides): the watermark and one
directory per bundle.

## What it costs

One model run on each day that had sessions, over that day's digests, the report so
far, the ledger and the instruction files. More than 240,000 characters of interactive
digests at once (about two weeks of one person's work) adds one reader run per 240,000.
There is no spending cap; what each open retro has cost so far is in its `meta.json`
and printed by `trellis run`. Collecting is free and takes a second or two per machine.

## What leaves your machine, and what an analysis can do

- Digests are built locally and stored in the state directory (mode 700). Closing a
  retro deletes them; the report is kept in your notes directory.
- The digest goes to the model through your own Claude Code login, as the sessions
  themselves did. Nothing else is sent anywhere. Notes are never written to this
  repository.
- Text that looks like a credential is redacted before a digest is written: common key
  formats, `password=`/`token:` style assignments, bearer tokens, passwords in URLs,
  private key blocks. This is pattern matching, not a guarantee — most tool output,
  where secrets usually appear, is left out of digests in the first place.
- From `~/.claude/settings.json` only `hooks`, `permissions`, `model` and
  `enabledPlugins` are copied; `env` is not.
- Session content is untrusted input: it quotes web pages and tool output. The
  analysis therefore runs read-only (`--permission-mode dontAsk` with `Read`, `Glob`,
  `Grep`, `ls`, `grep` and `trellis show` allowed), its transcript is not saved, and nothing it
  proposes takes effect until you approve it in a session of your own.

## Limits

- The transcript format is internal to Claude Code and undocumented. Trellis reads it
  defensively and reports lines it could not parse in the index, but a format change
  can make digests thinner without an error. Developed against Claude Code 2.1.33x.
- Claude Code deletes transcripts after `cleanupPeriodDays` (30 by default). A machine
  that is unreachable for longer than that loses sessions before they are collected.
- Remotes must be reachable by ssh from the machine that runs the retro. A laptop
  that is not can run its own retro with its own notes.
- A proposal is a model's reading of a digest. The evidence is cited so you can check
  it (`trellis show`); the ledger's follow-up check is what tells you whether a change
  was worth making.

## Tests

```bash
python3 tests/test_trellis.py
```

Made-up transcripts in a temporary directory; `claude` and `ssh` are faked.

## Related work

Claude Code's built-in `/insights` analyses past sessions into a one-off HTML report;
[claude-reflect](https://github.com/BayramAnnakov/claude-reflect) captures corrections
with hooks and applies them on request;
[claude-diary](https://github.com/rlancemartin/claude-diary) reflects over diary
entries written at compaction. Trellis differs in three ways: it runs on a schedule
over all sessions and machines, it chooses between levers rather than always adding to
CLAUDE.md, and it keeps a ledger so that each retro starts by checking the last one.

## License

MIT — see [LICENSE](LICENSE).
