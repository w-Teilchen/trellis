# trellis — working in this repository

- **This repository is public.** It holds the machinery only. No names, host names,
  home paths, session content, digests, reports or ledger entries — not in code, tests,
  examples, commit messages or the README (the copyright line in `LICENSE` is the one
  name). Test transcripts are made up
  (`tests/test_trellis.py`, class `Transcript`). Before a commit, search the staged
  files for anything that came from a real session.
- **`bin/trellis` stays one file on the standard library.** Other machines are digested
  by piping that file to `python3 -` over ssh; an import of a second module or a
  package breaks that. Everything `digest` and `show` use must also run on the oldest
  Python a remote may have (3.9); `tomllib` is imported only where the config is read.
- **The transcript format is undocumented and changes.** Read it defensively: unknown
  entry types are skipped, every field may be missing, and what cannot be parsed is
  counted (`drift`) rather than raised. When a field is added to the digest, check it
  against real transcripts first and then build the made-up one in the tests.
- **The analysis run is read-only and must stay so.** Session content is untrusted
  input. Do not add a tool to `--allowedTools` that can write, execute or fetch
  (`rg` is out because of `--pre`).
- The prompts in `prompts/` are the product as much as the code is. `incidents.md` is
  shared by `retro.md` and `read.md`; change the list there.
- Tests: `python3 tests/test_trellis.py` (or `just test`). `trellis run --dry-run`
  builds a real bundle and prints the prompt without spending anything.
