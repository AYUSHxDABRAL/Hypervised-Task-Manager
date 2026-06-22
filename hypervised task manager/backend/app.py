# backend/app.py
"""
Advanced controller for Hypervised Smart Task Scheduler.

Features:
- Serves frontend static files from ../frontend
- Agent registration, heartbeat, metrics
- Task queue: create tasks, list tasks, assign tasks to agents
- Scheduling: Round-Robin, Priority, Random (configurable)
- Preemption: controller can send PREEMPT command to agent to stop a running task
- Migration: controller can request agent to stop and reassign a task (simple)
- Deadlock detection: simple wait-for graph, auto-detect cycles and resolve by preempting lowest-priority task
- Settings API and simple analytics endpoints
- In-memory stores (AGENTS, TASKS). Add persistence if desired.

This file aims to provide a complete controller for your frontend UIs.
"""
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import time, threading, secrets, os, random, uuid, copy, logging

# ----- Configuration -----
FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../frontend"))
HOST = "0.0.0.0"
PORT = 8000
SCHEDULER_INTERVAL = 1.0    # seconds
DETECTOR_INTERVAL = 5.0     # seconds
DEFAULT_REFRESH = 5         # ui refresh default (can be changed via settings)

# ----- App -----
app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="/")
CORS(app)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ----- Threading lock -----
LOCK = threading.RLock()

# ----- In-memory data -----
AGENTS = {}   # agent_id -> {agent_id, name, ip, token, last_seen, metrics, status, current_task_id, stats}
TASKS = {}    # task_id -> {task_id, name, command, args, vm_id (target), status, priority, created, start_time, end_time, output, assigned_agent}
CONTROL_MESSAGES = {}  # agent_id -> latest control message (type, payload)
# Simple struct for scheduling state
SCHED_STATE = {
    "rr_index": 0,  # for Round Robin
}

# ----- System settings (editable via API) -----
SETTINGS = {
    "max_vms": 50,
    "refresh_rate": DEFAULT_REFRESH,
    "alert_threshold": 80,   # percent
    "scheduling": {
        "algorithm": "Round Robin",   # "Round Robin", "Priority", "Random"
        "time_quantum_ms": 1000,      # used for RR-like time-slicing (informational)
    },
    "runtime": {
        "preemption_enabled": True,
        "migration_enabled": True
    },
    "deadlock": {
        "automatic_detection": True,
        "automatic_resolution": False,
        "detection_interval": DETECTOR_INTERVAL
    }
}

# ----- Utilities -----
def now_ts():
    return int(time.time())

def gen_id(prefix="t"):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"

def agent_summary(a):
    return {
        "agent_id": a["agent_id"],
        "name": a["name"],
        "ip": a.get("ip"),
        "last_seen": a.get("last_seen"),
        "metrics": a.get("metrics", {}),
        "status": a.get("status", "idle"),
        "current_task": a.get("current_task_id")
    }

# ----- Serve frontend -----
@app.route("/")
def root():
    # default to dashboard
    return send_from_directory(FRONTEND_DIR, "dashboard.html")

@app.route("/<path:fn>")
def serve_fn(fn):
    full = os.path.join(FRONTEND_DIR, fn)
    if os.path.exists(full):
        return send_from_directory(FRONTEND_DIR, fn)
    return "Not found", 404

# ----- Agent APIs -----
@app.route("/api/v1/agents/register", methods=["POST"])
def api_agent_register():
    body = request.get_json(force=True) or {}
    name = body.get("name", f"agent-{secrets.token_hex(3)}")
    agent_type = body.get("type", "vm")
    agent_id = secrets.token_hex(6)
    token = secrets.token_hex(12)
    ip = request.remote_addr
    with LOCK:
        AGENTS[agent_id] = {
            "agent_id": agent_id,
            "name": name,
            "type": agent_type,
            "ip": ip,
            "token": token,
            "last_seen": now_ts(),
            "metrics": {},
            "status": "idle",
            "current_task_id": None,
            "stats": {"completed":0, "failed":0}
        }
    logging.info("Registered agent %s (%s) from %s", name, agent_id, ip)
    return jsonify({"agent_id": agent_id, "token": token, "name": name})

@app.route("/api/v1/agents/heartbeat", methods=["POST"])
def api_agent_heartbeat():
    body = request.get_json(force=True) or {}
    aid = body.get("agent_id")
    token = body.get("token")
    with LOCK:
        a = AGENTS.get(aid)
        if not a or a.get("token") != token:
            return jsonify({"error":"invalid agent"}), 403
        a["last_seen"] = now_ts()
    return jsonify({"status":"ok"})

