"""Command line interface.

    nightcourt init          write a starter config
    nightcourt doctor        what is installed, what is blocked, and why
    nightcourt start         create a job and run it
    nightcourt resume ID     continue a stopped or killed job
    nightcourt status [ID]   state, queue, classifications, patches
    nightcourt stop ID       ask a running job to stop at the next item boundary
    nightcourt report ID     (re)generate the markdown report
    nightcourt export-log ID write a plain timestamped run log
    nightcourt list          recent jobs
    nightcourt fixture-init  materialise the labelled demo fixture as a git repo
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

from .config import Config, load_config, write_default_config
from .controller import Controller
from .report import build_report, export_run_log
from .store import Store

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE_SRC = os.path.join(REPO_ROOT, "fixtures", "flaky_demo")


def _store(config: Config) -> Store:
    return Store(os.path.join(config.state_dir, "state.sqlite3"))


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True, default=str))


def cmd_init(args) -> int:
    path = write_default_config(args.config, repo_path=args.repo, force=args.force)
    print(f"wrote {path}")
    return 0


def cmd_fixture_init(args) -> int:
    config = load_config(args.config)
    target = os.path.abspath(args.target or os.path.join(config.state_dir, "demo-repo"))
    if os.path.exists(target) and os.listdir(target) and not args.force:
        print(f"{target} already exists (pass --force to replace)", file=sys.stderr)
        return 1
    if os.path.exists(target) and args.force:
        shutil.rmtree(target)
    elif os.path.exists(target) and not os.listdir(target):
        # An empty leftover directory (an interrupted copy) is replaced, not an error.
        os.rmdir(target)
    shutil.copytree(FIXTURE_SRC, target)
    for cmd in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "add", "-A"],
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
         "commit", "-q", "-m", "Fixture: Python repo with three known-bad tests"],
    ):
        proc = subprocess.run(cmd, cwd=target, capture_output=True, text=True)
        if proc.returncode != 0:
            print(proc.stderr or proc.stdout, file=sys.stderr)
            return 1
    print(target)
    return 0


def cmd_doctor(args) -> int:
    config = load_config(args.config)
    controller = Controller(config)
    report = controller.doctor()
    if args.json:
        _print(report)
        return 0
    print(f"config: {report['config']['path'] or '(defaults)'}")
    for problem in report["config"]["problems"]:
        print(f"  PROBLEM: {problem}")
    repo = report["repo"]
    print(f"repo: {repo['path']} (git={repo['is_git']}, test_files={repo['test_files']}, "
          f"commit={str(repo['base_commit'])[:12]})")
    for problem in repo["problems"]:
        print(f"  PROBLEM: {problem}")
    runner = report["runner"]
    print(f"runner: {runner['runner']} {runner['command']} "
          f"(executable={runner['command_executable']}, python={runner['python']})")
    print("adapters:")
    for name, status in report["adapters"].items():
        print(f"  {name}: {status['mode']} - {status['detail']}")
    return 0


def cmd_start(args) -> int:
    config = load_config(args.config, overrides={
        "max_duration_s": args.max_duration,
        "duty_cycle_s": args.duty_cycle,
    })
    controller = Controller(config)
    job = controller.start(note=args.note or "")
    print(f"job {job['id']} created; worktree {job['worktree_path']}", file=sys.stderr)
    if args.no_run:
        _print(controller.status(job["id"]))
        return 0
    status = controller.run(job["id"])
    if args.json:
        _print(status)
    else:
        _print_summary(status)
    ret = 0 if status["job"]["status"] in ("completed", "stopped") else 1

    # --fail-on implementation
    if args.fail_on and status["job"]["status"] in ("completed", "stopped"):
        store = _store(config)
        job_id = job["id"]
        fail_on_real_bug = fail_on_patch = False
        if args.fail_on in ("real_bug", "either"):
            if any(cls.get("label") == "real_bug" for cls in store.classifications(job_id)):
                fail_on_real_bug = True
        if args.fail_on in ("unverified_patch", "either"):
            if any(patch.get("status") != "verified" for patch in store.patches(job_id)):
                fail_on_patch = True
        if (args.fail_on == "real_bug" and fail_on_real_bug) or \
           (args.fail_on == "unverified_patch" and fail_on_patch) or \
           (args.fail_on == "either" and (fail_on_real_bug or fail_on_patch)):
            sys.exit(3)
    return ret


def cmd_resume(args) -> int:
    config = load_config(args.config, overrides={"max_duration_s": args.max_duration})
    controller = Controller(config)
    status = controller.resume(args.job_id)
    if args.json:
        _print(status)
    else:
        _print_summary(status)
    return 0


def cmd_status(args) -> int:
    config = load_config(args.config)
    controller = Controller(config)
    job_id = args.job_id or (controller.store.latest_job() or {}).get("id")
    if not job_id:
        print("no jobs recorded", file=sys.stderr)
        return 1
    status = controller.status(job_id)
    _print(status)
    return 0


def cmd_stop(args) -> int:
    config = load_config(args.config)
    controller = Controller(config)
    _print(controller.stop(args.job_id))
    return 0


def cmd_report(args) -> int:
    config = load_config(args.config)
    store = _store(config)
    summary = build_report(store, args.job_id, config.report_dir)
    _print(summary)
    return 0


def cmd_export_log(args) -> int:
    config = load_config(args.config)
    store = _store(config)
    result = export_run_log(store, args.job_id, args.out, append=args.append,
                            since_id=args.since_id)
    print(json.dumps(result, sort_keys=True))
    return 0


def cmd_list(args) -> int:
    config = load_config(args.config)
    store = _store(config)
    for job in store.list_jobs(limit=args.limit):
        print(f"{job['id']}  {job['status']:<10} {job['phase']:<7} "
              f"{job['created_at']}  {os.path.basename(job['repo_path'])}")
    return 0


def _print_summary(status: dict) -> None:
    job = status["job"]
    print(f"job: {job['id']}  status={job['status']}  phase={job['phase']}")
    print(f"active: {job['active_seconds']}s of {job['max_duration_s']}s, "
          f"runs={status['runs']}")
    for cls in status["classifications"]:
        print(f"  {cls['test_id']}: {cls['label']} ({cls['confidence']:.2f})")
    for patch in status["patches"]:
        print(f"  patch {patch['test_id']}: {patch['strategy']} -> {patch['status']}")
    print(f"log: {status['log_file']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nightcourt", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=None, help="path to nightcourt.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="write a starter config")
    p.add_argument("--repo", default=".")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("fixture-init", help="materialise the demo fixture as a git repo")
    p.add_argument("--target", default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_fixture_init)

    p = sub.add_parser("doctor", help="report environment and adapter status")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("start", help="create a job and run it")
    p.add_argument("--max-duration", type=int, default=None, help="active-seconds budget")
    p.add_argument("--duty-cycle", type=float, default=None, help="seconds to idle between items")
    p.add_argument("--note", default=None)
    p.add_argument("--no-run", action="store_true", help="create the job without running it")
    p.add_argument("--json", action="store_true")
    p.add_argument("--fail-on", choices=["real_bug", "unverified_patch", "either"], default=None,
                  help="(exit 3 if any: real_bug classification, unverified patch, or either)")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("resume", help="continue a stopped or killed job")
    p.add_argument("job_id")
    p.add_argument("--max-duration", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_resume)

    p = sub.add_parser("status", help="show job state")
    p.add_argument("job_id", nargs="?")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("stop", help="request a graceful stop")
    p.add_argument("job_id")
    p.set_defaults(func=cmd_stop)

    p = sub.add_parser("report", help="generate the markdown report")
    p.add_argument("job_id")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("export-log", help="write a plain timestamped run log")
    p.add_argument("job_id")
    p.add_argument("--out", default="runs/night-shift.log")
    p.add_argument("--append", action="store_true")
    p.add_argument("--since-id", type=int, default=0)
    p.set_defaults(func=cmd_export_log)

    p = sub.add_parser("list", help="recent jobs")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except (ValueError, RuntimeError, KeyError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
