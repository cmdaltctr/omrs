"""Checks on watch_notify35.sh, the Mac watcher wrapper with Telegram alerts.

No real pod runs and no real Telegram HTTP call is made: stub ``curl`` and a fake watcher
command play both sides. Tests verify:

* normal log lines send no mid-run Telegram alert; only critical lines and final exit do;
* ``TG_TOKEN`` goes to ``curl`` on stdin (``-K -``) and never appears in argv or output;
* ``--dry-run`` sends zero Telegram messages;
* a missing or unreadable ``telegram.env`` still runs the watcher and keeps its exit code;
* ``SIGTERM`` forwards to the watcher so detach (exit 15) works and sends the final alert.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

PREFREEZE = Path(__file__).resolve().parents[1]
SCRIPT = PREFREEZE / "scripts" / "watch_notify35.sh"
TOKEN = "123456789:FAKE_TG_VALUE_42"  # noqa: S105 - synthetic test stub, not a real token
CHAT_ID = "987654321"

_FAKE_CURL = """#!/usr/bin/env bash
stdin="$(cat)"
printf 'ARGV: %s\\n' "$*" >> "{t}/curl.argv"
printf '%s\\n---\\n' "$stdin" >> "{t}/curl.stdin"
exit "${{STUB_CURL_RC:-0}}"
"""


def _setup(
    tmp_path: Path,
    watcher_body: str,
    *,
    make_env: bool = True,
    env_mode: int = 0o600,
) -> tuple[Path, Path, dict[str, str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    curl = bin_dir / "curl"
    curl.write_text(_FAKE_CURL.format(t=tmp_path), encoding="utf-8")
    curl.chmod(0o755)

    watcher = tmp_path / "fake_watch.sh"
    watcher.write_text(watcher_body, encoding="utf-8")
    watcher.chmod(0o755)

    tg_env = tmp_path / "telegram.env"
    if make_env:
        tg_env.write_text(
            f"# comment\nTG_TOKEN={TOKEN}\nTG_CHAT_ID={CHAT_ID}\n",
            encoding="utf-8",
        )
        tg_env.chmod(env_mode)

    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "TG_ENV": str(tg_env),
        "WATCH_CMD_OVERRIDE": str(watcher),
        "WATCH_NO_CAFFEINATE": "1",
    }
    return watcher, tg_env, env


def _messages(tmp_path: Path) -> list[str]:
    path = tmp_path / "curl.argv"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def test_clean_run_sends_start_milestones_and_final_alert_and_hides_token(tmp_path: Path) -> None:
    watcher = """#!/usr/bin/env bash
echo "[00:00:01] step 6: watching test-session.log every 60 s (cap 24.5 h)"
echo "  pod| [00:01:00] == setup: ok"
echo "  pod| [00:02:00] == ingest-fb: ok"
echo "  pod| [00:03:00] == seal-fb: ok"
echo "  pod| [00:04:00] == g2-cmp-fb: ok"
echo "  pod| [00:05:00] == search-fb-roff-hoff: ok"
echo "  pod| [00:06:00] == check-search: ok"
echo "  pod| [00:07:00] == finish: failed stages: none; skipped: none; resumed: none"
echo "RESULT end=done outputs=ok pulled-marker=written pod-stop=mac-api exit=0 folder=/tmp/x"
echo "DELETE_POD_NOW pod123"
exit 0
"""
    _, _, env = _setup(tmp_path, watcher)
    res = subprocess.run(
        ["bash", str(SCRIPT), "--pod-id", "pod123", "--stages", "main_e4b_c1024_stages.txt"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "DELETE_POD_NOW pod123" in res.stdout
    msgs = _messages(tmp_path)
    # Startup + 4 major milestones (setup, seal-fb, g2-cmp-fb, check-search) + final exit.
    # ingest-fb, search-fb-roff-hoff and finish:none stay quiet.
    assert len(msgs) == 6, msgs
    assert "started" in msgs[0] and "main_e4b_c1024" in msgs[0]
    assert "setup passed" in msgs[1]
    assert "seal-fb done" in msgs[2]
    assert "g2-cmp-fb passed" in msgs[3]
    assert "all 32 searches verified" in msgs[4]
    assert "DELETE_POD_NOW pod123" in msgs[5] and "exit=0" in msgs[5]
    # Token must never appear in stdout, stderr, or curl argv (only on stdin via -K -).
    assert TOKEN not in res.stdout + res.stderr + "\n".join(msgs)
    stdin_log = (tmp_path / "curl.stdin").read_text(encoding="utf-8")
    assert f"https://api.telegram.org/bot{TOKEN}/sendMessage" in stdin_log


def test_critical_lines_trigger_immediate_alerts_and_preserve_exit_code(tmp_path: Path) -> None:
    watcher = """#!/usr/bin/env bash
echo "  pod| [00:05:00] == ingest-fs: FAILED (exit 1)"
echo "!!! OFFSITE_NOT_VERIFIED: 02-ingest-fs.tgz"
echo "KEEP_POD pod999: off-site copy not verified"
exit 11
"""
    _, _, env = _setup(tmp_path, watcher)
    res = subprocess.run(
        ["bash", str(SCRIPT), "--pod-id", "pod999", "--stages", "main_e8b_c512_stages.txt"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 11, res.stdout + res.stderr
    msgs = _messages(tmp_path)
    assert len(msgs) == 4, msgs  # started + FAILED + OFFSITE_NOT_VERIFIED + final exit
    assert "started" in msgs[0]
    assert "ingest-fs: FAILED" in msgs[1]
    assert "OFFSITE_NOT_VERIFIED" in msgs[2]
    assert "exit=11" in msgs[3] and "KEEP_POD pod999" in msgs[3]
    assert TOKEN not in res.stdout + res.stderr + "\n".join(msgs)


def test_dry_run_sends_no_telegram_alerts(tmp_path: Path) -> None:
    watcher = """#!/usr/bin/env bash
