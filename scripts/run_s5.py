"""S5: hit ratio & eviction (pola Zipfian) dengan batas memori divariasikan.
Container dibuat ulang dengan batas berbeda lewat docker-compose.sweep.yml; jalankan dari folder proyek.
Contoh: python scripts/run_s5.py --limits 16,32,64,128,256 --runs 3
"""
import argparse, os, subprocess
from orch import call_worker, restart, ensure_header


def compose_up(limit_mb):
    env = dict(os.environ, CACHE_MB=str(limit_mb))
    subprocess.run(["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.sweep.yml",
                    "up", "-d", "--force-recreate"], env=env, check=True, capture_output=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/dataset.jsonl")
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--limits", default="16,32,64,128,256", help="batas memori data (MB), pisahkan koma")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--q-ops", type=int, default=200_000)
    ap.add_argument("--zipf-s", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="results/raw/results_s5.csv")
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--label", default=None, help="label batas (hanya --local)")
    a = ap.parse_args()

    ensure_header(a.out)
    for lim in [int(x) for x in a.limits.split(",")]:
        label = a.label or str(lim)
        if not a.local:
            print(f"\n>>> Membuat ulang container dengan batas memori {lim} MB", flush=True)
            compose_up(lim)
        for run in range(1, a.runs + 1):
            for d in (["redis", "memcached"] if run % 2 else ["memcached", "redis"]):
                restart(d, a.local)
                call_worker(["--phase", "s5", "--db", d, "--run", str(run), "--label", label,
                             "--data", a.data, "--n", str(a.n), "--q-ops", str(a.q_ops),
                             "--zipf-s", str(a.zipf_s), "--seed", str(a.seed), "--out", a.out]
                            + (["--flush"] if a.local else []), a.local)
    if not a.local:
        print("\n>>> Mengembalikan konfigurasi ke docker-compose.yml (512 MB)", flush=True)
        subprocess.run(["docker", "compose", "up", "-d", "--force-recreate"], check=True, capture_output=True)
    print(f"Selesai. Hasil mentah: {a.out}")


if __name__ == "__main__":
    main()
