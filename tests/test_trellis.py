#!/usr/bin/env python3
"""Tests for bin/trellis. Everything runs in a temporary directory against made-up
transcripts; `claude` and `ssh` are small fake programs on PATH.

    python3 tests/test_trellis.py
"""

import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "bin", "trellis")
_loader = importlib.machinery.SourceFileLoader("trellis", SCRIPT)
_spec = importlib.util.spec_from_loader("trellis", _loader)
trellis = importlib.util.module_from_spec(_spec)
_loader.exec_module(trellis)

T0 = dt.datetime(2026, 3, 2, 9, 0, tzinfo=dt.timezone.utc)


def read(path):
    with open(path) as f:
        return f.read()


def at(minutes, start=T0):
    return (start + dt.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Transcript:
    """Builds a transcript the way Claude Code writes one, as far as trellis reads it."""

    def __init__(self, session="11111111-aaaa-bbbb-cccc-000000000001", cwd="/work/app", entrypoint="cli", start=T0):
        self.session, self.cwd, self.entrypoint, self.lines, self.n, self.start = session, cwd, entrypoint, [], 0, start

    def add(self, kind, minute=None, **fields):
        entry = {"type": kind, "sessionId": self.session, **fields}
        if minute is not None:
            entry.update(timestamp=at(minute, self.start), cwd=self.cwd, entrypoint=self.entrypoint, isSidechain=fields.get("isSidechain", False), version="9.9.9")
        self.lines.append(json.dumps(entry))
        return self

    def user(self, minute, text, **fields):
        fields.setdefault("origin", {"kind": "human"})
        return self.add("user", minute, message={"role": "user", "content": text}, **fields)

    def call(self, minute, name, tool_input, text=None):
        self.n += 1
        content = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "tool_use", "id": f"tool{self.n}", "name": name, "input": tool_input}
        ]
        return self.add("assistant", minute, message={"model": "claude-test-1", "stop_reason": "tool_use", "content": content})

    def result(self, minute, text, error=False, **fields):
        block = {"type": "tool_result", "tool_use_id": f"tool{self.n}", "content": text, "is_error": error}
        return self.add("user", minute, message={"role": "user", "content": [block]}, **fields)

    def say(self, minute, text):
        return self.add("assistant", minute, message={"model": "claude-test-1", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]})

    def write(self, projects, folder="-work-app"):
        os.makedirs(os.path.join(projects, folder), exist_ok=True)
        path = os.path.join(projects, folder, self.session + ".jsonl")
        with open(path, "w") as f:
            f.write("\n".join(self.lines) + "\n")
        return path