echo "PROBLEM: something failed"
echo "DRY RUN found 1 problem(s)"
echo "[dry-run] a real run ends with: DELETE_POD_NOW pod123"
exit 2
"""
    _, _, env = _setup(tmp_path, watcher)
    res = subprocess.run(
        ["bash", str(SCRIPT), "--pod-id", "pod123", "--dry-run"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 2
    assert _messages(tmp_path) == []


def test_missing_or_loose_env_file_still_runs_watcher(tmp_path: Path) -> None:
    watcher = """#!/usr/bin/env bash
echo "DELETE_POD_NOW pod123"
exit 0
"""
    _, _, env_missing = _setup(tmp_path / "m", watcher, make_env=False)
    res = subprocess.run(
        ["bash", str(SCRIPT), "--pod-id", "pod123"],
        env=env_missing,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0
    assert "DELETE_POD_NOW pod123" in res.stdout
    assert _messages(tmp_path / "m") == []

    _, _, env_loose = _setup(tmp_path / "l", watcher, make_env=True, env_mode=0o644)
    res2 = subprocess.run(
        ["bash", str(SCRIPT), "--pod-id", "pod123"],
        env=env_loose,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res2.returncode == 0
    assert "mode 600" in res2.stderr
    assert _messages(tmp_path / "l") == []


def test_sigterm_forwards_to_watcher_and_reports_detach_exit(tmp_path: Path) -> None:
    ready = tmp_path / "ready"
    watcher = f"""#!/usr/bin/env bash
on_term() {{
  echo "SIGTERM received: detaching, the chain runs on"
  echo "KEEP_POD pod777: detached"
  exit 15
}}
trap on_term TERM
touch "{ready}"
while true; do sleep 0.1; done
"""
    _, _, env = _setup(tmp_path, watcher)
    proc = subprocess.Popen(
        ["bash", str(SCRIPT), "--pod-id", "pod777", "--stages", "main_e4b_c1024_stages.txt"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10
    while not ready.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert ready.exists(), "watcher did not start"
    proc.send_signal(signal.SIGTERM)
    out, err = proc.communicate(timeout=15)
    assert proc.returncode == 15, out + err
    assert "KEEP_POD pod777: detached" in out
    msgs = _messages(tmp_path)
    assert len(msgs) == 2 and "started" in msgs[0]
    assert "exit=15" in msgs[1] and "KEEP_POD pod777" in msgs[1]


def test_gnu_stat_is_used_without_polluting_mode_from_bsd_flag(tmp_path: Path) -> None:
    watcher = '#!/usr/bin/env bash\necho "DELETE_POD_NOW pod123"\nexit 0\n'
    _, _, env = _setup(tmp_path, watcher)
    stat_stub = tmp_path / "bin" / "stat"
    stat_stub.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "-f" ]; then echo "File: /fake fs info"; exit 1; fi\n'
        'if [ "$1" = "-c" ]; then echo "600"; exit 0; fi\n'
        "exit 1\n",
        encoding="utf-8",
    )
    stat_stub.chmod(0o755)
    res = subprocess.run(
        ["bash", str(SCRIPT), "--pod-id", "pod123"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "must be mode 600" not in res.stderr
    assert len(_messages(tmp_path)) == 2  # started + final exit


def test_phase2_and_baseline_milestones_send_alerts(tmp_path: Path) -> None:
    watcher = """#!/usr/bin/env bash
echo "  pod| [00:01:00] == unpack-meta: ok"
echo "  pod| [00:02:00] == answer-fb-roff-hoff: ok"
echo "  pod| [00:03:00] == g1-fb-r4b-hon-t20k: ok"
echo "  pod| [00:04:00] == gate-g1: ok"
echo "  pod| [00:05:00] == judge-fs-r4b-hon-t20k: ok"
echo "  pod| [00:06:00] == ragas-fs-r4b-hon-t20k: ok"
echo "  pod| [00:07:00] == check-kinds: ok"
echo "  pod| [00:08:00] == closedbook-fs: ok"
echo "  pod| [00:09:00] == oracle-fs: ok"
echo "  pod| [00:10:00] == check-ragas-oracle: ok"
echo "DELETE_POD_NOW pod321"
exit 0
"""
    _, _, env = _setup(tmp_path, watcher)
    res = subprocess.run(
        ["bash", str(SCRIPT), "--pod-id", "pod321", "--stages", "main_p2_e8b_c2048_r1_stages.txt"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    msgs = _messages(tmp_path)
    # started + 9 Phase 2/baseline milestones (answer-fb-roff-hoff stays quiet) + final exit.
    assert len(msgs) == 11, msgs
    assert "metadata unpacked" in msgs[1]
    assert "FinanceBench (1/4)" in msgs[2]
    assert "Gate G1 passed (4/4)" in msgs[3]
    assert "FreshStack (4/4), starting Ragas" in msgs[4]
    assert "FreshStack (4/4), starting claim-kinds" in msgs[5]
    assert "all Phase 2 outputs verified" in msgs[6]
    assert "closed-book answers done (4/4)" in msgs[7]
    assert "oracle answers done (4/4)" in msgs[8]
    assert "all baseline outputs verified" in msgs[9]
    assert "DELETE_POD_NOW pod321" in msgs[10] and "exit=0" in msgs[10]
