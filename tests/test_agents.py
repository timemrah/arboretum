"""Sessions opened by other agents (D119), read from a made-up /proc."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

from arboretum import agents
from arboretum.agents import Child, Tab

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")

TASK = "\n  Review   the diff\nand report"


def process(proc: Path, pid: int, argv: list[str], env: dict, cwd: Path, files=(), started=500) -> None:
    p = proc / str(pid)
    (p / "fd").mkdir(parents=True)
    (p / "cmdline").write_text("\0".join(argv) + "\0")
    (p / "environ").write_text("\0".join(f"{k}={v}" for k, v in env.items()) + "\0")
    # Field 22 is the start time; the name may hold spaces and brackets.
    (p / "stat").write_text(f"{pid} (a) b) S " + " ".join(["0"] * 18) + f" {started} 0 0")
    (p / "cwd").symlink_to(cwd)
    for n, f in enumerate(files):
        (p / "fd" / str(n)).symlink_to(f)


def codex_log(home: Path, sid: str, cwd: str, source="exec") -> Path:
    log = home / ".codex/sessions/2026/12/26" / f"rollout-2026-12-26T02-41-26-{sid}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    item = {"type": "UserMessage", "content": [{"type": "text", "text": TASK}]}
    meta = {"type": "session_meta", "payload": {"id": sid, "cwd": cwd, "source": source}}
    task = {"type": "event_msg", "payload": {"type": "item_completed", "item": item}}
    log.write_text(json.dumps(meta) + "\n" + json.dumps(task) + "\n")
    return log


@pytest.fixture
def machine(tmp_path, monkeypatch):
    for name in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    proc, home, cwd = tmp_path / "proc", tmp_path / "home", tmp_path / "work"
    for d in (proc, home, cwd):
        d.mkdir()
    (proc / "stat").write_text("cpu 0\nbtime 1000\n")
    return proc, home, cwd


BY_CLAUDE = {agents.MARK: "m1", "CLAUDE_CODE_SESSION_ID": "c-parent"}


def test_codex_opened_by_claude_is_found_with_its_task(machine):
    proc, home, cwd = machine
    log = codex_log(home, "x1", str(cwd))
    process(proc, 10, ["/opt/codex", "exec", "hi"], BY_CLAUDE, cwd, [log])
    [child] = agents.scan(["m1"], proc, home)
    assert (child.agent, child.id, child.pid, child.mark, child.cwd) == ("codex", "x1", 10, "m1", str(cwd))
    assert child.title == "Review the diff"
    assert child.openers == (("claude", "c-parent"),)
    assert agents.scan(["other"], proc, home) == []


def test_what_the_user_started_or_the_app_server_holds_is_not_a_child(machine):
    proc, home, cwd = machine
    log = codex_log(home, "x1", str(cwd))
    window = codex_log(home, "x2", str(cwd), source="vscode")
    process(proc, 10, ["codex", "exec"], {agents.MARK: "m1"}, cwd, [log])         # typed by hand
    process(proc, 11, ["codex", "app-server"], BY_CLAUDE, cwd, [log])
    process(proc, 12, ["codex"], BY_CLAUDE, cwd, [window])
    assert agents.scan(["m1"], proc, home) == []


def test_claude_is_found_by_its_session_file_and_its_helpers_are_not(machine):
    proc, home, cwd = machine
    (home / ".claude/sessions").mkdir(parents=True)
    (home / ".claude/sessions/20.json").write_text(json.dumps({"sessionId": "c1", "cwd": str(cwd)}))
    process(proc, 20, ["claude", "-p", "x"], BY_CLAUDE, cwd)
    process(proc, 21, ["/bin/bash", "-c", "x"], {**BY_CLAUDE, "CLAUDE_CODE_SESSION_ID": "c1"}, cwd)
    assert agents.scan(["m1"], proc, home) == []        # no record yet: a later look has it
    log = home / ".claude/projects/-work/c1.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": TASK}}) + "\n")
    [child] = agents.scan(["m1"], proc, home)
    assert (child.agent, child.id, child.title, child.log) == ("claude", "c1", "Review the diff", str(log))


def opencode_db(home: Path) -> sqlite3.Connection:
    db = home / ".local/share/opencode/opencode.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE session_v2 (id, parent_id, directory, time_created);
        CREATE TABLE session_message (id, session_id, type, seq, data);
        CREATE TABLE session_part (message_id, session_id, ordinal, data);""")
    return con