@app.route("/api/v1/agents/metrics", methods=["POST"])
def api_agent_metrics():
    body = request.get_json(force=True) or {}
    aid = body.get("agent_id")
    token = body.get("token")
    with LOCK:
        a = AGENTS.get(aid)
        if not a or a.get("token") != token:
            return jsonify({"error":"invalid agent"}), 403
        # accept metrics
        try:
            cpu = float(body.get("cpu", 0.0))
            ram = float(body.get("ram", 0.0))
            disk = float(body.get("disk", 0.0))
            net = float(body.get("net", 0.0))
        except Exception:
            cpu=ram=disk=net=0.0
        a["metrics"] = {"cpu": cpu, "ram": ram, "disk": disk, "net": net, "last_seen": now_ts()}
    return jsonify({"status":"ok"})

@app.route("/api/v1/agents/<agent_id>/control", methods=["GET","POST"])
def api_agent_control(agent_id):
    # GET: agent polls for control messages, expects token param
    # POST: UI/controller can post control messages (for admin)
    if request.method == "GET":
        token = request.args.get("token") or request.get_json(force=False) and request.get_json().get("token")
        with LOCK:
            a = AGENTS.get(agent_id)
            if not a or a.get("token") != token:
                return jsonify({"error":"invalid agent"}), 403
            # return and clear control message for this agent
            msg = CONTROL_MESSAGES.pop(agent_id, {"type":"NONE"})
            return jsonify(msg)
    else:
        body = request.get_json(force=True) or {}
        with LOCK:
            CONTROL_MESSAGES[agent_id] = body
        return jsonify({"status":"ok"})

# Agent asks for next task
@app.route("/api/v1/agents/<agent_id>/next-task", methods=["GET"])
def api_agent_next_task(agent_id):
    token = request.args.get("token")
    with LOCK:
        a = AGENTS.get(agent_id)
        if not a or a.get("token") != token:
            return jsonify({}), 403
        # find a pending task assigned to this agent or assigned to no-one and schedulers should assign
        # To simplify: tasks with assigned_agent == agent_id and status == "pending"
        for t in TASKS.values():
            if t.get("assigned_agent") == agent_id and t.get("status") == "pending":
                # mark running now
                t["status"] = "running"
                t["start_time"] = now_ts()
                a["status"] = "running"
                a["current_task_id"] = t["task_id"]
                logging.info("Dispatching task %s -> agent %s", t["task_id"], agent_id)
                return jsonify({
                    "task_id": t["task_id"],
                    "command": t.get("command"),
                    "args": t.get("args", []),
                    "meta": {"priority": t.get("priority", "low")}
                })
    return jsonify({})  # no task

# Agent reports task result
@app.route("/api/v1/agents/<agent_id>/report", methods=["POST"])
def api_agent_report(agent_id):
    body = request.get_json(force=True) or {}
    token = body.get("token")
    with LOCK:
        a = AGENTS.get(agent_id)
        if not a or a.get("token") != token:
            return jsonify({"error":"invalid agent"}), 403
        tid = body.get("task_id")
        if not tid or tid not in TASKS:
            return jsonify({"error":"unknown task"}), 404
        status = body.get("status")
        output = body.get("output", "")
        t = TASKS[tid]
        t["status"] = status
        t["end_time"] = now_ts()
        t["output"] = output
        # update agent
        if status == "completed":
            a["stats"]["completed"] += 1
        else:
            a["stats"]["failed"] += 1
        a["status"] = "idle"
        a["current_task_id"] = None
        logging.info("Task %s reported by %s -> %s", tid, agent_id, status)
    return jsonify({"status":"ok"})

# ----- Task APIs (UI) -----
@app.route("/api/v1/tasks", methods=["POST"])
def api_create_task():
    body = request.get_json(force=True) or {}
    name = body.get("name") or "unnamed"
    command = body.get("command") or "echo"
    args = body.get("args") or []
    priority = body.get("priority") or "medium"   # low/medium/high
    target_vm = body.get("vm")  # optional
    task_id = gen_task_id()
    with LOCK:
        TASKS[task_id] = {
            "task_id": task_id,
            "name": name,
            "command": command,
            "args": args,
            "priority": priority,
            "created": now_ts(),
            "start_time": None,
            "end_time": None,
            "status": "pending",
            "assigned_agent": target_vm or None,
            "output": None
        }
    logging.info("Created task %s (%s) priority=%s assigned=%s", task_id, name, priority, target_vm)
    return jsonify({"task_id": task_id})

@app.route("/api/v1/tasks", methods=["GET"])
def api_list_tasks():
    with LOCK:
        return jsonify(list(TASKS.values()))

