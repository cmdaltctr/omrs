"""Mac side of the Exp 35 test pod session (task 9.2): copy, launch, watch, pull.

Usage: TEST_SESSION_RUNBOOK.md. No --ssh-host: runpod_ssh35.py reads the address from RunPod.
It never deletes a pod; after a clean end it stops the pod through the RunPod API
(watch_podstop35.py). The last line is ``DELETE_POD_NOW <pod id>``, or ``KEEP_POD`` when the
pod was kept (--keep-pod-on-fail, a hold). No key is printed. Idle = stage
timeout + 10 min. After idle, the cap or a signal it stops the chain (watch_stop35.py) before
the pull. Each finished stage is pulled when it appears (watch_stages35.py).
A signal only detaches (exit 15, KEEP_POD, the chain runs on; ``--attach`` rejoins).
``touch <results folder>/STOP`` before the signal stops the chain instead (exit 12).
Test hook: MAC_WATCH35_FAKE_CLOCK=1 makes every wait move a virtual clock (no sleep).
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import signal
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
REPO = EXP.parents[1]
sys.path[:0] = [p for p in (str(EXP), str(REPO)) if p not in sys.path]

from prefreeze.watch import (  # noqa: E402
    runpod_ssh35,
    watch_modes35,
    watch_offsite35,
    watch_podstop35,
    watch_stages35,
    watch_zai35,
)
from prefreeze.watch.watch_inputs35 import (  # noqa: E402
    EXAMPLES,
    INPUTS_TGZ,
    POD_ID_FILE,
    STAGES,
    Plan,
    build_inputs,
    prepare,
    sha256,
    unsafe,
)
from prefreeze.watch.watch_pod35 import Pod, say  # noqa: E402
from prefreeze.watch.watch_stop35 import stop_chain  # noqa: E402

WORK = "/root/exp35-work"  # the pod's own disk; /workspace (a network mount) is a spare only
INPUTS, REMOTE_REPO, LOG = f"{WORK}/inputs", f"{WORK}/omrs", f"{WORK}/test-session.log"
TARBALL, OWN_TARBALL = f"{WORK}/test-session-out.tgz", f"{WORK}/watcher-out.tgz"
OUT_PARENT, OUT_NAME = f"{WORK}/exp35-test", "out"
PULLED, SESSION_ENV, SESSION = f"{WORK}/PULLED", f"{WORK}/session.env", "exp35"
ZAI_ENV, STAGE_OUT, STOP_GRACE_MIN = f"{WORK}/.zai_env", f"{WORK}/stage-out", 120
STAGES_OVERRIDE = f"{WORK}/stages.override.txt"
REMOTE_HERE = f"{REMOTE_REPO}/experiments/{EXP.name}/prefreeze/scripts"
LAUNCH = f"WORK={WORK} bash {REMOTE_HERE}/launch35.sh > {LOG} 2>&1"

POLL_S, SSH_POLL_S = 60, 15
SSH_WAIT_S, IDLE_S, SSH_LOST_S, IDLE_GRACE_S = 15 * 60, 30 * 60, 10 * 60, 10 * 60
SETTLE_S, BEAT_S, LOG_COPY_S, PULL_COPY_S = 10 * 60, 30 * 60, 10 * 60, 45 * 60

DONE, STOP = "TEST_SESSION_DONE", "STOP:"
STOP_FAILED, STOP_SENT = "POD_STOP_FAILED", "pod stop sent with:"
_STAGE_START = re.compile(r"== \S+: start \(timeout (\d+)s\)")  # idle = timeout + grace
_SHOWN = re.compile(r"^\[\d\d:\d\d:\d\d\] (==|test pod session|PULLED seen|no .*PULLED)")
EXIT = {"done": 0, "internal": 1, "refused": 2, "stop-failed": 3, "no-ssh": 4, "setup": 5,
        "stop-line": 6, "session-ended": 7, "idle": 8, "wall-cap": 9, "ssh-lost": 10,
        "pull": 11, "interrupted": 12, "no-address": 13, "kept": 14,
        "detached": 15}  # fmt: skip
_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
LAUNCH_CMD = (
    "command -v tmux >/dev/null || { echo 'tmux is not on the pod'; exit 1; }; "
    f"if tmux has-session -t {SESSION} 2>/dev/null; then "
    f"echo 'tmux session {SESSION} already exists'; exit 1; fi; "
    f"tmux new-session -d -s {SESSION} {shlex.quote(LAUNCH)}"
)
WHICH_CMD = (
    f"if [ -f {TARBALL} ] && [ -f {TARBALL}.sha256 ]; then echo chain; "
    f"elif [ -d {OUT_PARENT}/{OUT_NAME} ]; then echo out; else echo none; fi"
)
# GNU tar exit 1 means a file changed while it was read (the chain may still write).
PACK_CMD = (
    f"cd {OUT_PARENT} && {{ tar -czf {OWN_TARBALL} --exclude=stores {OUT_NAME}; [ $? -le 1 ]; }} "
    f"&& sha256sum {OWN_TARBALL} > {OWN_TARBALL}.sha256"
)


KEEP_TEXT = (  # the last line when the chain kept the pod after a failure
    "fix the stage and push the fix, then run again with --resume and the new --commit "
    "(otherwise the same arguments); delete the pod yourself when done"
)
ATTACH_HOLD = (  # why the last line is KEEP_POD until --attach is on the chain
    "--attach did not end normally: the pod may run the chain and hold stage tarballs "
    "that the Mac lacks. Fix the cause and run --attach (or --resume) again"
)
_hold: list[str] = []  # why the last line is KEEP_POD and not DELETE_POD_NOW
_stop: list[Path] = []  # the STOP file of the results folder: a deliberate stop


class Interrupted(Exception):
    """SIGTERM, SIGINT or SIGHUP reached the watcher."""


def _interrupt(signum: int, _frame: object) -> None:
    for sig in _SIGNALS:  # raise once: later signals (uv run forwards them) cannot stop the pull
        signal.signal(sig, signal.SIG_IGN)
    raise Interrupted(signal.Signals(signum).name)


_FAKE_CLOCK = os.environ.get("MAC_WATCH35_FAKE_CLOCK") == "1"
_offset = 0.0


def now() -> float:
    return time.monotonic() + _offset


def pause(seconds: float) -> None:
    """Sleep; with MAC_WATCH35_FAKE_CLOCK=1, move the virtual clock instead (tests)."""
    global _offset
    if _FAKE_CLOCK:
        _offset += seconds
    else:
        time.sleep(seconds)


def setup_cmds(plan: Plan, shas: dict[str, str], stages_sha: str = "") -> list[str]:
    """Step 5: check the inputs, place the repository, write session.env, start the chain."""
    pairs = " ".join(f"{sha} {shlex.quote(name)}" for name, sha in shas.items())
    values = [f"COMMIT={plan.commit}", f"STOP_GRACE_MIN={STOP_GRACE_MIN}"]
    values.append(
        f"STAGES_FILE={STAGES_OVERRIDE if plan.stages_local else f'{REMOTE_HERE}/{plan.stages}'}"
    )
    values += watch_offsite35.session_values(plan) + watch_stages35.flag_values(plan)
    stale = [TARBALL, f"{TARBALL}.sha256", OWN_TARBALL, f"{OWN_TARBALL}.sha256", PULLED]
    return [
        watch_stages35.release_hold_cmd(WORK, SESSION),  # first: a held chain must end before git
        f"cd {INPUTS} && printf '%s  %s\\n' {pairs} | sha256sum -c -",
        *watch_modes35.local_stages_cmds(plan, STAGES_OVERRIDE, stages_sha, SESSION),
        f"set -e; [ -d {REMOTE_REPO}/.git ] || git clone -q {shlex.quote(plan.repo_url)} "
        f"{REMOTE_REPO}; cd {REMOTE_REPO}; git fetch -q origin; "
        f'git checkout -q --detach {plan.commit}; test "$(git rev-parse HEAD)" = {plan.commit}',
        f"printf '%s\\n' {shlex.join(values)} > {SESSION_ENV}",
        *([watch_stages35.stale_cmd(stale)] if plan.resume else []),  # the chain rewrites them
        LAUNCH_CMD,
    ]


def poll_cmd(offset: int) -> str:
    alive = f's=0; tmux has-session -t {SESSION} 2>/dev/null && s=1; echo "ALIVE $s"'
    return f"{alive}; tail -c +{offset + 1} {LOG} 2>/dev/null; true"


@dataclass
class Watch:
    """What the watcher knows of the chain from its log."""

    offset: int = 0
    partial: str = ""
    alive: bool = True
    done: bool = False
    stop_line: str = ""
    stop_failed: bool = False
    stop_sent: bool = False
    kept: bool = False  # the chain left the pod running (POD_KEPT, --keep-pod-on-fail)
    failed_stages: bool = False  # the chain's finish line names a failed stage
    last_growth: float = 0.0
    idle_s: int = IDLE_S

    def scan(self, line: str) -> None:
        started = _STAGE_START.search(line)
        if started:  # a quiet stage may run to its own timeout, plus a grace
            self.idle_s = max(IDLE_S, int(started.group(1)) + IDLE_GRACE_S)
        self.done |= DONE in line
        self.stop_failed |= STOP_FAILED in line
        self.stop_sent |= STOP_SENT in line
        self.kept |= watch_stages35.KEPT in line
        self.failed_stages |= "== finish: failed stages: " in line and "stages: none;" not in line
        if STOP in line and not self.stop_line:
            self.stop_line = line.strip()
        marks = (DONE, STOP, STOP_FAILED, STOP_SENT, watch_stages35.KEPT)
        if any(m in line for m in marks) or _SHOWN.match(line):
            print(f"  pod| {line.rstrip()[:300]}", flush=True)

    def feed(self, text: str) -> None:
        lines = (self.partial + text).split("\n")
        self.partial = lines.pop()
        for line in lines:
            self.scan(line)


def poll(pod: Pod, w: Watch) -> bool | None:
    """Read the session state and the new log bytes: ``None`` when SSH fails, else growth."""
    result = pod.ssh(poll_cmd(w.offset))
    if result is None or result.returncode != 0 or not result.stdout.startswith(b"ALIVE "):
        return None
    head, _, body = result.stdout.partition(b"\n")
    w.alive = head.strip() == b"ALIVE 1"
    w.offset += len(body)
    w.feed(body.decode("utf-8", "replace"))
    return bool(body)


def setup(pod: Pod, plan: Plan, shas: dict[str, str]) -> str | None:
    """Steps 3 to 5; return the EXIT key of a failure, or ``None``."""
    say(f"step 3: wait up to {SSH_WAIT_S // 60} min for SSH on {pod.host}:{pod.port}")
    start = now()
    while (up := pod.ssh("true", timeout=60)) is None or up.returncode != 0:
        if now() - start >= SSH_WAIT_S:
            say(f"no SSH after {SSH_WAIT_S // 60} min")
            return "no-ssh"
        pause(SSH_POLL_S)
    if plan.attach:
        if why := watch_modes35.attach_refusal(pod, SESSION, PULLED):
            say(f"REFUSED: {why}")
            return "refused"  # the attach hold stays: no delete line
        _hold.remove(ATTACH_HOLD)  # the watcher is on the chain: a normal end applies
        say("steps 4 and 5: --attach: the chain runs; no inputs copy, no session.env, no launch")
        return None
    check = pod.ssh(watch_stages35.inputs_match_cmd(INPUTS, shas)) if plan.resume else None
    held = check is not None and check.returncode == 0
    if held:
        say("step 4: --resume: the pod holds the inputs with matching SHA-256; no copy")
    else:
        say(f"step 4: copy the inputs to {INPUTS}")
    names = (*shas, f"{INPUTS_TGZ}.sha256")
    files, dest = [str(plan.folder / "inputs" / n) for n in names], pod.remote(f"{INPUTS}/")
    if not held and not (
        pod.ok(f"mkdir -p {INPUTS}") and (pod.copy(files, dest) or pod.copy(files, dest))
    ):
        return "setup"
    if plan.seed_from and not watch_modes35.seed(pod, plan, STAGE_OUT, say):
        return "setup"
    stages_sha = (
        watch_modes35.copy_local_stages(pod, plan, STAGES_OVERRIDE, say)
        if plan.stages_local
        else ""
    )
    if stages_sha is None:
        return "setup"
    say(f"step 5: check the SHA-256 on the pod; {REMOTE_REPO} at {plan.commit}; launch")
    commands = setup_cmds(plan, shas, stages_sha)
    return None if watch_zai35.run_setup(pod, commands, ZAI_ENV) else "setup"


def watch(
    pod: Pod, w: Watch, cap_s: float, start: float, stages: watch_stages35.StagePull | None = None
) -> str:
    """Step 6: poll until an end condition; return its EXIT key."""
    failing_since: float | None = None
    beat = w.last_growth = now()
    try:
        while True:
            grew = poll(pod, w)
            at = now()
            if grew is None:
                failing_since = at if failing_since is None else failing_since
                if at - failing_since >= SSH_LOST_S:
                    say(f"no SSH for {SSH_LOST_S // 60} min")
                    return "ssh-lost"
            else:
                failing_since, w.last_growth = None, at if grew else w.last_growth
                if stages:  # after a good poll only: a lost link never waits on a copy.
                    stages.pull_new()  # `at` stays the poll time: a long copy is not idle time
                if w.stop_line or w.done:
                    return "stop-line" if w.stop_line else "done"
                if not w.alive:
                    say(f"tmux session {SESSION} ended without {DONE}")
                    return "session-ended"
                if at - w.last_growth >= w.idle_s:
                    say(f"idle: no new log byte for {w.idle_s // 60} min")
                    return "idle"
            if at - start >= cap_s:
                say(f"wall-clock cap of {cap_s / 3600:g} h reached")
                return "wall-cap"
            if at - beat >= BEAT_S:
                beat, quiet = at, int((at - w.last_growth) // 60)
                say(f"still watching: log {w.offset} bytes, last new byte {quiet} min ago")
            pause(POLL_S)
    except Interrupted as sig:
        if watch_modes35.stop_requested(_stop):
            say(f"{sig} received and STOP exists: ending the session now")
            return "interrupted"
        say(f"{sig} received: detaching, the chain runs on")
        return "detached"


def wait_for(pod: Pod, w: Watch, met: Callable[[], bool], limit: float, step: float) -> bool | None:
    """Poll until *met*: ``True``; ``False`` at the limit; ``None`` when SSH fails."""
    start = now()
    while not met():
        if now() - start >= limit:
            return False
        pause(step)
        if poll(pod, w) is None:
            return None
    return True


def pull(pod: Pod, folder: Path) -> str:
    """Step 7: copy the log and the outputs; return ok, hash-mismatch, pull-failed or none."""
    say(f"step 7: copy the chain log and the outputs into {folder}")
    pod.copy([pod.remote(LOG)], str(folder), LOG_COPY_S)
    which = pod.ssh(WHICH_CMD)
    if which is None or which.returncode != 0:
        return "pull-failed"
    kind, remote = which.stdout.decode("utf-8", "replace").strip(), TARBALL
    if kind == "none":
        say("!!! OUTPUTS MISSING: the pod holds no tarball and no output folder")
        return "none"
    if kind == "out":
        say(f"  the chain wrote no tarball: packing {OUT_PARENT}/{OUT_NAME} into {OWN_TARBALL}")
        if not pod.ok(PACK_CMD, timeout=1800):
            return "pull-failed"
        remote = OWN_TARBALL
    tgz, files = folder / Path(remote).name, [pod.remote(remote), pod.remote(f"{remote}.sha256")]
    if not any(pod.copy(files, str(folder), PULL_COPY_S) for _ in range(2)):  # one retry
        return "pull-failed"
    want = (folder / f"{tgz.name}.sha256").read_text(encoding="utf-8").split()[:1]
    if want == [found := sha256(tgz)]:
        say(f"  SHA-256 matches: {tgz.name} {found}")
        return "ok"
    # ssh checks every byte in transit, so a second copy cannot fix a mismatch.
    say(f"!!! HASH_MISMATCH: {tgz} is {found}; the pod recorded {' '.join(want)}. Report it.")
    return "hash-mismatch"


def end_session(
    pod: Pod, w: Watch, reason: str, folder: Path, stages: watch_stages35.StagePull, keep: bool
) -> tuple[str, str]:
    """Stop and pull outputs; return ``(outputs, stop)``. run() writes PULLED after checks."""
    stop_chain(pod, reason, session=SESSION, tarball=TARBALL, say=say, now=now, pause=pause)
    if reason == "stop-line" and w.alive and not w.done:
        say(f"STOP: line seen; waiting up to {SETTLE_S // 60} min for {DONE}")
        wait_for(pod, w, lambda: w.done or not w.alive, SETTLE_S, POLL_S)
    stages.pull_new()  # the last stage may have ended since the last poll
    outputs = pull(pod, folder)
    return outputs, "pending" if (w.done or keep) else "not-expected"


def dry_run(args: argparse.Namespace, plan: Plan, problems: list[str]) -> int:
    pod = Pod(args.ssh_host or "<publicIp>", args.ssh_port or "<port>", plan.key)
    say(f"DRY RUN: no ssh, scp or tmux call, no file written. Key {plan.key} is not read.")
    verb = "reuse (--resume or --attach: old files move aside)" if plan.reuse else "create"
    say(f"step 1: {verb} {plan.folder}")
    for line in [
        *watch_stages35.dry_lines(WORK, STAGE_OUT),
        *watch_modes35.dry_lines(plan.attach, plan.seed_from),
        *watch_offsite35.dry_lines(plan),
    ]:
        say(f"  {line}")
    say(f"step 2: build {plan.folder}/inputs/{INPUTS_TGZ} from {plan.root} ({plan.input_note}):")
    sizes = {r: (plan.root / r).stat().st_size for r in plan.rels if not unsafe(r, plan.root)}
    for rel in plan.rels:
        say(f"  {sizes.get(rel, 0):>12,}  {rel}")
    say(f"  {len(plan.rels)} files, {sum(sizes.values()) / 1e6:.1f} MB before compression")
    remote = [
        *([] if args.ssh_host else [f"2b GET {runpod_ssh35.API}{args.pod_id} for 22/tcp"]),
        f"3 {shlex.join(pod.ssh_base)} true (every {SSH_POLL_S} s, up to {SSH_WAIT_S // 60} min)",
        f"4 ssh 'mkdir -p {INPUTS}'; {shlex.join([*pod.scp_base, '<files>', pod.remote(INPUTS)])}"
        f" (the tarball, its .sha256 and the examples as {EXAMPLES}"
        + ("; --resume: only when the pod's copy fails its SHA-256 check)" if plan.resume else ")")
        + (f", and {plan.extra} as {plan.extra.name}" if plan.extra else ""),
        *(
            [f"4c scp {plan.local_stages_path()} {pod.remote(f'{STAGES_OVERRIDE}.tmp')}"]
            if plan.stages_local
            else []
        ),
        *watch_zai35.dry_lines(
            setup_cmds(plan, dict.fromkeys(plan.sent(), "<sha>"), "<sha>"), ZAI_ENV
        ),
        f"6 every {POLL_S} s: ssh {shlex.quote(poll_cmd(0))}; ends: see the runbook",
        f"7 ssh {shlex.quote(WHICH_CMD)}; on 'out': ssh {shlex.quote(PACK_CMD)}",
        f"7 scp {LOG} and the tarball with its .sha256; check; ssh 'printf <verdict> > {PULLED}'",
        (
            f"7b --no-stop: write 'keep' to {PULLED} and skip RunPod stop API (holds up to 120 min)"
            if plan.no_stop
            else f"7b clean end only: POST {runpod_ssh35.API}{args.pod_id}/action "
            f"{watch_podstop35.STOP_BODY}, then GET until {watch_podstop35.STOPPED} (3 min max)"
        ),
    ]
    if plan.attach:  # no inputs copy, no session.env, no launch
        remote = [x for x in remote if not x.startswith(("4 ", "5 "))]
    for step in remote:
        say(f"step {step}")
    for problem in problems:
        say(f"PROBLEM: {problem}")
    say(f"DRY RUN found {len(problems)} problem(s)")
    return EXIT["refused"] if problems else EXIT["done"]


def run(args: argparse.Namespace) -> int:
    """Steps 1 to 8; return the exit code."""
    start = now()
    if args.attach and not args.dry_run:
        _hold.append(ATTACH_HOLD)  # every way out before the attach works keeps the pod
    problems, plan = prepare(args)
    if args.dry_run:
        return dry_run(args, plan, problems)
    if problems:
        say("REFUSED: " + "; ".join(problems))
        return EXIT["refused"]
    for sig in _SIGNALS:
        signal.signal(sig, _interrupt)
    if plan.reuse:
        say(
            f"steps 1 and 2: --resume or --attach: reuse {plan.folder} and its inputs;"
            " move the old files aside"
        )
        for name in watch_stages35.aside(plan.folder):
            say(f"  moved aside: {name}")
    else:
        say(f"steps 1 and 2: create {plan.folder}; build the inputs tarball ({plan.input_note})")
        plan.folder.mkdir(parents=True)
    (plan.folder / "watcher.pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
    _stop[:] = [plan.folder / watch_modes35.STOP_FILE]
    _stop[0].unlink(missing_ok=True)  # a STOP file of an earlier session does not count
    (plan.folder / POD_ID_FILE).write_text(f"{args.pod_id}\n", encoding="utf-8")
    shas = build_inputs(plan, say)
    if not (found := runpod_ssh35.find(args, now=now, pause=pause, say=say)):
        return EXIT["no-address"]
    pod = Pod(*found, plan.key)
    if failed := setup(pod, plan, shas):
        return EXIT[failed]
    say(f"step 6: watching {LOG} every {POLL_S} s (cap {plan.wall_cap_h:g} h)")
    w, stages = Watch(), watch_stages35.StagePull(pod, WORK, plan.folder / "stage-out", say)
    reason = watch(pod, w, plan.wall_cap_h * 3600, start, stages)
    signal.pthread_sigmask(signal.SIG_BLOCK, _SIGNALS)  # no signal may cut the pull short
    if reason == "detached":  # a signal without STOP: leave the chain running
        return watch_modes35.detach(args, plan, stages, say, _hold, EXIT["detached"])
    outputs, stop = end_session(pod, w, reason, plan.folder, stages, plan.keep)
    say(stages.summary())
    marker = "not-written"
    if outputs != "ok":  # write negative PULLED before R2 checks so STOP_GRACE_MIN cannot expire
        marker = watch_stages35.write_pulled(pod, PULLED, outputs, say)
        _hold.append(
            f"the final outputs were not pulled ({outputs}): the pod may hold the only copy"
        )
    if hold := watch_offsite35.report(plan, plan.folder, say):
        _hold.append(hold)  # an object is not in R2: the pod may hold the only copy
    if lost := stages.unresolved():  # a stage tarball that only the pod holds (stores included)
        _hold.append(f"{', '.join(lost)} exist only on the pod, in {STAGE_OUT}, and were not "
                     "pulled. Do not delete the pod yet: copy them with scp, or run again with "
                     "--resume (same arguments) to retry the pull")  # fmt: skip
    if outputs == "ok":
        verdict = watch_stages35.pulled_verdict(outputs, hold, lost, no_stop=plan.no_stop)
        marker = watch_stages35.write_pulled(pod, PULLED, verdict, say)
    if plan.no_stop:
        stop = "skipped-no-stop"
        _hold.append(
            "--no-stop: pod kept running for next stage file (holds up to 120 min)"
            if marker == "written"
            else "--no-stop: keep marker not written; pod retention unconfirmed and may stop itself"
        )
    elif stop == "pending":  # every hold is known now: the Mac stops the pod after a clean end
        wait = lambda met, limit, step: wait_for(pod, w, met, limit, step)  # noqa: E731
        clean = reason == "done" and outputs == "ok" and not _hold
        stop = watch_podstop35.finish(
            args.pod_id, w, wait, clean=clean, keep=plan.keep, say=say, now=now, pause=pause
        )
    if w.stop_failed:
        code = EXIT["stop-failed"]
        say("!!! POD_STOP_FAILED: the pod did not stop itself and the GPU still bills.")
    elif w.kept:
        code = EXIT["kept"]
        say(f"{watch_stages35.KEPT} the pod still runs and bills. The watcher never deletes it.")
        _hold.append(KEEP_TEXT)
    else:
        code = EXIT[reason] if reason != "done" else EXIT["done" if outputs == "ok" else "pull"]
    if plan.no_stop and marker != "written" and code == EXIT["done"]:
        code = EXIT["ssh-lost"]
    if lost:
        code = EXIT["pull"] if code == EXIT["done"] else code
        say(f"!!! STAGE_NOT_PULLED: {', '.join(lost)}")
    result = f"RESULT end={reason} outputs={outputs} pulled-marker={marker} pod-stop={stop}"
    result += f" exit={code} folder={plan.folder}"
    (plan.folder / "watch-summary.txt").write_text(result + "\n", encoding="utf-8")
    print(result, flush=True)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    """Run the session watch; end with the DELETE_POD_NOW line (KEEP_POD when the pod is kept)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--pod-id", "--commit"):
        parser.add_argument(name, required=True)
    parser.add_argument("--ssh-host", help="pod public IP; default: ask RunPod (runpod_ssh35.py)")
    parser.add_argument("--ssh-port", type=int, help="public port of 22/tcp, with --ssh-host")
    parser.add_argument("--examples", required=True, type=Path, help="classifier examples JSON")
    parser.add_argument("--ssh-key", type=Path, default=Path("~/.ssh/runpod_omrs_measure"))
    parser.add_argument("--stages", default=STAGES, help="stages file in prefreeze/scripts/")
    parser.add_argument("--extra-input", type=Path, help=f"one more file for {INPUTS}")
    parser.add_argument("--repo-url", help="default: the origin URL of this checkout")
    parser.add_argument("--wall-cap-h", type=float, default=None)
    parser.add_argument("--include-legal", action="store_true", help="include Legal RAG Bench")
    parser.add_argument("--keep-pod-on-fail", action="store_true", help="the chain keeps the pod")
    parser.add_argument(
        "--resume", action="store_true", help="re-launch; skip stages done in stage-out"
    )
    watch_modes35.add_arguments(parser)
    parser.add_argument("--resume-from-commit", default="", help="with --resume: trust this commit")
    parser.add_argument("--dry-run", action="store_true", help="print every step, run nothing")
    _hold.clear()
    _stop.clear()
    try:
        code = run(parser.parse_args(argv))
    except SystemExit as error:
        if error.code == 0:
            raise
        code = EXIT["refused"]
    except (Interrupted, KeyboardInterrupt) as error:
        code = EXIT[watch_modes35.early_signal(error, _stop, _hold, say)]
    except Exception as error:  # noqa: BLE001 - the delete line must still come last
        say(f"INTERNAL ERROR: {type(error).__name__}: {error}")
        code = EXIT["internal"]
    pod_id = argv[argv.index("--pod-id") + 1] if "--pod-id" in argv[:-1] else "UNKNOWN"
    prefix = "[dry-run] a real run ends with: " if "--dry-run" in argv else ""
    if _hold:  # the pod holds work the Mac lacks, or the owner keeps it: no delete line
        print(f"KEEP_POD {pod_id}: " + "; ".join(_hold), flush=True)
        return code
    print(f"{prefix}DELETE_POD_NOW {pod_id}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
