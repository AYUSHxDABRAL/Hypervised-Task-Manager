#!/usr/bin/env python3
"""
agent_vm.py (fixed)

VM-side agent for Hypervised Smart Task Scheduler (controller).

This version fixes the 'nonlocal' bug by using 'global' for module-level state
and includes robust control/message handling, metrics, heartbeats, and task execution.
"""
import argparse
import threading
import time
import requests
import platform
import socket
import shutil
import subprocess
import json
import sys
from typing import Optional

# optional, used for metrics
try:
    import psutil
except Exception:
    psutil = None

# ---------------- Globals ----------------
LOCK = threading.Lock()
CURRENT_PROC: Optional[subprocess.Popen] = None
CURRENT_TASK_ID: Optional[str] = None
PREEMPTED = False
STOP_AGENT = False

# ---------------- Helpers ----------------
def now():
    return int(time.time())

def safe_print(*args, **kwargs):
    print(*args, **kwargs)
    sys.stdout.flush()

def get_metrics():
    """Return cpu_percent, ram_percent, disk_bytes, net_bytes"""
    if not psutil:
        return 0.0, 0.0, 0.0, 0.0
    try:
        cpu = psutil.cpu_percent(interval=0.3)
        ram = psutil.virtual_memory().percent
        dio = psutil.disk_io_counters()
        disk = float(getattr(dio, "read_bytes", 0) + getattr(dio, "write_bytes", 0))
        nio = psutil.net_io_counters()
        net = float(getattr(nio, "bytes_sent", 0) + getattr(nio, "bytes_recv", 0))
        return cpu, ram, disk, net
    except Exception:
        return 0.0, 0.0, 0.0, 0.0