def sample():
    t = Transcript()
    t.add("ai-title", aiTitle="Fix the importer")
    t.add("attachment", 0, attachment={"type": "instructions", "files": [{"path": "/work/app/CLAUDE.md", "type": "Project"}]})
    t.user(0, "Fix the importer, it drops the last row.")
    t.call(1, "Bash", {"command": "cd /work/app && pytest -q tests/test_import.py"})
    t.result(1, "Exit code 1\nFAILED tests/test_import.py::test_last_row", error=True)
    t.call(2, "Bash", {"command": "git push origin main"})
    t.result(2, "Permission denied by the auto mode classifier", error=True, toolDenialKind="automode-blocked",
             permissionDecision={"decision": "reject", "source": "config", "reasonType": "classifier"})
    t.call(3, "Bash", {"command": "docker compose up -d"})
    t.result(3, "started", permissionDecision={"decision": "accept", "source": "user_temporary", "grantScope": "once"})
    t.call(4, "AskUserQuestion", {"questions": [{"question": "Which branch?"}]})
    t.result(4, "answered", toolUseResult={"questions": [{"question": "Which branch?"}], "answers": {"Which branch?": "main"}})
    t.add("attachment", 5, attachment={"type": "queued_command", "prompt": "Use the fixtures, not the live file.", "origin": {"kind": "human"}})
    t.add("assistant", 5, isSidechain=True, message={"model": "claude-test-1", "stop_reason": "end_turn", "content": [{"type": "text", "text": "SIDECHAIN TEXT"}]})
    t.say(6, "The importer read one row too few; fixed in `importer.py`, tests pass.")
    t.add("system", 6, subtype="turn_duration", durationMs=360000)
    t.user(7, "<task-notification><status>completed</status></task-notification>", origin={"kind": "task-notification"})
    t.user(8, "<command-name>/review</command-name><command-args>importer</command-args>", origin=None)
    t.say(9, "Reviewed: nothing else found.")
    t.user(10, "[Request interrupted by user]", origin=None)
    t.add("cost-state", totalCostUSD=1.25)
    return t


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.home = os.path.join(self.root, "home")
        self.projects = os.path.join(self.home, ".claude", "projects")
        self.bin = os.path.join(self.root, "bin")
        os.makedirs(self.projects)
        os.makedirs(self.bin)
        self.saved = {k: os.environ.get(k) for k in ("TRELLIS_STATE", "TRELLIS_CONFIG", "PATH", "HOME")}
        os.environ["TRELLIS_STATE"] = os.path.join(self.root, "state")
        os.environ["TRELLIS_CONFIG"] = os.path.join(self.root, "config.toml")
        os.environ["PATH"] = self.bin + os.pathsep + self.saved["PATH"]
        os.environ["HOME"] = self.home
        self.saved_home = trellis.HOME
        trellis.HOME = self.home
        self.notes = os.path.join(self.root, "notes")
        self.inbox = os.path.join(self.root, "inbox")

    def tearDown(self):
        trellis.HOME = self.saved_home
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def config(self, **extra):
        return {**trellis.DEFAULTS, "notes_dir": self.notes, "inbox_dir": self.inbox, **extra}

    def program(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def fake_claude(self, result="Two proposals wait for you.\n\n## Proposals\n\n### 1. One\n\n### 2. Two\n", code=0, error=False):
        answer = json.dumps({"result": result, "total_cost_usd": 1.5, "is_error": error})
        self.program("claude", f"printf '%s\\n' \"$@\" > {self.root}/claude.args\ncat > {self.root}/claude.stdin\n"
                     f"echo run >> {self.root}/claude.runs\ncat <<'JSON'\n{answer}\nJSON\nexit {code}\n")

    def runs(self):
        path = os.path.join(self.root, "claude.runs")
        return len(read(path).split()) if os.path.exists(path) else 0

    def session_now(self, number, text="Something new."):
        """A session whose one turn happens at this moment."""
        t = Transcript(session=f"{number}{number}{number}{number}{number}{number}{number}{number}-aaaa-bbbb-cccc-00000000000{number}",
                       start=dt.datetime.now(dt.timezone.utc))
        t.user(0, text).say(0, "Done.")
        t.write(self.projects)
        import time

        time.sleep(0.05)

    def window(self):
        return T0 - dt.timedelta(hours=1), T0 + dt.timedelta(hours=5)


class ReadSession(Sandbox):
    def read(self, transcript=None, since=None, until=None):
        return trellis.read_session((transcript or sample()).write(self.projects), since, until)

    def test_turns_are_what_the_user_typed(self):
        s = self.read()
        self.assertEqual([t.origin for t in s["turns"]], ["human", "human"])
        self.assertEqual(s["turns"][0].prompt, "Fix the importer, it drops the last row.")
        self.assertIn("/review", s["turns"][1].prompt)
        self.assertEqual(s["turns"][0].tools["(notification)"], 1)

    def test_events_of_a_turn(self):
        turn = self.read()["turns"][0]
        self.assertEqual([e["kind"] for e in turn.events], ["error", "denied", "asked", "question"])
        self.assertEqual(turn.events[3]["answer"], "main")
        self.assertEqual(turn.interjections, ["Use the fixtures, not the live file."])
        self.assertEqual(turn.bash, {"pytest": 1, "git push": 1, "docker compose": 1})
        self.assertEqual(turn.duration_ms, 360000)
        self.assertTrue(self.read()["turns"][1].interrupted)

    def test_final_message_and_sidechain(self):
        s = self.read()
        self.assertTrue(s["turns"][0].final.startswith("The importer read one row too few"))
        self.assertNotIn("SIDECHAIN", json.dumps([t.data() for t in s["turns"]]))

    def test_session_facts(self):
        s = self.read()
        self.assertEqual((s["title"], s["cwd"], s["cost"], s["headless"]), ("Fix the importer", "/work/app", 1.25, False))
        self.assertEqual(s["instructions"], {"/work/app/CLAUDE.md": "Project"})

    def test_window_keeps_only_new_turns_and_their_cost(self):
        t = Transcript()
        t.user(0, "first").say(1, "done one").add("cost-state", totalCostUSD=2.0)
        t.user(100, "second").say(101, "done two").add("cost-state", totalCostUSD=5.0)
        s = self.read(t, since=T0 + dt.timedelta(minutes=50))
        self.assertEqual([x.prompt for x in s["turns"]], ["second"])
        self.assertEqual((s["earlier_turns"], s["cost"]), (1, 3.0))
        self.assertIsNone(self.read(t, since=T0 + dt.timedelta(minutes=500)))

    def test_headless_and_garbage(self):
        t = Transcript(entrypoint="sdk-cli")
        t.lines.append("{not json")
        t.lines.append('"a string"')
        t.user(0, "Do the nightly job.", origin=None, promptSource="sdk").say(1, "ok")
        s = self.read(t)
        self.assertTrue(s["headless"])
        self.assertEqual((s["turns"][0].origin, s["drift"]), ("sdk", 2))


class Rendering(Sandbox):
    def test_digest_shows_the_conversation(self):
        s = trellis.read_session(sample().write(self.projects))
        text = trellis.render_session(s, "box")
        for expected in ("# Fix the importer", "> Fix the importer, it drops the last row.", "pytest×1",
                         "✗ Bash `cd /work/app && pytest -q", "⛔ denied (automode-blocked) Bash `git push origin main`",
                         "🔑 permission prompt answered by the user: Bash `docker compose up -d`",
                         "❓ Claude asked: Which branch? → answer: main",
                         "💬 typed while Claude was working: Use the fixtures", "Claude: The importer read one row too few",
                         "> /review importer", "interrupted by the user", "instructions loaded: /work/app/CLAUDE.md"):
            self.assertIn(expected, text)

    def test_long_sessions_fit_the_cap(self):
        t = Transcript()
        for i in range(80):
            t.user(i * 2, f"prompt {i} " + "word " * 600).say(i * 2 + 1, f"answer {i} " + "text " * 900)
        text = trellis.render_session(trellis.read_session(t.write(self.projects)), "box")
        self.assertLessEqual(len(text), trellis.SESSION_CAP + 200)
        self.assertIn("prompt 0 ", text)
        self.assertIn("prompt 79 ", text)
        self.assertIn("(shortened:", text)

    def test_pastes_are_shortened(self):
        text = trellis.tidy_prompt("Look:\n<pasted_content id=\"x\">" + "log line\n" * 500 + "</pasted_content id=\"x\">", trellis.NORMAL)
        self.assertLess(len(text), 500)
        self.assertIn("[pasted, ", text)

    def test_redaction(self):
        text = trellis.redact(
            "KEY=sk-abcdefghijklmnopqrstuvwxyz0123 password: hunter2hunter2 https://me:pw123456@host/x "
            "Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123 ghp_abcdefghijklmnopqrstuvwx token_count=5"
        )
        for secret in ("sk-abc", "hunter2", "pw123456", "abcdefghijklmnopqrstuvwxyz0123", "ghp_abc"):
            self.assertNotIn(secret, text)
        self.assertIn("token_count=5", text)
        self.assertIn("https://me:[redacted]@host/x", text)

    def test_command_head(self):
        cases = {
            "cd x && git status --short": "git status", 'M="$HOME/a b/maps"; rm -f "$M"/x': "rm",
            "sudo -n systemctl restart x": "sudo systemctl", "uv run pytest -q": "pytest",
            "timeout 20 ssh -o BatchMode=yes box ls": "ssh", "for f in *; do wc -l $f; done": "wc",
            'FOO=1 BAR="a b" python3 x.py': "python3", "(cd x; make test)": "make",
        }
        for command, head in cases.items():
            self.assertEqual(trellis.command_head(command), head, command)

    def test_show_lists_turns_and_prints_one(self):
        path = sample().write(self.projects)
        listing = trellis.show(path)
        self.assertIn("turn 1 ·", listing)
        self.assertIn("turn 2 ·", listing)
        detail = trellis.show(path, "1")
        self.assertIn("→ Bash: cd /work/app && pytest -q tests/test_import.py", detail)
        self.assertIn("✗ Bash: Exit code 1 FAILED", detail)
        self.assertIn("[typed while Claude was working] Use the fixtures", detail)
        self.assertNotIn("Reviewed: nothing else found.", detail)


class Digest(Sandbox):
    def test_digest_skips_its_own_runs_and_excluded_projects(self):
        sample().write(self.projects)
        own = Transcript(session="22222222-aaaa-bbbb-cccc-000000000002", entrypoint="sdk-cli")
        own.add("custom-title", customTitle=trellis.RUN_NAME).user(0, "Retro", origin=None).say(1, "report")
        own.write(self.projects)
        private = Transcript(session="33333333-aaaa-bbbb-cccc-000000000003", cwd="/work/secret")
        private.user(0, "hello").say(1, "hi")
        private.write(self.projects, "-work-secret")
        with open(os.path.join(self.home, "CLAUDE.md"), "w") as f:
            f.write("rules\n")
        data = trellis.digest(*self.window(), projects=self.projects, exclude=["/work/sec*"])
        self.assertEqual([s["id"][:8] for s in data["sessions"]], ["11111111"])
        self.assertEqual(data["skipped"], 2)
        record = data["sessions"][0]
        self.assertEqual((record["human_prompts"], record["questions"], len(record["errors"]), len(record["denied"]), len(record["asked"])), (3, 1, 1, 1, 1))
        self.assertEqual(data["surface"]["instructions"], {"/work/app/CLAUDE.md": None})

    def test_the_file_runs_from_stdin_as_it_does_over_ssh(self):
        sample().write(self.projects)
        since, until = self.window()
        with open(SCRIPT) as source:
            proc = subprocess.run([sys.executable, "-", "digest", "--since", trellis.iso(since), "--until", trellis.iso(until)],
                                  stdin=source, capture_output=True, text=True, env={**os.environ, "HOME": self.home})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(json.loads(proc.stdout)["sessions"]), 1)

    def test_settings_excerpt_leaves_the_rest_behind(self):
        os.makedirs(os.path.join(self.home, ".claude"), exist_ok=True)
        with open(os.path.join(self.home, ".claude", "settings.json"), "w") as f:
            json.dump({"env": {"API_TOKEN": "do-not-copy-me"}, "hooks": {"Stop": []}, "permissions": {"allow": ["Bash(ls:*)"]}}, f)
        found = trellis.surface([])
        self.assertEqual(sorted(found["settings"]), ["hooks", "permissions"])
        self.assertNotIn("do-not-copy-me", json.dumps(found))


