"""Pekerja: menjalankan satu fase pengujian untuk satu basis data dan menambahkan hasilnya ke CSV.
Biasanya dipanggil oleh run_all.py / run_s5.py (di dalam container). Tidak perlu dijalankan manual.
Fase: meta | a (S1,S2,S6) | b (S3,S4) | s5
"""
import argparse, csv, datetime, json, os, platform
import numpy as np, redis, pymemcache
from common import ADAPTERS, load_dataset, wait_ready
import scenarios as S


def write_rows(out, run, db, rows):
    with open(out, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        for scn, met, val, unit in rows:
            w.writerow([run, db, scn, met, f"{val:.6f}", unit])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True, choices=["meta", "a", "b", "s5"])
    ap.add_argument("--db", choices=["redis", "memcached"])
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--data", default="data/dataset.jsonl")
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--reads", type=int, default=100_000)
    ap.add_argument("--sess-ops", type=int, default=20_000)
    ap.add_argument("--updates", type=int, default=10_000)
    ap.add_argument("--conc", default="1,10,50")
    ap.add_argument("--conc-ops", type=int, default=50_000)
    ap.add_argument("--q-ops", type=int, default=200_000)
    ap.add_argument("--zipf-s", type=float, default=1.0)
    ap.add_argument("--label", default="512")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="results/raw/results.csv")
    ap.add_argument("--flush", action="store_true", help="flush data di awal (mode lokal tanpa restart container)")
    ap.add_argument("--runner", default="docker")
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()

    if a.phase == "meta":
        r, m = ADAPTERS["redis"](), ADAPTERS["memcached"]()
        wait_ready(r); wait_ready(m)
        meta = {"waktu": datetime.datetime.now().isoformat(timespec="seconds"), "runner": a.runner,
                "python": platform.python_version(), "redis_py": redis.__version__,
                "pymemcache": pymemcache.__version__, "numpy": np.__version__,
                "redis_server": r.r.info("server")["redis_version"], "memcached_server": m._stats().get("version"),
                "n_records": a.n, "runs": a.runs, "seed": a.seed}
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        json.dump(meta, open(os.path.join(os.path.dirname(a.out), "meta.json"), "w"), indent=2)
        print("Meta:", meta)
        return

    ad = ADAPTERS[a.db]()
    wait_ready(ad)
    if a.flush:
        ad.flush()
    data = load_dataset(a.data, a.n)
    n = len(data)
    seed = a.seed + a.run
    if a.phase == "a":
        rows = S.s1_bulk(ad, data);                                    print("  S1 selesai", flush=True)
        rows += S.s2_read(ad, n, a.reads, seed);                       print("  S2 selesai", flush=True)
        levels = [int(x) for x in a.conc.split(",") if x]
        if levels:
            rows += S.s6_concurrency(ad, n, a.conc_ops, levels, seed); print("  S6 selesai", flush=True)
    elif a.phase == "b":
        sids = S.build_sessions(ad, data)
        rows = S.s3_history(ad, sids, a.sess_ops, seed);               print("  S3 selesai", flush=True)
        rows += S.s4_update(ad, sids, data, a.updates, seed);          print("  S4 selesai", flush=True)
    else:
        rows = S.s5_zipf(ad, data, a.q_ops, a.zipf_s, seed, a.label)
        hr = [r for r in rows if r[1] == "hit_ratio_pct"][0][2]
        ev = [r for r in rows if r[1] == "evictions"][0][2]
        print(f"  batas={a.label}MB run={a.run} {a.db}: hit ratio {hr:.2f}% | eviction {ev:.0f}", flush=True)
    write_rows(a.out, a.run, a.db, rows)


if __name__ == "__main__":
    main()
