"""Plan limits of the coding agents: reading each one's answer (D113)."""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from arboretum import quota
from arboretum.quota import MONTH, SESSION, WEEK, Meter, QuotaError

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def claude(text: str) -> str:
    return json.dumps({"result": text})


def ts(*args) -> float:
    return datetime(*args, tzinfo=UTC).timestamp()


def test_claude():
    out = claude("You are using your subscription\n\n"
                 "Current session: 26% used · 1h 55m of 5h · resets Dec 22, 1:40pm (Europe/Istanbul)\n"
                 "Current week (all models): 11% used · resets Dec 24, 11am (Europe/Istanbul)\n\n"
                 "Last 24h\n  80%  Start fresh\n")
    assert quota.parse_claude(out, NOW) == [Meter(SESSION, 26, ts(2026, 12, 22, 10, 40)),
                                            Meter(WEEK, 11, ts(2026, 12, 24, 8))]


@pytest.mark.parametrize("text, at", [
    ("resets Jan 2, 12am (UTC)", ts(2027, 1, 2)),          # next year
    ("resets 8am (UTC)", ts(2026, 12, 23, 8)),             # already past today
    ("resets 12:30pm (UTC)", ts(2026, 12, 22, 12, 30)),
    ("resets Dec 22, 1pm (No/Where)", None),
    ("", None),
])
def test_claude_reset(text, at):
    assert quota.parse_claude(claude(f"Current session: 5% used · {text}"), NOW)[0].resets_at == at


def test_claude_paid_per_use_has_no_meters():
    assert quota.parse_claude(claude("Estimated cost: $0.0000"), NOW) == []


def test_codex():
    result = {"rateLimits": {"primary": {"usedPercent": 37, "windowDurationMins": 300, "resetsAt": 100},
                             "secondary": {"usedPercent": 40, "windowDurationMins": 10080, "resetsAt": 200}}}
    assert quota.parse_codex(result) == [Meter(SESSION, 37, 100), Meter(WEEK, 40, 200)]
    weekly_only = {"rateLimits": {"primary": {"usedPercent": 1, "windowDurationMins": 10080},
                                  "secondary": None}}
    assert quota.parse_codex(weekly_only) == [Meter(WEEK, 1, None)]


def test_opencode():
    def meter(percent, at):
        return {"percent": percent, "limited": False, "resetsAt": at}
    go = {"rolling": meter(0, 1000), "weekly": meter(1, 2000), "monthly": meter(26, 3000)}
    assert quota.parse_opencode(json.dumps({"data": {"go": go}})) == [
        Meter(SESSION, 0, 1), Meter(WEEK, 1, 2), Meter(MONTH, 26, 3)]
    assert quota.parse_opencode('{"data": null}') == []
    assert quota.parse_opencode('{"data": {"budgets": []}}') == []


def test_percent_stays_in_range():
    assert [Meter(WEEK, u, None).percent for u in (0, 26.4, 100, 130)] == [0, 26, 100, 100]


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    """A home whose agents are fakes; the real ones are out of reach."""
    if os.name == "nt":
        pytest.skip("the fakes are shell-run scripts")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    return tmp_path


def fake(home: Path, name: str, body: str) -> None:
    exe = home / ".nvm/versions/node/v26.1.0/bin" / name
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_text(f"#!{sys.executable}\n{body}")
    exe.chmod(0o755)


def test_not_installed(home):
    assert not quota.read("claude").installed


def test_found_outside_path(home):
    answer = json.dumps({"data": {"go": {"weekly": {"percent": 5, "resetsAt": 1000}}}})
    fake(home, "opencode", f"print({answer!r})")
    assert quota.read("opencode").meters == [Meter(WEEK, 5, 1)]


def test_failure_and_unknown_format(home):
    fake(home, "claude", "raise SystemExit(1)")
    fake(home, "opencode", "print('hello')")
    for agent in ("claude", "opencode"):
        with pytest.raises(QuotaError):
            quota.read(agent)


CODEX = """import json, sys, time
for line in sys.stdin:
    m = json.loads(line)
    if m.get("id") == 2:
        print(json.dumps({"method": "something/else"}), flush=True)
        print(json.dumps({"id": 2, **ANSWER}), flush=True)
        time.sleep(60)      # a server does not end by itself
"""


def test_codex_server(home):
    fake(home, "codex", 'ANSWER = {"result": {"rateLimits": {"primary": {"usedPercent": 3}}}}\n' + CODEX)
    assert quota.read("codex").meters == [Meter(SESSION, 3, None)]
    fake(home, "codex", 'ANSWER = {"error": {"message": "codex account authentication required"}}\n' + CODEX)
    assert quota.read("codex").meters == []
    fake(home, "codex", "")
    with pytest.raises(QuotaError):
        quota.read("codex")


def test_words():
    labels = pytest.importorskip("arboretum.gui.labels")
    now = datetime(2026, 12, 22, 9, 0)
    assert labels.quota_reset(datetime(2026, 12, 22, 13, 40).timestamp(), now) == "13:40"
    assert labels.quota_reset(datetime(2026, 12, 24, 11, 0).timestamp(), now) == "24.12 11:00"
    assert labels.quota_tip(Meter(WEEK, 11, None), now) == "Week: 11% used"
    assert [labels.quota_level(n) for n in (0, 74, 75, 89, 90, 100)] == [
        "plenty", "plenty", "low", "low", "out", "out"]


def test_never_starts_the_opencode_desktop_client(tmp_path, monkeypatch):
    monkeypatch.setattr(quota.shutil, "which", lambda n, path=None: n if "/" in n else f"/usr/bin/{n}")
    monkeypatch.setattr(quota, "_DESKTOP_OPENCODE", tmp_path / "absent")
    assert quota._find("opencode", "") == "/usr/bin/opencode"
    monkeypatch.setattr(quota, "_DESKTOP_OPENCODE", tmp_path)
    assert quota._find("opencode", "") == str(tmp_path / "opencode-cli")
    assert quota._find("claude", "") == "/usr/bin/claude"


def test_a_stuck_agent_is_stopped(home, monkeypatch):
    monkeypatch.setattr(quota, "TIMEOUT", 0.5)
    fake(home, "claude", "import time; time.sleep(60)")
    fake(home, "codex", "import time; time.sleep(60)")
    for agent in ("claude", "codex"):
        with pytest.raises(QuotaError):
            quota.read(agent)
