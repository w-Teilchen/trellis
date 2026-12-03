---
name: retro
description: Hold the trellis retro with the user - present the proposals a retro over their recent Claude Code sessions produced, apply what they approve, record every decision in the ledger, and close the retro. Use when the user says "retro", asks for the retro or its proposals, picks up an inbox item about a trellis retro, or wants a retro run now.
---

# Holding a retro

Trellis digests the user's Claude Code sessions every day and keeps a report with
proposals for the stretch since the last retro they held. This skill is the other half: the
conversation in which the user decides, and you make the decisions real.

`trellis` below is the script two directories above this file, `bin/trellis` in the
trellis checkout; call it by its full path. `trellis status` shows the configuration,
including the notes directory, which holds `ledger.md`.

## 1. Find the retro

Run `trellis pending`. It prints the bundle directory of the retro that waits.

- **`report.md` is there:** that is the prepared report. Read it, and read
  `ledger.md` in the notes directory. A report without proposals is normal — trellis
  only announces it after a week of them. Then the retro is short: present what it
  found, record its watch list (step 4) and close.
- **No `report.md`** (the background analysis failed, `meta.json` says why): do the
  analysis yourself, now. `prompts/retro.md` in the trellis checkout is the brief;
  the bundle is complete. Write the result to `report.md` in the bundle.
- **Nothing is pending** and the user wants a retro now: `trellis collect` builds a
  bundle from the last watermark until now without spending anything; then do the
  analysis yourself as above. Tell the user first if the window is short.

## 2. Present it

The report was written to be read cold. Give the user its first line, the outcome of
earlier changes, and then the proposals — each with what was seen, the exact change,
and the recommendation. Keep the evidence to what a decision turns on; the user can
ask for more, and `trellis show <session-id> --turn N` shows any incident in full.

Before presenting, check each proposal against the present state: the report is
hours or days old, and the file it wants to change may have changed. Drop or adjust
what no longer applies, and say so.

Ask for a verdict per proposal — adopt, adopt with changes, reject, defer — in one
go, not one question at a time. The user may answer some and wave off the rest; what
they do not answer is `deferred`.

## 3. Apply what was adopted

- One change, one commit, in the repository the target file belongs to. Follow the
  user's own rules for that repository; never push unless they say so.
- Use the lever the proposal names. If, while applying, the change turns out not to
  work as written (the hook event does not exist, the rule is already there), stop
  and tell the user instead of improvising a substitute.
- A change on another machine is made on that machine, or through whatever the
  user's instructions say synchronises it. If it cannot be made from here, record it
  as `adopted` with what remains to do.
- Test what can be tested: run the hook on a sample event, invoke the skill, show the
  permission rule matching the command from the evidence.

## 4. Record every decision

The ledger is what makes the next retro better than this one. Every proposal gets an
entry at the top of `ledger.md`, whatever the verdict, in the format the file's
header describes:

- `adopted` — the finding with its counts, what was changed and where (commit), and
  the `Check` line from the proposal, sharpened if the change was adapted.
- `rejected` — the finding and the reason, in the user's words where you have them.
  This is what keeps the next retro from proposing it again.
- `deferred` — the finding and when to bring it back.

Then update earlier entries with what the report found: add an `Outcome` line to each
adopted entry that was checked; set to `settled` what has held for two retros in a
row; and when an adopted change did not work, say so in its outcome and link the new
proposal that replaces it.

Move the report's "Watching" items into `watching` entries. Retros run daily, so most
patterns only show across several of them, and the watch list is how a later retro
recognises a recurrence: give each entry one line per occurrence with its date,
session id and turn; add an occurrence to an existing entry instead of opening a
second one; and delete a watching entry once a proposal has taken it up.

Append a short `## Decisions` section to `report.md` in the bundle: one line per
proposal with the verdict.

## 5. Close

Run `trellis close`. It keeps the report with the notes, deletes the session digests,
and moves the watermark, so the next retro starts where this one ended. If the notes
directory is in a git repository, commit the ledger and the report there.

If the user wants to discard the retro without deciding anything, `trellis close
--drop` removes it and leaves the watermark, so the next run covers the same sessions
again.

Finish by telling the user, in a few lines: what was changed and where, what is
waiting on them (a push, a change on another machine), and that the next run
(`trellis status` shows when) starts a new window from here.