def test_opencode_run_is_matched_to_the_session_created_after_it_started(machine):
    proc, home, cwd = machine
    con = opencode_db(home)
    start = 1000 + 500 / os.sysconf("SC_CLK_TCK")
    con.executemany("INSERT INTO session_v2 VALUES (?, NULL, ?, ?)", [
        ("old", str(cwd), (start - 60) * 1000), ("elsewhere", "/x", (start + 1) * 1000),
        ("mine", str(cwd), (start + 2) * 1000), ("later", str(cwd), (start + 90) * 1000)])
    con.execute("INSERT INTO session_message VALUES ('u', 'mine', 'user', 1, ?)",
                (json.dumps({"text": TASK}),))
    con.commit()
    process(proc, 30, ["opencode", "run", "x"], BY_CLAUDE, cwd)
    [child] = agents.scan(["m1"], proc, home)
    assert (child.agent, child.id, child.title) == ("opencode", "mine", "Review the diff")


def test_opencode_steps_wait_for_a_message_to_be_whole(machine):
    _proc, home, _cwd = machine
    con = opencode_db(home)
    done, open_ = json.dumps({"time": {"completed": 5}}), json.dumps({"time": {}})
    con.executemany("INSERT INTO session_message VALUES (?, 's', ?, ?, ?)",
                    [("u", "user", 1, json.dumps({"text": "go"})), ("a", "assistant", 2, done),
                     ("b", "assistant", 3, open_)])
    tool = {"type": "tool", "name": "shell", "state": {"input": {"command": "ls"}}}
    con.executemany("INSERT INTO session_part VALUES (?, 's', ?, ?)",
                    [("a", 0, json.dumps({"type": "reasoning", "text": "hm"})), ("a", 1, json.dumps(tool)),
                     ("a", 2, json.dumps({"type": "text", "text": "ok"})),
                     ("b", 0, json.dumps({"type": "text", "text": "hal"}))])
    con.commit()
    db = str(home / ".local/share/opencode/opencode.db")
    assert agents.opencode_steps(db, "s") == [("user", "go"), ("tool", "ls"), ("agent", "ok")]


def child(sid, started=1.0, mark="m1", openers=(("claude", "c-parent"),), agent="codex") -> Child:
    return Child(agent, sid, 1, mark, "/w", "", started, openers)


def test_the_innermost_agent_of_a_chain_is_the_opener():
    tabs = [Tab("m1", "claude", "/w")]
    first = child("x1")
    second = child("c2", 2, openers=(("claude", "c-parent"), ("codex", "x1")), agent="claude")
    third = child("x3", 3, openers=(("claude", "c2"), ("codex", "x1")))
    known = [first, second, third]
    assert agents.opener(first, known, tabs) == "m1"
    assert agents.opener(second, known, tabs) == "x1"
    assert agents.opener(third, known, tabs) == "c2"
    assert agents.opener(child("z", mark="gone"), known, tabs) is None


def test_a_shared_server_with_another_tabs_mark_is_seen_through():
    tabs = [Tab("m1", "codex", "/a"), Tab("m2", "codex", "/b"), Tab("m3", "claude", "/b")]
    c = child("c9", openers=(("codex", "window"),), agent="claude")
    assert agents.opener(c, [], tabs, lambda a, s: "/b") == "m2"
    assert agents.opener(c, [], tabs, lambda a, s: "/a") == "m1"
    assert agents.opener(c, [], tabs, lambda a, s: "/nowhere") == "m1"
    assert agents.opener(c, [], tabs) == "m1"


def test_opened_sessions_stand_right_of_their_opener():
    by = {"kid1": "a", "kid2": "a", "grandkid": "kid1", "orphan": "closed"}
    order = ["kid2", "a", "b", "grandkid", "orphan", "kid1"]
    assert agents.nest(order, by.get) == ["a", "kid2", "kid1", "grandkid", "b", "orphan"]


def test_resume_names_the_folder_only_while_it_exists(tmp_path):
    here = tmp_path / "my work"
    here.mkdir()
    line = agents.resume_command("codex", "x1", str(here))
    assert line == f"codex resume -c check_for_update_on_startup=false -C '{here}' x1"
    assert agents.resume_command("codex", "x1", "/gone") == \
        "codex resume -c check_for_update_on_startup=false x1"
    assert agents.resume_command("claude", "c1", str(here)) == f"cd '{here}' && claude --resume c1"
    assert agents.resume_command("opencode", "o1", "/gone") == "opencode --session o1"


def test_reading_records_survives_unknown_lines():
    cmd = {"type": "CommandExecution", "command": ["/bin/bash", "-lc", "git diff"]}
    line = json.dumps({"type": "event_msg", "payload": {"type": "item_completed", "item": cmd}})
    assert agents.steps_of("codex", line) == [("tool", "git diff")]
    said = {"type": "assistant", "message": {"content": [
        {"type": "text", "text": "hi"}, {"type": "tool_use", "name": "Read", "input": {"file_path": "/a"}}]}}
    assert agents.steps_of("claude", json.dumps(said)) == [("agent", "hi"), ("tool", "Read /a")]
    for junk in ("", "{", "[]", "null", '{"type": "event_msg", "payload": {"type": "item_completed"}}'):
        assert agents.steps_of("codex", junk) == []
    assert agents.steps_of("claude", '{"type": "user"}') == []


