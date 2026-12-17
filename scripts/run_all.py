"""Orkestrator S1-S4 dan S6. Skrip benchmark berjalan di DALAM jaringan Docker (image bench-runner).
Satu kali saja: docker build -t bench-runner -f Dockerfile.runner .
Contoh resmi : python scripts/run_all.py --n 100000 --runs 3
Uji cepat    : python scripts/run_all.py --n 5000 --runs 1 --reads 5000 --sess-ops 2000 --updates 1000 --conc-ops 5000 --out results/raw/results_uji.csv
"""
import argparse
from common import docker_mem_mib, CONTAINERS
from orch import call_worker, restart, ensure_header, append_row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/dataset.jsonl")
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--dbs", default="redis,memcached")
    ap.add_argument("--reads", type=int, default=100_000)
    ap.add_argument("--sess-ops", type=int, default=20_000)
    ap.add_argument("--updates", type=int, default=10_000)
    ap.add_argument("--conc", default="1,10,50")
    ap.add_argument("--conc-ops", type=int, default=50_000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="results/raw/results.csv")
    ap.add_argument("--local", action="store_true", help="tanpa Docker (hanya untuk pengembangan)")
    a = ap.parse_args()

    dbs = a.dbs.split(",")
    ensure_header(a.out)
    common = ["--data", a.data, "--n", str(a.n), "--seed", str(a.seed), "--out", a.out]
    flush = ["--flush"] if a.local else []
    call_worker(["--phase", "meta", "--runs", str(a.runs), "--runner", "lokal" if a.local else "docker"] + common, a.local)

    for run in range(1, a.runs + 1):
        order = dbs if run % 2 == 1 else dbs[::-1]      # urutan diselang-seling
        for d in order:
            print(f"\n=== Run {run}/{a.runs} | {d} ===", flush=True)
            restart(d, a.local)
            call_worker(["--phase", "a", "--db", d, "--run", str(run), "--reads", str(a.reads),
                         "--conc", a.conc, "--conc-ops", str(a.conc_ops)] + common + flush, a.local)
            if not a.local:
                m = docker_mem_mib(CONTAINERS[d])
                if m is not None:
                    append_row(a.out, run, d, "S1", "container_mem_mib", m, "MiB")
            restart(d, a.local)
            call_worker(["--phase", "b", "--db", d, "--run", str(run), "--sess-ops", str(a.sess_ops),
                         "--updates", str(a.updates)] + common + flush, a.local)
    print(f"\nSelesai. Hasil mentah: {a.out}")


if __name__ == "__main__":
    main()