@app.route("/api/v1/tasks/<task_id>", methods=["GET","DELETE","POST"])
def api_task_detail(task_id):
    with LOCK:
        if task_id not in TASKS:
            return jsonify({"error":"not found"}), 404
        if request.method == "GET":
            return jsonify(TASKS[task_id])
        if request.method == "DELETE":
            del TASKS[task_id]
            return jsonify({"status":"deleted"})
        # POST used to change status or reassign
        body = request.get_json(force=True) or {}
        TASKS[task_id].update(body)
        return jsonify({"status":"ok"})

# ----- Settings & Analytics -----
@app.route("/api/v1/settings", methods=["GET","POST"])
def api_settings():
    global SETTINGS
    if request.method == "GET":
        return jsonify(SETTINGS)
    body = request.get_json(force=True) or {}
    with LOCK:
        # merge small set of settings safely
        for k,v in body.items():
            if k in SETTINGS and isinstance(SETTINGS[k], dict) and isinstance(v, dict):
                SETTINGS[k].update(v)
            else:
                SETTINGS[k] = v
    return jsonify({"status":"ok", "settings": SETTINGS})

@app.route("/api/v1/analytics/summary", methods=["GET"])
def api_analytics_summary():
    with LOCK:
        total_vms = len(AGENTS)
        active_tasks = sum(1 for t in TASKS.values() if t.get("status") == "running")
        completed = sum(1 for t in TASKS.values() if t.get("status") == "completed")
        failed = sum(1 for t in TASKS.values() if t.get("status") == "failed")
        throughput = completed
        success_rate = (completed / (completed + failed) * 100) if (completed+failed)>0 else 100.0
        # simple averages
        cpu_sum = ram_sum = cnt = 0
        for a in AGENTS.values():
            m = a.get("metrics") or {}
            if "cpu" in m:
                cpu_sum += m.get("cpu",0)
                ram_sum += m.get("ram",0)
                cnt += 1
        avg_cpu = round(cpu_sum/cnt,1) if cnt else 0
        avg_ram = round(ram_sum/cnt,1) if cnt else 0

    return jsonify({
        "total_vms": total_vms,
        "active_tasks": active_tasks,
        "completed": completed,
        "failed": failed,
        "throughput": throughput,
        "success_rate": round(success_rate,2),
        "avg_cpu": avg_cpu,
        "avg_ram": avg_ram
    })

# ----- VM list API for UI -----
@app.route("/api/v1/vms", methods=["GET"])
def api_vms():
    with LOCK:
        return jsonify([agent_summary(a) for a in AGENTS.values()])

# ----- Simple scheduler (background thread) -----
# scheduler picks pending tasks and assigns them to agents per algorithm
def schedule_once():
    with LOCK:
        # collect idle agents
        idle_agents = [a for a in AGENTS.values() if a.get("status") in ("idle", None) and a.get("token")]
        if not idle_agents:
            return
        pending = [t for t in TASKS.values() if t.get("status")== "pending"]
        if not pending:
            return

        algo = SETTINGS["scheduling"].get("algorithm", "Round Robin")

        if algo == "Priority":
            # sort pending by priority (high->low)
            prio_map = {"high":3,"medium":2,"low":1}
            pending.sort(key=lambda x: prio_map.get(x.get("priority","medium"),2), reverse=True)
            # assign each pending to best candidate (round robin among idle)
            for i,t in enumerate(pending):
                if not idle_agents: break
                agent = idle_agents.pop(0)
                t["assigned_agent"] = agent["agent_id"]
        elif algo == "Random":
            # random assignment among idle agents
            for t in pending:
                if not idle_agents: break
                a = random.choice(idle_agents)
                t["assigned_agent"] = a["agent_id"]
                idle_agents.remove(a)
        else:
            # Round Robin: iterate idle agents in a rotating way
            if not idle_agents:
                return
            idx = SCHED_STATE.get("rr_index",0) % len(idle_agents)
            for t in pending:
                a = idle_agents[idx % len(idle_agents)]
                t["assigned_agent"] = a["agent_id"]
                idx += 1
            SCHED_STATE["rr_index"] = idx % len(idle_agents) if idle_agents else 0

def scheduler_loop():
    while True:
        try:
            schedule_once()
        except Exception as e:
            logging.exception("Scheduler error: %s", e)
        time.sleep(SCHEDULER_INTERVAL)