def test_live_view_prints_no_escape_sequence_from_a_record():
    follow = pytest.importorskip("arboretum.gui.follow")
    assert follow.printable("a\x1b]0;x\x07b\tç\n") == "a]0;xb\tç\n"
    assert follow.render("tool", "\n".join("123456")).count("\r\n") == 6      # four lines, "…", a blank


def test_live_view_joins_a_line_written_in_two_pieces(tmp_path):
    follow = pytest.importorskip("arboretum.gui.follow")
    log = tmp_path / "r.jsonl"
    said = {"type": "user", "message": {"content": "selam ç"}}
    line = json.dumps(said, ensure_ascii=False).encode() + b"\n"
    log.write_bytes(line[:-5])
    record = follow.Record("claude", str(log), "s")
    assert record.new() == []
    log.write_bytes(line)
    assert record.new() == [("user", "selam ç")]
    assert record.new() == []


def test_panel_places_opened_agents_and_keeps_closed_ones_away(monkeypatch):
    terminal = pytest.importorskip("arboretum.gui.terminal")
    from unittest.mock import Mock
    monkeypatch.setattr(terminal, "when_gone", Mock())
    panel = terminal.TerminalPanel.__new__(terminal.TerminalPanel)
    panel.win, panel._fill_tabs, panel.watch = Mock(), Mock(), Mock()
    panel.win.ws.root = Path("/root")
    claude = terminal.Session("WEB/app", 1, terminal.AGENT_COMMANDS["claude"], mark="m1")
    panel.terms, panel.pids, panel.kids = {claude: Mock()}, {}, {}
    panel.order, panel.used, panel.recent = [claude], [claude], [claude]
    one, two = child("x1"), child("c2", 2, openers=(("codex", "x1"),), agent="claude")
    panel._agents_found([two, one])
    kid, grandkid = panel.kids["x1"], panel.kids["c2"]
    assert kid.opener is claude and grandkid.opener is kid
    assert (kid.path, kid.agent, kid.running) == ("WEB/app", "codex", True)
    assert len({s.number for s in panel.order}) == 3
    panel._agents_found([one, two])
    assert len(panel.order) == 3
    panel._close(kid)
    panel._agents_found([one, two])
    assert panel.order == [claude, grandkid] and panel.kids["x1"] is None


def test_window_titles_tell_the_subject_and_whether_the_agent_works():
    # As recorded from Claude Code 2.1.358, Codex 0.179 and OpenCode (D120).
    read = agents.read_title
    assert read("claude", "Claude Code") == ("", False)
    assert read("claude", "◐ Claude Code") == ("", True)
    assert read("claude", "◑ Sleep 6 shell command") == ("Sleep 6 shell command", True)
    assert read("claude", "✳ Sleep 6 shell command") == ("Sleep 6 shell command", False)
    assert read("codex", "⠸ arboretum") == ("", True)
    assert read("codex", "⠙ Fix a | b | arboretum") == ("Fix a | b", True)
    assert read("codex", "Run sleep command | arboretum") == ("Run sleep command", False)
    assert read("opencode", "OC | Shell sleep") == ("Shell sleep", None)
    assert read("opencode", "OpenCode") == ("", None)
    for agent in agents.OPENER_IDS:         # quit: the shell's own title is back
        assert read(agent, "user@host: ~/work") == read(agent, "") == ("", None)


def test_agents_are_listed_under_their_folder_with_who_opened_them():
    by = {"kid": "claude", "grandkid": "kid", "stray": "a plain terminal"}
    units = [("WEB/app", ["claude", "kid", "grandkid", "codex", "stray"]), ("notes", [])]
    assert agents.by_folder(units, by.get) == [
        ("WEB/app", [("claude", 0), ("kid", 1), ("grandkid", 2), ("codex", 0), ("stray", 0)])]


def test_agent_rows_say_what_who_where_and_state():
    pytest.importorskip("arboretum.gui.terminal")
    from arboretum.gui.agentlist import texts
    from arboretum.gui.terminal import AGENT_COMMANDS, Session
    s = Session("WEB/app/api", 1, AGENT_COMMANDS["claude"])
    assert texts(s, "WEB/app") == ("Claude Code", "api")
    s.topic, s.working = "Fix login", True
    assert texts(s, "WEB/app") == ("Fix login", "Claude Code · api · Working")
    s.working = False
    assert texts(s, "WEB/app/api") == ("Fix login", "Claude Code · Waiting for you")
    kid = Session("WEB/app/api", 2, child=child("x1"), opener=s, running=True)
    assert texts(kid, "WEB/app") == ("Codex", "Working")
