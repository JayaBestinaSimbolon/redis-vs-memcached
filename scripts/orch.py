"""Fungsi bersama untuk run_all.py dan run_s5.py: memanggil pekerja di dalam jaringan Docker."""
import csv, os, subprocess, sys
from common import CONTAINERS

NETWORK = "redis-vs-memcached_default"
IMAGE = "bench-runner"


def call_worker(args, local):
    if local:   # mode uji tanpa Docker (hanya untuk pengembangan)
        cmd = [sys.executable, os.path.join("scripts", "worker.py")] + args
    else:
        cmd = ["docker", "run", "--rm", "--network", NETWORK, "-v", f"{os.getcwd()}:/app", "-w", "/app",
               "-e", "REDIS_HOST=redis", "-e", "MC_HOST=memcached", IMAGE, "python", "scripts/worker.py"] + args
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise SystemExit(f"Pekerja gagal (kode {r.returncode}). Perintah: {' '.join(cmd)}")


def restart(db, local):
    if not local:
        subprocess.run(["docker", "restart", CONTAINERS[db]], capture_output=True, check=True)


def ensure_header(out):
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if not os.path.exists(out):
        with open(out, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["run", "db", "scenario", "metric", "value", "unit"])


def append_row(out, run, db, scn, met, val, unit):
    with open(out, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([run, db, scn, met, f"{val:.6f}", unit])