# ----- Deadlock detection (background) -----
# For demo, we model "resources" held by tasks (optional).
# Each task may have 'needs' list of resource IDs, and 'holds' list.
# Detector builds wait-for graph and finds cycles. Resolution preempts lowest priority task in cycle.
def detect_deadlocks_once():
    with LOCK:
        # build wait-for graph: task_id -> set of task_ids it waits for
        wait_for = {}
        # mapping resource -> task holding it
        resource_holder = {}
        for t in TASKS.values():
            if t.get("status") == "running":
                for r in t.get("holds", []):
                    resource_holder[r] = t["task_id"]

        for t in TASKS.values():
            if t.get("status") in ("pending","running"):
                waits = set()
                for r in t.get("needs", []):
                    holder = resource_holder.get(r)
                    if holder and holder != t["task_id"]:
                        waits.add(holder)
                if waits:
                    wait_for[t["task_id"]] = waits

        # detect cycle using DFS
        visited = set()
        stack = set()
        cycles = []

        def dfs(node, path):
            visited.add(node)
            stack.add(node)
            for nbr in wait_for.get(node, []):
                if nbr not in visited:
                    dfs(nbr, path + [nbr])
                elif nbr in stack:
                    # found cycle, extract cycle tasks
                    # path last occurrence of nbr to end
                    if nbr in path:
                        idx = path.index(nbr)
                        cycle = path[idx:] + [nbr]
                    else:
                        cycle = [nbr]
                    cycles.append(list(dict.fromkeys(cycle)))
            stack.remove(node)

        for node in list(wait_for.keys()):
            if node not in visited:
                dfs(node, [node])

        # Deduplicate cycles
        unique_cycles = []
        for c in cycles:
            s = set(c)
            if not any(s == set(x) for x in unique_cycles):
                unique_cycles.append(c)

        # If cycles found, either auto-resolve or flag them
        detected = []
        for cyc in unique_cycles:
            # determine highest/lowest priority in cycle
            prio_map = {"high":3,"medium":2,"low":1}
            lowest_task = None
            lowest_val = 999
            for tid in cyc:
                t = TASKS.get(tid)
                if not t: continue
                pv = prio_map.get(t.get("priority","medium"),2)
                if pv < lowest_val:
                    lowest_val = pv
                    lowest_task = tid
            detected.append({"cycle":cyc, "victim": lowest_task})

        # auto resolution if enabled
        if detected and SETTINGS["deadlock"].get("automatic_resolution", False):
            for d in detected:
                victim = d["victim"]
                if victim and victim in TASKS:
                    # preempt victim task: set status preempted and notify agent
                    t = TASKS[victim]
                    assigned = t.get("assigned_agent")
                    t["status"] = "preempted"
                    t["output"] = "preempted by deadlock resolver"
                    t["end_time"] = now_ts()
                    logging.info("Deadlock: preempting %s to break cycle", victim)
                    if assigned:
                        # send PREEMPT control message to agent
                        CONTROL_MESSAGES[assigned] = {"type":"PREEMPT","task_id":victim}
        return unique_cycles

def deadlock_loop():
    while True:
        try:
            if SETTINGS["deadlock"].get("automatic_detection", True):
                cycles = detect_deadlocks_once()
                if cycles:
                    logging.warning("Deadlock cycles detected: %s", cycles)
        except Exception as e:
            logging.exception("Deadlock detector error: %s", e)
        time.sleep(SETTINGS["deadlock"].get("detection_interval", DETECTOR_INTERVAL))

# ----- Helpers -----
def gen_task_id():
    return gen_id("T")

def gen_id(prefix="t"):
    return f"{prefix}-{uuid4hex(8)}"

def uuid4hex(n=8):
    return uuid.uuid4().hex[:n]

# ----- Startup background threads -----
scheduler_thread = threading.Thread(target=scheduler_loop, daemon=True, name="scheduler")
detector_thread = threading.Thread(target=deadlock_loop, daemon=True, name="detector")

scheduler_thread.start()
detector_thread.start()

# ----- Misc API endpoints used by UI -----
@app.route("/api/v1/deadlocks", methods=["GET"])
def api_deadlocks():
    # returns currently detected cycles (run detector on demand)
    with LOCK:
        cycles = detect_deadlocks_once()
    return jsonify({"cycles": cycles})

@app.route("/api/v1/agents", methods=["GET"])
def api_list_agents():
    with LOCK:
        return jsonify([agent_summary(a) for a in AGENTS.values()])

# Reset / seed endpoints (for dev/testing)
@app.route("/api/v1/debug/clear", methods=["POST"])
def api_debug_clear():
    with LOCK:
        AGENTS.clear()
        TASKS.clear()
        CONTROL_MESSAGES.clear()
    return jsonify({"status":"cleared"})

# ----- Health-check -----
@app.route("/api/v1/health", methods=["GET"])
def api_health():
    return jsonify({"status":"ok", "time": now_ts()})

# ----- Run -----
if __name__ == "__main__":
    # ensure working dir
    os.chdir(os.path.dirname(__file__) or ".")
    logging.info("Starting controller at http://%s:%s serving frontend from %s", HOST, PORT, FRONTEND_DIR)
    app.run(host=HOST, port=PORT, debug=True)
