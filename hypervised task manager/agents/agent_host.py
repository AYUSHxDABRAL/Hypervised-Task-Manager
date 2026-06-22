#!/usr/bin/env python3
"""
Host-side agent (optional).
Works EXACTLY like agent_vm.py but marks itself as HOST type.
"""

import argparse, requests, subprocess, time, platform, shutil, threading, psutil

CURRENT_PROC = None
CURRENT_TASK_ID = None
PREEMPTED = False
LOCK = threading.Lock()


def get_metrics():
    try:
        cpu = psutil.cpu_percent(interval=0.3)
        ram = psutil.virtual_memory().percent
        disk = psutil.disk_io_counters().read_bytes + psutil.disk_io_counters().write_bytes
        net = psutil.net_io_counters().bytes_sent + psutil.net_io_counters().bytes_recv
        return cpu, ram, disk, net
    except:
        return 0, 0, 0, 0


def run_cmd(command, args):
    global CURRENT_PROC, PREEMPTED

    exe = shutil.which(command) or command
    try:
        with LOCK:
            CURRENT_PROC = subprocess.Popen(
                [exe] + args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True
            )
        out, _ = CURRENT_PROC.communicate()
        return (CURRENT_PROC.returncode == 0), out
    except Exception as e:
        return False, f"Error: {e}"
    finally:
        with LOCK:
            CURRENT_PROC = None


def preempt():
    global CURRENT_PROC, PREEMPTED
    with LOCK:
        proc = CURRENT_PROC

    if not proc:
        return

    PREEMPTED = True
    try:
        proc.terminate()
        time.sleep(1)
        if proc.poll() is None:
            proc.kill()
    except:
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", default="http://127.0.0.1:8000")
    parser.add_argument("--name", default="host-agent")
    parser.add_argument("--interval", type=int, default=2)
    args = parser.parse_args()

    controller = args.controller.rstrip("/")
    name = args.name or platform.node()

    print(f"[HOST-AGENT] Connecting to {controller}")

    session = requests.Session()

    # register host agent
    r = session.post(f"{controller}/api/v1/agents/register",
                     json={"name": name, "type": "host"},
                     timeout=10)
    info = r.json()
    AGENT_ID = info["agent_id"]
    TOKEN = info["token"]

    print(f"[HOST-AGENT] Registered id={AGENT_ID}")

    # background loops
    def heartbeat():
        while True:
            try:
                session.post(f"{controller}/api/v1/agents/heartbeat",
                             json={"agent_id": AGENT_ID, "token": TOKEN}, timeout=4)
            except:
                pass
            time.sleep(args.interval)

    def metrics():
        while True:
            cpu, ram, disk, net = get_metrics()
            try:
                session.post(f"{controller}/api/v1/agents/metrics",
                             json={
                                 "agent_id": AGENT_ID,
                                 "token": TOKEN,
                                 "cpu": cpu,
                                 "ram": ram,
                                 "disk": disk,
                                 "net": net
                             }, timeout=5)
            except:
                pass
            time.sleep(args.interval)

    def control():
        global PREEMPTED, CURRENT_TASK_ID
        while True:
            try:
                r = session.get(f"{controller}/api/v1/agents/{AGENT_ID}/control",
                                params={"token": TOKEN}, timeout=10)
                msg = r.json()

                if msg.get("type") == "PREEMPT":
                    tid = msg.get("task_id")
                    if tid == CURRENT_TASK_ID:
                        preempt()
                        session.post(
                            f"{controller}/api/v1/agents/{AGENT_ID}/report",
                            json={
                                "token": TOKEN,
                                "task_id": tid,
                                "status": "preempted",
                                "output": "Host preempted task",
                            }
                        )

            except:
                time.sleep(1)

    threading.Thread(target=heartbeat, daemon=True).start()
    threading.Thread(target=metrics, daemon=True).start()
    threading.Thread(target=control, daemon=True).start()

    # task loop
    global CURRENT_TASK_ID, PREEMPTED

    while True:
        try:
            r = session.get(f"{controller}/api/v1/agents/{AGENT_ID}/next-task",
                            params={"token": TOKEN}, timeout=12)
            info = r.json()
            tid = info.get("task_id")
            if not tid:
                time.sleep(1)
                continue

            cmd = info.get("command")
            args_list = info.get("args", [])

            PREEMPTED = False
            CURRENT_TASK_ID = tid

            ok, output = run_cmd(cmd, args_list)
            if PREEMPTED:
                CURRENT_TASK_ID = None
                continue

            session.post(f"{controller}/api/v1/agents/{AGENT_ID}/report",
                         json={
                             "token": TOKEN,
                             "task_id": tid,
                             "status": "completed" if ok else "failed",
                             "output": output
                         })

            CURRENT_TASK_ID = None

        except Exception:
            time.sleep(2)


if __name__ == "__main__":
    main()
