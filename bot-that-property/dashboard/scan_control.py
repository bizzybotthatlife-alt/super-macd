import os
import signal
import subprocess

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
PID_FILE = os.path.join(os.path.dirname(__file__), "scan.pid")
LOG_FILE = os.path.join(BASE_DIR, "logs", "manual_scan.log")


def is_running():
    if not os.path.exists(PID_FILE):
        return False
    with open(PID_FILE) as f:
        pid = int(f.read().strip())
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        os.remove(PID_FILE)
        return False


def start():
    if is_running():
        return {"status": "already_running"}
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    log_f = open(LOG_FILE, "a")
    proc = subprocess.Popen(["bash", os.path.join(BASE_DIR, "run_daily.sh")],
                             stdout=log_f, stderr=log_f, preexec_fn=os.setsid)
    with open(PID_FILE, "w") as f:
        f.write(str(proc.pid))
    return {"status": "started", "pid": proc.pid}


def stop():
    if not is_running():
        return {"status": "already_idle"}
    with open(PID_FILE) as f:
        pid = int(f.read().strip())
    os.killpg(os.getpgid(pid), signal.SIGTERM)
    os.remove(PID_FILE)
    return {"status": "stopped"}
