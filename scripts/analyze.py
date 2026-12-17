"""Mengolah CSV mentah -> rata-rata & simpangan baku (SD), tabel perbandingan, dan grafik.
Contoh: python scripts/analyze.py
"""
import argparse, glob, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

COL = {"redis": "#d62728", "memcached": "#1f77b4"}
NAMA = {"redis": "Redis", "memcached": "Memcached"}


def load(raw_dir):
    files = sorted(glob.glob(os.path.join(raw_dir, "results*.csv")))
    if not files:
        raise SystemExit(f"Tidak ada results*.csv di {raw_dir}")
    return pd.concat([pd.read_csv(f) for f in files], ignore_index=True)


def summarize(df):
    g = df.groupby(["scenario", "metric", "db"])["value"]
    s = g.agg(mean="mean", sd=lambda x: x.std(ddof=1) if len(x) > 1 else 0.0, n="count").reset_index()
    return s


def comparison(s):
    p = s.pivot_table(index=["scenario", "metric"], columns="db", values=["mean", "sd"])
    out = pd.DataFrame(index=p.index)
    for db in ("redis", "memcached"):
        if ("mean", db) in p.columns:
            out[db] = p[("mean", db)].map("{:.3f}".format) + " ± " + p[("sd", db)].map("{:.3f}".format)
    if ("mean", "redis") in p.columns and ("mean", "memcached") in p.columns:
        out["selisih_pct"] = ((p[("mean", "memcached")] - p[("mean", "redis")]) / p[("mean", "redis")] * 100).map("{:+.1f}".format)
    return out.reset_index()


def get(s, scn, met, db):
    r = s[(s.scenario == scn) & (s.metric == met) & (s.db == db)]
    return (float(r["mean"].iloc[0]), float(r["sd"].iloc[0])) if len(r) else (np.nan, 0.0)


def grouped_bar(s, items, ylabel, title, fname, figdir, logy=False):
    x = np.arange(len(items)); w = 0.38
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for k, db in enumerate(("redis", "memcached")):
        vals = [get(s, sc, me, db) for _, sc, me in items]
        ax.bar(x + (k - 0.5) * w, [v[0] for v in vals], w, yerr=[v[1] for v in vals], capsize=3, label=NAMA[db], color=COL[db])
    ax.set_xticks(x); ax.set_xticklabels([i[0] for i in items])
    ax.set_ylabel(ylabel); ax.set_title(title); ax.legend(); ax.grid(axis="y", alpha=.3)
    if logy:
        ax.set_yscale("log")
    fig.tight_layout(); fig.savefig(os.path.join(figdir, fname), dpi=200); plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="results/raw")
    ap.add_argument("--proc", default="results/processed")
    ap.add_argument("--fig", default="figures")
    a = ap.parse_args()
    os.makedirs(a.proc, exist_ok=True); os.makedirs(a.fig, exist_ok=True)
    df = load(a.raw)
    s = summarize(df)
    s.to_csv(os.path.join(a.proc, "summary.csv"), index=False)
    comp = comparison(s)
    comp.to_csv(os.path.join(a.proc, "perbandingan.csv"), index=False)
    pd.set_option("display.width", 200); pd.set_option("display.max_rows", 500)
    print(comp.to_string(index=False))
    print("\nSelisih (%) = (Memcached - Redis) / Redis x 100")

    grouped_bar(s, [("S1 bulk load", "S1", "load_throughput_ops"), ("S2 read", "S2", "throughput_ops"),
                    ("S3a last-5", "S3a_last5", "throughput_ops"), ("S3b count", "S3b_count", "throughput_ops"),
                    ("S4 update", "S4", "throughput_ops")], "Throughput (ops/detik)",
                "Throughput per skenario (rata-rata ± SD)", "throughput.png", a.fig)
    grouped_bar(s, [("Rata-rata", "S2", "lat_avg_ms"), ("p95", "S2", "lat_p95_ms"), ("p99", "S2", "lat_p99_ms")],
                "Latensi (ms)", "Latensi read by key (S2)", "latensi_s2.png", a.fig)
    grouped_bar(s, [("S3a last-5", "S3a_last5", "lat_p99_ms"), ("S3b count", "S3b_count", "lat_p99_ms"), ("S4 update", "S4", "lat_p99_ms")],
                "Latensi p99 (ms)", "Latensi p99 operasi sesi (S3, S4)", "latensi_sesi.png", a.fig)
    grouped_bar(s, [("Waktu bulk load (s)", "S1", "load_time_s")], "Detik", "Waktu bulk load (S1)", "bulk_load.png", a.fig)
    mem = [("Memori/record (byte)", "S1", "mem_per_record_bytes")]
    grouped_bar(s, mem, "Byte per record", "Memori per record dari statistik server (S1)", "memori_per_record.png", a.fig)
    if (s.metric == "container_mem_mib").any():
        grouped_bar(s, [("Memori container (MiB)", "S1", "container_mem_mib")], "MiB",
                    "Memori container setelah bulk load (docker stats)", "memori_container.png", a.fig)

    s5 = s[s.scenario.str.startswith("S5@") & (s.metric == "hit_ratio_pct")].copy()
    if len(s5):
        s5["lim"] = s5.scenario.str.split("@").str[1].astype(float)
        fig, ax = plt.subplots(figsize=(7, 4.5))
        for db in ("redis", "memcached"):
            d = s5[s5.db == db].sort_values("lim")
            ax.errorbar(d.lim, d["mean"], yerr=d["sd"], marker="o", capsize=3, label=NAMA[db], color=COL[db])
        ax.set_xlabel("Batas memori data (MB)"); ax.set_ylabel("Hit ratio (%)")
        ax.set_title("Hit ratio vs batas memori (S5, Zipfian)"); ax.legend(); ax.grid(alpha=.3)
        fig.tight_layout(); fig.savefig(os.path.join(a.fig, "hit_ratio_vs_memori.png"), dpi=200); plt.close(fig)

    s6 = s[s.scenario.str.startswith("S6_c") & (s.metric == "throughput_ops")].copy()
    if len(s6):
        s6["c"] = s6.scenario.str.replace("S6_c", "").astype(int)
        fig, ax = plt.subplots(figsize=(7, 4.5))
        for db in ("redis", "memcached"):
            d = s6[s6.db == db].sort_values("c")
            ax.errorbar(d.c, d["mean"], yerr=d["sd"], marker="o", capsize=3, label=NAMA[db], color=COL[db])
        ax.set_xscale("log"); ax.set_xlabel("Jumlah klien (thread)"); ax.set_ylabel("Throughput (ops/detik)")
        ax.set_title("Throughput vs konkurensi (S6)"); ax.legend(); ax.grid(alpha=.3)
        fig.tight_layout(); fig.savefig(os.path.join(a.fig, "konkurensi_s6.png"), dpi=200); plt.close(fig)
    print(f"\nTabel olahan: {a.proc}/ | grafik: {a.fig}/")


if __name__ == "__main__":
    main()