def run_subprocess(cmd: str, args: list, preempt_grace: float):
    """
    Run the command (cmd + args) and return (ok:bool, output:str).
    Preemption is handled by preempt_current() that will set PREEMPTED and terminate the process.
    """
    global CURRENT_PROC, PREEMPTED
    exe = shutil.which(cmd) or cmd
    popen_cmd = [exe] + list(args or [])
    try:
        with LOCK:
            CURRENT_PROC = subprocess.Popen(popen_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        out_lines = []
        while True:
            with LOCK:
                proc = CURRENT_PROC
            if not proc:
                break
            # Read one line without blocking too long
            try:
                line = proc.stdout.readline()
            except Exception:
                line = None
            if line:
                out_lines.append(line)
            # finished?
            if proc.poll() is not None:
                # read any remaining output
                try:
                    rem = proc.stdout.read()
                    if rem:
                        out_lines.append(rem)
                except Exception:
                    pass
                break
            # handle preemption
            if PREEMPTED:
                safe_print("[agent] Preempt requested: terminating process...")
                try:
                    proc.terminate()
                except Exception:
                    pass
                deadline = time.time() + preempt_grace
                while time.time() < deadline and proc.poll() is None:
                    time.sleep(0.05)
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                break
            time.sleep(0.05)

        code = proc.returncode if proc else 1
        output = "".join(out_lines) if out_lines else ""
        ok = (code == 0) and (not PREEMPTED)
        return ok, output
    except Exception as e:
        safe_print("[agent] run_subprocess exception:", e)
        return False, f"agent error: {e}"
    finally:
        with LOCK:
            CURRENT_PROC = None

def preempt_current(process_kill_grace=1.5):
    """Terminate or kill CURRENT_PROC; set PREEMPTED flag."""
    global CURRENT_PROC, PREEMPTED
    with LOCK:
        p = CURRENT_PROC
    if not p:
        return
    PREEMPTED = True
    try:
        safe_print("[agent] preempt_current: terminate()")
        p.terminate()
        deadline = time.time() + process_kill_grace
        while p.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        if p.poll() is None:
            safe_print("[agent] preempt_current: kill()")
            p.kill()
    except Exception:
        pass
    PREEMPTED = True

def kill_current():
    """Hard kill current process."""
    global CURRENT_PROC, PREEMPTED
    with LOCK:
        p = CURRENT_PROC
    if not p:
        return
    PREEMPTED = True
    try:
        p.kill()
    except Exception:
        pass
    PREEMPTED = True

# ---------------- Agent main ----------------
def agent_main(controller_url: str, name: str, interval:int = 3, preempt_grace: float = 1.5):
    """
    controller_url: http://host:8000
    """
    global CURRENT_TASK_ID, PREEMPTED, STOP_AGENT
    controller = controller_url.rstrip("/")
    session = requests.Session()

    # Register
    safe_print(f"[agent] registering to {controller} as '{name}' ...")
    try:
        r = session.post(f"{controller}/api/v1/agents/register", json={"name": name}, timeout=8)
        r.raise_for_status()
        reg = r.json()
        AGENT_ID = reg["agent_id"]
        TOKEN = reg["token"]
        safe_print(f"[agent] registered: id={AGENT_ID} name={name}")
    except Exception as e:
        safe_print("[agent] registration failed:", e)
        return

    # heartbeat thread
    def heartbeat_loop():
        backoff = 1
        while not STOP_AGENT:
            try:
                session.post(f"{controller}/api/v1/agents/heartbeat", json={"agent_id": AGENT_ID, "token": TOKEN}, timeout=5)
                backoff = 1
            except Exception:
                safe_print("[agent] heartbeat failed, backing off", backoff)
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
            time.sleep(interval)

    # metrics thread
    def metrics_loop():
        backoff = 1
        while not STOP_AGENT:
            try:
                cpu, ram, disk, net = get_metrics()
                session.post(f"{controller}/api/v1/agents/metrics", json={
                    "agent_id": AGENT_ID, "token": TOKEN,
                    "cpu": cpu, "ram": ram, "disk": disk, "net": net
                }, timeout=5)
                backoff = 1
            except Exception:
                safe_print("[agent] metrics post failed (will retry)")
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
            time.sleep(interval)

    # control loop (poll)
    def control_loop():
        global CURRENT_TASK_ID, PREEMPTED
        backoff = 1
        while not STOP_AGENT:
            try:
                r = session.get(f"{controller}/api/v1/agents/{AGENT_ID}/control", params={"token": TOKEN}, timeout=15)
                if r.status_code == 200:
                    msg = r.json() or {}
                    mtype = msg.get("type")
                    if mtype == "PREEMPT":
                        tid = msg.get("task_id")
                        safe_print(f"[agent] PREEMPT received for task {tid}")
                        preempt_current(preempt_grace)
                        try:
                            session.post(f"{controller}/api/v1/agents/{AGENT_ID}/report", json={
                                "token": TOKEN, "task_id": tid, "status": "preempted", "output": "preempted by controller"
                            }, timeout=8)
                        except Exception:
                            pass
                    elif mtype == "KILL":
                        tid = msg.get("task_id")
                        safe_print(f"[agent] KILL received for task {tid}")
                        kill_current()
                        try:
                            session.post(f"{controller}/api/v1/agents/{AGENT_ID}/report", json={
                                "token": TOKEN, "task_id": tid, "status": "killed", "output": "killed by controller"
                            }, timeout=8)
                        except Exception:
                            pass
                    elif mtype == "MIGRATE":
                        tid = msg.get("task_id")
                        safe_print(f"[agent] MIGRATE received for task {tid}")
                        preempt_current(preempt_grace)
                        try:
                            session.post(f"{controller}/api/v1/agents/{AGENT_ID}/report", json={
                                "token": TOKEN, "task_id": tid, "status": "migrated", "output": "migrated by controller"
                            }, timeout=8)
                        except Exception:
                            pass
                backoff = 1
            except Exception:
                # network hiccup; back off
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
            time.sleep(0.2)

    # start background threads
    t_hb = threading.Thread(target=heartbeat_loop, daemon=True, name="hb")
    t_metrics = threading.Thread(target=metrics_loop, daemon=True, name="metrics")
    t_control = threading.Thread(target=control_loop, daemon=True, name="control")
    t_hb.start(); t_metrics.start(); t_control.start()

    # Task loop: poll for next-task and execute
    try:
        while True:
            try:
                r = session.get(f"{controller}/api/v1/agents/{AGENT_ID}/next-task", params={"token": TOKEN}, timeout=12)
                nxt = r.json() if r.status_code == 200 else {}
            except Exception:
                safe_print("[agent] next-task poll error, retrying")
                time.sleep(2)
                continue

            tid = nxt.get("task_id")
            if not tid:
                time.sleep(1)
                continue

            cmd = nxt.get("command", "")
            args = nxt.get("args", []) or []
            safe_print(f"[agent] received task {tid}: {cmd} {args}")

            PREEMPTED = False
            CURRENT_TASK_ID = tid

            ok, output = run_subprocess(cmd, args, preempt_grace=preempt_grace)

            if PREEMPTED:
                # preemption already reported by control loop; clear and continue
                CURRENT_TASK_ID = None
                PREEMPTED = False
                continue

            status = "completed" if ok else "failed"
            try:
                session.post(f"{controller}/api/v1/agents/{AGENT_ID}/report", json={
                    "token": TOKEN, "task_id": tid, "status": status, "output": output
                }, timeout=12)
            except Exception as e:
                safe_print("[agent] report failed:", e)

            CURRENT_TASK_ID = None
            time.sleep(0.2)
    except KeyboardInterrupt:
        safe_print("[agent] keyboard interrupt, exiting")
    except Exception as e:
        safe_print("[agent] fatal error:", e)
    finally:
        STOP_AGENT = True
        safe_print("[agent] stopped")

# ---------------- CLI / Entrypoint ----------------
def parse_args():
    p = argparse.ArgumentParser(description="VM Agent for Hypervised scheduler")
    p.add_argument("--controller", default="http://127.0.0.1:8000", help="Controller base URL")
    p.add_argument("--name", default=None, help="Agent name (defaults to hostname)")
    p.add_argument("--interval", type=int, default=3, help="Seconds between heartbeat/metrics")
    p.add_argument("--preempt-grace", type=float, default=1.5, help="Seconds to wait for graceful termination on preempt")
    return p.parse_args()

if __name__ == "__main__":
    args = parse_args()
    agent_name = args.name or platform.node() or f"vm-{socket.gethostname()}"
    safe_print(f"[agent] starting: name={agent_name} controller={args.controller}")
    agent_main(controller_url=args.controller, name=agent_name, interval=args.interval, preempt_grace=args.preempt_grace)