class Retro(Sandbox):
    def setUp(self):
        super().setUp()
        sample().write(self.projects)
        self.since, self.until = self.window()
        self.program("ssh", "exit 255\n")

    def collect(self, **extra):
        return trellis.collect(self.config(**extra), since=self.since, until=self.until)

    def remote(self, host="vm"):
        other = Transcript(session="44444444-aaaa-bbbb-cccc-000000000004", cwd="/srv/agent", entrypoint="sdk-cli")
        other.user(0, "Run the nightly job.", origin=None).call(1, "Bash", {"command": "pytest -q"}).result(1, "Exit code 1", error=True).say(2, "failed")
        projects = os.path.join(self.root, "remote-projects")
        other.write(projects, "-srv-agent")
        data = trellis.digest(self.since, self.until, projects=projects)
        data["host"] = host
        with open(os.path.join(self.root, "remote.json"), "w") as f:
            json.dump(data, f)
        self.program("ssh", f"cat > {self.root}/ssh.stdin\nprintf '%s\\n' \"$@\" > {self.root}/ssh.args\ncat {self.root}/remote.json\n")

    def test_bundle_holds_digests_index_and_instructions(self):
        directory = self.collect()
        index = read(os.path.join(directory, "index.md"))
        self.assertIn("1 interactive and 0 headless sessions, 3 prompts typed by the user", index)
        self.assertIn("## Calls refused by permission rules, hooks or auto mode", index)
        self.assertIn("| git push | 1 | 1 |", index)
        self.assertIn("## Permission prompts the user had to answer", index)
        host = trellis.socket.gethostname().split(".")[0]
        self.assertTrue(os.path.exists(os.path.join(directory, "sessions", f"{host}--11111111.md")))
        self.assertIn("(gone)", read(os.path.join(directory, "instructions", host, "MANIFEST.md")))
        meta = json.loads(read(os.path.join(directory, "meta.json")))
        self.assertEqual((meta["status"], meta["sources"]), ("collected", {host: 1}))
        self.assertEqual(stat.S_IMODE(os.stat(os.environ["TRELLIS_STATE"]).st_mode), 0o700)

    def test_remote_machine_is_digested_by_piping_this_file(self):
        self.remote()
        directory = self.collect(remotes=["vm"])
        self.assertEqual(read(os.path.join(self.root, "ssh.stdin")), read(SCRIPT))
        self.assertIn("python3 - digest --until", read(os.path.join(self.root, "ssh.args")))
        index = read(os.path.join(directory, "index.md"))
        self.assertIn("- vm: 1 sessions", index)
        self.assertIn("## Headless sessions, grouped", index)
        self.assertIn("sessions/vm--44444444.md", index)
        meta = json.loads(read(os.path.join(directory, "meta.json")))
        self.assertEqual([s["ssh"] for s in meta["sessions"]], [None, "vm"])

    def test_unreachable_remote_is_named_not_fatal(self):
        directory = self.collect(remotes=["laptop"])
        self.assertIn("**laptop: not collected**", read(os.path.join(directory, "index.md")))
        self.assertIn("laptop", json.loads(read(os.path.join(directory, "meta.json")))["failures"])

    def run_retro(self, **extra):
        config = self.config(first_window_days=100000, **extra)
        return trellis.run_retro(config), config

    def test_run_writes_report_and_inbox_item(self):
        self.fake_claude()
        code, _ = self.run_retro()
        self.assertEqual(code, 0)
        directory, meta = trellis.pending_bundle()
        self.assertEqual((meta["status"], meta["cost_usd"]), ("prepared", 1.5))
        self.assertTrue(read(os.path.join(directory, "report.md")).startswith("Two proposals wait for you."))
        item = read(os.path.join(self.inbox, "retro.md"))
        self.assertTrue(item.startswith("Two proposals wait for you."))
        self.assertIn("`retro` skill", item)
        args = read(os.path.join(self.root, "claude.args")).split("\n")
        for expected in ("-p", "--no-session-persistence", "dontAsk", trellis.RUN_NAME, f"Bash({SCRIPT} show:*)"):
            self.assertIn(expected, args)
        for forbidden in ("Write", "Edit", "Bash", "--max-budget-usd"):
            self.assertNotIn(forbidden, args)
        prompt = read(os.path.join(self.root, "claude.stdin"))
        self.assertIn(directory, prompt)
        self.assertIn("You are running unattended", prompt)
        self.assertNotIn("{{", prompt)

    def test_a_large_window_is_read_in_batches_first(self):
        other = Transcript(session="55555555-aaaa-bbbb-cccc-000000000005")
        other.user(20, "Second session.").say(21, "Done.")
        other.write(self.projects)
        self.program("claude", f"cat > {self.root}/stdin.$$\nprintf '%s\\n' \"$@\" > {self.root}/args.$$\n"
                     'if grep -q "Reading for a retro" ' + self.root + '/stdin.$$; then R="## notes of a reader"; else R="One proposal waits."; fi\n'
                     'printf \'{"result": "%s", "total_cost_usd": 0.5}\\n\' "$R"\n')
        code, _ = self.run_retro(batch_chars=600)
        self.assertEqual(code, 0)
        directory, meta = trellis.pending_bundle()
        self.assertEqual(sorted(os.listdir(os.path.join(directory, "readers"))), ["part-1.md", "part-2.md"])
        self.assertEqual(meta["cost_usd"], 1.5)
        self.assertEqual(read(os.path.join(directory, "report.md")), "One proposal waits.\n")
        prompts = [read(os.path.join(self.root, n)) for n in os.listdir(self.root) if n.startswith("stdin.")]
        readers = [p for p in prompts if "Reading for a retro" in p]
        self.assertEqual(len(readers), 2)
        self.assertEqual(sum("--11111111.md" in p for p in readers), 1)
        self.assertTrue(all("the user corrects Claude" in p and "{{" not in p for p in prompts))
        final = [p for p in prompts if "Reading for a retro" not in p][0]
        self.assertIn("`readers/*.md`", final)
        models = [read(os.path.join(self.root, n)).split("\n") for n in os.listdir(self.root) if n.startswith("args.")]
        self.assertEqual(sorted(a[a.index("--model") + 1] for a in models), ["opus", "sonnet", "sonnet"])

    def test_failed_analysis_still_reaches_the_user(self):
        self.fake_claude(result="", code=1)
        code, _ = self.run_retro()
        self.assertEqual(code, 1)
        _, meta = trellis.pending_bundle()
        self.assertEqual(meta["status"], "failed")
        item = read(os.path.join(self.inbox, "retro.md"))
        self.assertIn("its background analysis failed", item)

    def test_without_new_sessions_the_waiting_retro_stands(self):
        self.fake_claude()
        self.run_retro()
        first, _ = trellis.pending_bundle()
        code, _ = self.run_retro()
        self.assertEqual((code, self.runs()), (0, 1))
        self.assertEqual(trellis.pending_bundle()[0], first)
        self.assertTrue(os.path.exists(os.path.join(self.inbox, "retro.md")))

    def test_the_next_run_reads_only_new_sessions_and_builds_on_the_report(self):
        self.fake_claude()
        self.run_retro()
        first, first_meta = trellis.pending_bundle()
        self.session_now(6)
        self.fake_claude(result="Three proposals wait.\n\n### 1. One\n\n### 2. Two\n\n### 3. Three\n")
        code, _ = self.run_retro()
        second, meta = trellis.pending_bundle()
        self.assertEqual((code, self.runs()), (0, 2))
        self.assertFalse(os.path.exists(first))
        self.assertEqual([n[-11:] for n in os.listdir(os.path.join(second, "sessions"))], ["66666666.md"])
        self.assertTrue(read(os.path.join(second, "previous-report.md")).startswith("Two proposals wait for you."))
        self.assertEqual((meta["since"], meta["read_since"], meta["proposals"], meta["cost_usd"]),
                         (first_meta["since"], first_meta["until"], 3, 3.0))
        self.assertEqual(sorted((s["id"][:4], bool(s.get("carried"))) for s in meta["sessions"]), [("1111", True), ("6666", False)])
        prompt = read(os.path.join(self.root, "claude.stdin"))
        self.assertIn("`previous-report.md`", prompt)
        self.assertNotIn("{{", prompt)
        self.assertTrue(read(os.path.join(self.inbox, "retro.md")).startswith("Three proposals wait."))
        shown = subprocess.run([sys.executable, SCRIPT, "show", "1111"], capture_output=True, text=True)
        self.assertIn("turn 1 ·", shown.stdout)  # a session the earlier report cites can still be opened

    def test_a_report_without_proposals_waits_quietly_until_there_is_one(self):
        os.remove(os.path.join(self.projects, "-work-app", "11111111-aaaa-bbbb-cccc-000000000001.jsonl"))
        self.session_now(7)
        self.fake_claude(result="Nothing cleared the bar.\n\n## Watching\n- one incident\n")
        code = trellis.run_retro(self.config(first_window_days=1))
        _, meta = trellis.pending_bundle()
        self.assertEqual((code, meta["status"], meta["proposals"]), (0, "quiet", 0))
        self.assertFalse(os.path.exists(os.path.join(self.inbox, "retro.md")))
        self.session_now(8)
        self.fake_claude(result="One proposal waits.\n\n### 1. It recurred\n")
        self.assertEqual(trellis.run_retro(self.config(first_window_days=1)), 0)
        directory, meta = trellis.pending_bundle()
        self.assertEqual((meta["status"], meta["proposals"]), ("prepared", 1))
        self.assertIn("Nothing cleared the bar.", read(os.path.join(directory, "previous-report.md")))
        self.assertTrue(read(os.path.join(self.inbox, "retro.md")).startswith("One proposal waits."))

    def test_a_quiet_retro_is_delivered_once_it_has_been_open_long_enough(self):
        self.fake_claude(result="Nothing cleared the bar.\n")
        code, _ = self.run_retro(quiet_days=7)  # the window reaches far back
        self.assertEqual((code, trellis.pending_bundle()[1]["status"]), (0, "prepared"))
        self.assertTrue(os.path.exists(os.path.join(self.inbox, "retro.md")))

    def test_a_remote_that_stays_down_does_not_cost_a_rereading(self):
        self.fake_claude()
        self.run_retro(remotes=["laptop"])
        first, first_meta = trellis.pending_bundle()
        self.assertIn("laptop", first_meta["failures"])
        # nothing new here, the remote still down: no analysis, the report stands
        code, _ = self.run_retro(remotes=["laptop"])
        self.assertEqual((self.runs(), trellis.pending_bundle()[0]), (1, first))
        # a new session: only it is read, and the remote is asked from the window's start
        self.session_now(6)
        self.remote()
        code, _ = self.run_retro(remotes=["laptop"])
        self.assertEqual(self.runs(), 2)
        second, meta = trellis.pending_bundle()
        self.assertEqual(meta["read_since"], first_meta["until"])
        self.assertEqual(meta["read_from"]["laptop"], first_meta["read_from"]["laptop"])
        self.assertIn("--since " + first_meta["read_from"]["laptop"][:10], read(os.path.join(self.root, "ssh.args")))
        self.assertIn("not collected is read here from the window's start", read(os.path.join(self.root, "claude.stdin")))

    def test_narration_before_the_outcome_line_is_dropped(self):
        self.fake_claude(result="Bash is refused here, so I read the digests.\n\nTwo proposals wait for you.\n\n### 1. One\n\n### 2. Two\n")
        self.run_retro()
        directory, _ = trellis.pending_bundle()
        self.assertTrue(read(os.path.join(directory, "report.md")).startswith("Two proposals wait for you."))
        self.assertEqual(trellis.lead_with_outcome("No proposals this time.\n\nQuiet week."), "No proposals this time.\n\nQuiet week.")
        self.assertEqual(trellis.lead_with_outcome("Just text.\n\nMore."), "Just text.\n\nMore.")

    def test_refused_tool_calls_are_kept_with_the_bundle(self):
        answer = json.dumps({"result": "One proposal waits.\n\n### 1. One\n", "total_cost_usd": 0.5,
                             "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": "trellis show 1111 | head"}}]})
        self.program("claude", f"cat > /dev/null\necho run >> {self.root}/claude.runs\ncat <<'JSON'\n{answer}\nJSON\n")
        self.run_retro()
        _, meta = trellis.pending_bundle()
        self.assertEqual(len(meta["refused"]), 1)
        self.assertTrue(meta["refused"][0].startswith("Bash: "))
        self.assertIn("trellis show 1111 | head", meta["refused"][0])

    def test_a_failed_run_leaves_the_earlier_report_standing(self):
        self.fake_claude()
        self.run_retro()
        first, _ = trellis.pending_bundle()
        self.session_now(9)
        self.fake_claude(result="", code=1)
        code, _ = self.run_retro()
        self.assertEqual(code, 1)
        self.assertEqual(trellis.pending_bundle()[0], first)
        self.assertTrue(read(os.path.join(self.inbox, "retro.md")).startswith("Two proposals wait for you."))

    def test_dry_run_spends_and_leaves_nothing(self):
        self.fake_claude()
        self.assertEqual(trellis.run_retro(self.config(first_window_days=100000), dry=True), 0)
        self.assertEqual((self.runs(), trellis.pending_bundle()), (0, (None, None)))

    def test_close_moves_the_watermark_and_removes_the_digests(self):
        self.fake_claude()
        _, config = self.run_retro()
        directory, meta = trellis.pending_bundle()
        self.assertEqual(trellis.close(config), 0)
        self.assertEqual(trellis.load_state()["watermark"], meta["until"])
        self.assertFalse(os.path.exists(os.path.join(directory, "sessions")))
        self.assertFalse(os.path.exists(os.path.join(self.inbox, "retro.md")))
        kept = os.listdir(os.path.join(self.notes, "retros"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(trellis.pending_bundle(), (None, None))
        # the next run starts at the watermark: the sample session is not seen again
        self.assertEqual(trellis.run_retro(config), 0)
        self.assertEqual(trellis.pending_bundle(), (None, None))

    def test_an_unreachable_remote_keeps_its_start_across_a_close(self):
        self.fake_claude()
        _, config = self.run_retro(remotes=["laptop"])
        _, meta = trellis.pending_bundle()
        start = meta["read_from"]["laptop"]
        self.assertEqual(trellis.close(config), 0)
        state = trellis.load_state()
        self.assertEqual(state["watermarks"], {"local": meta["until"], "laptop": start})
        # the next collect asks the remote from the old start, this machine from the close
        directory = trellis.collect(config)
        new = json.loads(read(os.path.join(directory, "meta.json")))
        self.assertEqual(new["read_from"], {"local": meta["until"], "laptop": start})
        self.assertEqual(new["since"], start)
        self.assertIn("**laptop: not collected**", read(os.path.join(directory, "index.md")))

    def test_a_remote_read_from_an_older_start_is_named_in_the_index(self):
        self.remote()
        state = {"watermark": "2030-01-02T00:00:00+00:00", "watermarks": {"vm": "2020-01-01T00:00:00+00:00"}}
        trellis.save_json(os.path.join(os.environ["TRELLIS_STATE"], "state.json"), state)
        directory = trellis.collect(self.config(remotes=["vm"]), until=self.until)
        self.assertIn("--since 2020-01-01", read(os.path.join(self.root, "ssh.args")))
        index = read(os.path.join(directory, "index.md"))
        self.assertIn("Window: " + trellis.local(trellis.utc("2020-01-01T00:00:00+00:00")), index)
        self.assertIn("- this machine: read from", index)

    def test_drop_leaves_the_watermark(self):
        self.fake_claude()
        _, config = self.run_retro()
        self.assertEqual(trellis.close(config, drop=True), 0)
        self.assertNotIn("watermark", trellis.load_state())
        self.assertEqual(trellis.pending_bundle(), (None, None))

    def test_show_finds_a_session_of_the_pending_bundle(self):
        self.collect()
        proc = subprocess.run([sys.executable, SCRIPT, "show", "1111", "--turn", "1"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("→ Bash: cd /work/app && pytest", proc.stdout)


class Install(Sandbox):
    def test_install_without_timer_writes_config_ledger_and_skill_link(self):
        os.environ["TRELLIS_CONFIG"] = os.path.join(self.root, "cfg", "config.toml")
        self.assertEqual(trellis.install("*-*-* 06:00", timer=False), 0)
        config = trellis.load_config()
        self.assertEqual(config["model"], trellis.DEFAULTS["model"])
        self.assertTrue(os.path.exists(os.path.join(config["notes_dir"], "ledger.md")))
        link = os.path.join(self.home, ".claude", "skills", "retro")
        self.assertTrue(os.path.exists(os.path.join(link, "SKILL.md")))
        self.assertEqual(trellis.install("*-*-* 06:00", timer=False), 0)  # twice is fine

    def test_unknown_config_key_is_an_error(self):
        with open(os.environ["TRELLIS_CONFIG"], "w") as f:
            f.write('modle = "opus"\n')
        with self.assertRaises(SystemExit):
            trellis.load_config()


if __name__ == "__main__":
    unittest.main(buffer=True)
