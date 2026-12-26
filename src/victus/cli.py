"""VICTUS CLI — the client you will actually live in.

Headless by construction: if a feature works here, it works without Qt, which
means it is testable in CI and usable from the phone later. This is also the
fastest way to prove the Phase 1 acceptance criteria.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

from . import doctor as doctor_mod
from . import tasks as tasks_mod
from .canonical import canonical_json
from .events import Event, EventStore, open_db
from .executor import new_id, now
from .runtime import engage_kill, release_kill
from .service import VictusService


def db_path() -> str:
    return os.environ.get("VICTUS_DB_PATH", "./data/victus.db")


def connect() -> sqlite3.Connection:
    return open_db(db_path())


# ------------------------------------------------------------------- commands
def cmd_doctor(_: argparse.Namespace) -> int:
    checks = doctor_mod.run(db_path())
    print(doctor_mod.format_report(checks))
    return 0 if all(c.ok for c in checks) else 1


def cmd_echo(args: argparse.Namespace) -> int:
    """Append a task.created event. Proves the store round-trips."""
    store = EventStore(connect())
    task_id = new_id("task")
    ev = store.append(
        id=new_id("ev"),
        type="task.created",
        at=now(),
        actor="cli",
        task_id=task_id,
        payload={"instruction": args.instruction, "origin": "text"},
    )
    print(json.dumps({"task_id": task_id, "seq": ev.seq}, indent=2))
    return 0


def cmd_tasks(args: argparse.Namespace) -> int:
    store = EventStore(connect())
    if args.task_id:
        events = store.read(task_id=args.task_id)
        if not events:
            print(f"no such task: {args.task_id}", file=sys.stderr)
            return 1
        state = tasks_mod.fold(args.task_id, events)
        nxt = state.resume_point()
        print(
            json.dumps(
                {
                    "task_id": state.task_id,
                    "status": state.status.value,
                    "instruction": state.instruction,
                    "steps": [s.id for s in state.steps],
                    "completed": sorted(state.completed),
                    "awaiting_approval": sorted(state.awaiting),
                    "uncertain": [s.id for s in state.uncertain_steps()],
                    "next_step": nxt.id if nxt else None,
                    "error": state.error,
                },
                indent=2,
            )
        )
        return 0

    seen: dict[str, list[Event]] = {}
    for ev in store.read():
        if ev.task_id:
            seen.setdefault(ev.task_id, []).append(ev)
    rows = []
    for tid, evs in seen.items():
        st = tasks_mod.fold(tid, evs)
        rows.append(
            {
                "task_id": tid,
                "status": st.status.value,
                "instruction": st.instruction[:70],
                "events": st.events,
            }
        )
    print(json.dumps(rows, indent=2))
    return 0


def cmd_log(args: argparse.Namespace) -> int:
    """The debug inspector: replay any task event-by-event."""
    store = EventStore(connect())
    for ev in store.read(task_id=args.task_id):
        print(f"{ev.seq:>5}  {ev.at}  {ev.type:<20} {canonical_json(dict(ev.payload))}")
    return 0


def cmd_verify(_: argparse.Namespace) -> int:
    store = EventStore(connect())
    store.verify_chain()
    print(f"audit chain OK ({len(store)} events)")
    return 0


def cmd_kill(_: argparse.Namespace) -> int:
    """Kernel-level stop: a flag file the executor checks before every call."""
    engage_kill(db_path())
    print("global stop control ENGAGED — no capability will execute")
    return 0


def cmd_resume(_: argparse.Namespace) -> int:
    if release_kill(db_path()):
        print("stop control released")
    else:
        print("stop control was not engaged")
    return 0


def cmd_skills(_: argparse.Namespace) -> int:
    """Show the capability registry with effect classes — the real policy."""
    from .skills_demo import demo_registry

    print(f"{'capability':<28} {'effect':<13} {'channels'}")
    print("-" * 70)
    for cap in demo_registry():
        chans = ",".join(sorted(c.value for c in cap.channels))
        print(f"{cap.name:<28} {cap.effect.value:<13} {chans}")
    return 0


def cmd_credentials(args: argparse.Namespace) -> int:
    """Store a provider credential in the OS credential manager.

    Phase 0 ships the *interface* and refuses plaintext fallbacks. §"no secrets
    in files" is worthless if the fallback path is convenient, so there is no
    fallback path: on Windows this targets Credential Manager via keyring.
    """
    if args.action != "set":
        print("usage: victus credentials set <provider>", file=sys.stderr)
        return 2
    try:
        import keyring  # optional dependency
    except ImportError:
        print("keyring is not installed. Install with: uv pip install keyring", file=sys.stderr)
        return 1
    import getpass

    secret = getpass.getpass(f"{args.provider} credential (input hidden): ").strip()
    if not secret:
        print("empty credential, nothing stored", file=sys.stderr)
        return 1
    keyring.set_password(f"victus:{args.provider}:default", "api_key", secret)
    print(f"stored {args.provider} credential in the OS credential manager")
    return 0


# ---------------------------------------------------------------- dispatch


def cmd_plan(args: argparse.Namespace) -> int:
    svc = VictusService(
        db_path(), workspace_root=os.environ.get("VICTUS_WORKSPACE_ROOT") or os.getcwd()
    )
    out = svc.make_plan(args.instruction)
    print(json.dumps(out, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    svc = VictusService(
        db_path(), workspace_root=os.environ.get("VICTUS_WORKSPACE_ROOT") or os.getcwd()
    )
    out = svc.run_next(args.task_id)
    print(json.dumps(out, indent=2))
    return (
        0
        if out.get("ok") or out.get("needs_approval") or out.get("detail") == "no resumable step"
        else 1
    )


def cmd_approve(args: argparse.Namespace) -> int:
    svc = VictusService(
        db_path(), workspace_root=os.environ.get("VICTUS_WORKSPACE_ROOT") or os.getcwd()
    )
    out = svc.approve(args.task_id, args.step_id)
    print(json.dumps(out, indent=2))
    return 0 if out.get("ok") else 1


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    serve(host=args.host, port=args.port, db_path=db_path())
    return 0


# ---------------------------------------------------------------- dispatch
def cmd_memory(args: argparse.Namespace) -> int:
    """Local embeddings backfill / duplicate consolidation for memory."""
    from .service import VictusService

    svc = VictusService(
        db_path(), workspace_root=os.environ.get("VICTUS_WORKSPACE_ROOT") or os.getcwd()
    )
    out = svc.memory_backfill() if args.action == "backfill" else svc.memory_consolidate()
    print(out)
    return 0 if out.get("ok") else 1


def cmd_models_status(_args: argparse.Namespace) -> int:
    """Hybrid router: model routes, health, policy aur usage stats."""
    from .service import VictusService

    svc = VictusService(
        db_path(), workspace_root=os.environ.get("VICTUS_WORKSPACE_ROOT") or os.getcwd()
    )
    st = svc.models_status()
    pol = st["policy"]
    print("Victus model routes (hybrid router)")
    print(
        f"Policy: prefer={pol['prefer']} allow_cloud={pol['allow_cloud']} "
        f"vram_budget={pol['vram_budget_mb']}MB"
    )
    for r in st["routes"]:
        state = "ready" if r["usable"] else ("no-key" if not r["configured"] else "unavailable")
        bits = [f"- {r['name']} [{r['kind']}]", f"model={r['model']}", f"state={state}"]
        if r["size_mb"]:
            bits.append(f"size={r['size_mb']}MB")
        if r["vram_risk"]:
            bits.append("VRAM-RISK (budget se bada)")
        if r["detail"]:
            bits.append(f"({r['detail']})")
        print(" ".join(bits))
    print(f"Stats: {st['stats']}")
    print(
        "Koi route ready nahi hai to Victus rule-planner/local brain se chalega "
        "— model bilkul zaroori nahi."
    )
    return 0


def cmd_brain_setup(args: argparse.Namespace) -> int:
    """Ollama brain detect + install-plan + config. Ek command me brain setup."""
    from . import brain_setup

    model = args.model or brain_setup.DEFAULT_MODEL
    print("Victus Brain Setup (Ollama local brain)")
    det = brain_setup.detect_ollama()
    if det["reachable"]:
        print(f"Ollama RUNNING hai: {det['url']}")
        print(f"Installed models: {', '.join(det['models']) if det['models'] else '(koi nahi)'}")
        cfg_path = os.path.join(os.path.dirname(os.path.abspath(db_path())), "brain_config.json")
        brain_setup.write_brain_config(cfg_path, model=model)
        print(f"Brain config likh diya: {cfg_path} (model={model})")
        if not any(m == model or m.startswith(model) for m in det["models"]):
            if args.pull:
                print(f"{model} pull kar raha hoon — pehli baar GBs lagega, rukna mat...")
                try:
                    brain_setup.pull_model(model)
                    print("Model pull ho gaya.")
                except Exception as e:
                    print(f"Pull fail: {e}")
                    print(f"Manual chalao: ollama pull {model}")
                    return 1
            else:
                print(f"Model '{model}' abhi installed nahi hai. Pull karne ke liye:")
                print(f"  ollama pull {model}        (ya: victus brain-setup --pull)")
                return 0
        print(
            "Sab ready hai. Victus start karo: victus serve  ->  http://127.0.0.1:8787 (Brain Test dabao)"
        )
        return 0
    plan = brain_setup.install_plan(model=model)
    print(f"Ollama NAHI mila is system par ({det['url']} unreachable: {det['error']})")
    print("Install steps:")
    for c in plan["install_commands"]:
        print(f"  {c}")
    print(f"Phir model pull karo: {plan['pull_command']}")
    print(f"Setup: {plan['start_command']}")
    print("Install ke baad ye command dobara chalao — brain config auto likh dega:")
    print("  victus brain-setup")
    print(r"(Ya poora setup ek saath: Windows '.\install.ps1' / Linux-macOS './install.sh')")
    return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="victus", description="VICTUS Core CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="diagnose the local installation").set_defaults(func=cmd_doctor)

    pe = sub.add_parser("echo", help="append a task.created event")
    pe.add_argument("instruction")
    pe.set_defaults(func=cmd_echo)

    pplan = sub.add_parser("plan", help="create a task + demo plan")
    pplan.add_argument("instruction")
    pplan.set_defaults(func=cmd_plan)

    prun = sub.add_parser("run", help="run next resumable step for a task")
    prun.add_argument("task_id")
    prun.set_defaults(func=cmd_run)

    pap = sub.add_parser("approve", help="approve pending step and execute it")
    pap.add_argument("task_id")
    pap.add_argument("step_id")
    pap.set_defaults(func=cmd_approve)

    pt = sub.add_parser("tasks", help="list tasks or show one")
    pt.add_argument("task_id", nargs="?")
    pt.set_defaults(func=cmd_tasks)

    pl = sub.add_parser("log", help="replay a task's events (debug inspector)")
    pl.add_argument("task_id")
    pl.set_defaults(func=cmd_log)

    sub.add_parser("verify", help="verify the audit hash chain").set_defaults(func=cmd_verify)
    sub.add_parser("kill", help="engage global stop control").set_defaults(func=cmd_kill)
    sub.add_parser("resume", help="release global stop control").set_defaults(func=cmd_resume)
    sub.add_parser("skills", help="list capability registry").set_defaults(func=cmd_skills)

    pc = sub.add_parser("credentials", help="manage provider credentials")
    pc.add_argument("action", choices=["set"])
    pc.add_argument("provider")
    pc.set_defaults(func=cmd_credentials)

    ps = sub.add_parser("serve", help="start local HTTP server for checking")
    ps.add_argument(
        "--host",
        default="127.0.0.1",
        help="bind address (default loopback; non-loopback bind requires VICTUS_API_TOKEN)",
    )
    ps.add_argument("--port", type=int, default=8787)
    ps.set_defaults(func=cmd_serve)
    pm = sub.add_parser("models", help="model routes / hybrid router status")
    pm.add_argument("action", choices=["status"])
    pm.set_defaults(func=cmd_models_status)
    pmem = sub.add_parser("memory", help="memory embeddings backfill / consolidation")
    pmem.add_argument("action", choices=["backfill", "consolidate"])
    pmem.set_defaults(func=cmd_memory)
    pb = sub.add_parser("brain-setup", help="detect/setup local Ollama brain (model + config)")
    pb.add_argument("--model", default=None, help="model name (default qwen3:8b)")
    pb.add_argument(
        "--pull", action="store_true", help="agar Ollama chalta hai aur model nahi hai to pull karo"
    )
    pb.set_defaults(func=cmd_brain_setup)

    args = p.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        p.print_help()
        return 2
    return int(func(args))


if __name__ == "__main__":
    raise SystemExit(main())
