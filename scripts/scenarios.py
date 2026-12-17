"""Implementasi skenario S1-S6. Setiap fungsi mengembalikan list (skenario, metrik, nilai, satuan)."""
import random, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from common import CONTAINERS, docker_mem_mib, lat_summary

WARMUP = 1000


def timed_loop(fn, args):
    """Jalankan fn(arg) untuk tiap arg; kembalikan (latensi_ns, total_detik)."""
    lat = np.empty(len(args), dtype=np.int64)
    t0 = time.perf_counter()
    for i, a in enumerate(args):
        s = time.perf_counter_ns()
        fn(a)
        lat[i] = time.perf_counter_ns() - s
    return lat, time.perf_counter() - t0


def lat_rows(scn, lat, total):
    rows = [(scn, "throughput_ops", len(lat) / total, "ops/s")]
    rows += [(scn, k, v, "ms") for k, v in lat_summary(lat).items()]
    return rows


def s1_bulk(ad, data):
    items = {f"qa:{i}": v for i, _, v in data}
    m0 = ad.mem_used()
    t0 = time.perf_counter()
    ad.set_many(items)
    dt = time.perf_counter() - t0
    m1 = ad.mem_used()
    rows = [("S1", "load_time_s", dt, "s"),
            ("S1", "load_throughput_ops", len(items) / dt, "ops/s"),
            ("S1", "mem_per_record_bytes", (m1 - m0) / len(items), "byte")]
    dm = docker_mem_mib(CONTAINERS[ad.name])
    if dm is not None:
        rows.append(("S1", "container_mem_mib", dm, "MiB"))
    return rows


def s2_read(ad, n_keys, m_ops, seed):
    rng = random.Random(seed)
    for _ in range(WARMUP):
        ad.get(f"qa:{rng.randrange(n_keys)}")
    keys = [f"qa:{rng.randrange(n_keys)}" for _ in range(m_ops)]
    miss = [0]

    def op(k):
        if ad.get(k) is None:
            miss[0] += 1
    lat, total = timed_loop(op, keys)
    return lat_rows("S2", lat, total) + [("S2", "misses", miss[0], "count")]


def s6_concurrency(ad, n_keys, total_ops, levels, seed):
    rows = []
    for c in levels:
        rng = random.Random(seed + c)
        per = total_ops // c
        chunks = [[f"qa:{rng.randrange(n_keys)}" for _ in range(per)] for _ in range(c)]

        def worker(ks):
            lat = np.empty(len(ks), dtype=np.int64)
            for i, k in enumerate(ks):
                s = time.perf_counter_ns()
                ad.get(k)
                lat[i] = time.perf_counter_ns() - s
            return lat
        t0 = time.perf_counter()
        with ThreadPoolExecutor(c) as ex:
            res = list(ex.map(worker, chunks))
        total = time.perf_counter() - t0
        rows += lat_rows(f"S6_c{c}", np.concatenate(res), total)
    return rows


def build_sessions(ad, data):
    sessions = {}
    for _, sid, v in data:
        sessions.setdefault(sid, []).append(v)
    ad.sess_build(sessions)
    return list(sessions)


def s3_history(ad, sids, m_ops, seed, n_last=5):
    rng = random.Random(seed)
    for _ in range(WARMUP):
        ad.sess_last(rng.choice(sids), n_last)
    picks = [rng.choice(sids) for _ in range(m_ops)]
    lat1, t1 = timed_loop(lambda s: ad.sess_last(s, n_last), picks)
    lat2, t2 = timed_loop(lambda s: ad.sess_count(s), picks)
    return lat_rows("S3a_last5", lat1, t1) + lat_rows("S3b_count", lat2, t2)


def s4_update(ad, sids, data, m_ops, seed):
    rng = random.Random(seed)
    picks = [(rng.choice(sids), data[rng.randrange(len(data))][2]) for _ in range(m_ops)]
    ad.conflicts = 0
    lat, total = timed_loop(lambda a: ad.sess_append(a[0], a[1]), picks)
    return lat_rows("S4", lat, total) + [("S4", "cas_conflicts", ad.conflicts, "count")]


def s5_zipf(ad, data, q_ops, zipf_s, seed, label):
    """Cache-aside dengan pola akses Zipfian. Miss -> tulis nilai dari 'sumber' (dataset)."""
    items = {f"qa:{i}": v for i, _, v in data}
    keys = list(items)
    K = len(keys)
    rng = np.random.default_rng(seed)
    p = 1.0 / np.arange(1, K + 1) ** zipf_s
    p /= p.sum()
    draws = rng.permutation(K)[rng.choice(K, size=q_ops, p=p)]
    warm = int(0.2 * q_ops)
    c0 = ad.counters()
    hits = misses = 0
    t0 = time.perf_counter()
    for idx, ki in enumerate(draws):
        key = keys[ki]
        if ad.get(key) is None:
            ad.set(key, items[key])
            if idx >= warm:
                misses += 1
        elif idx >= warm:
            hits += 1
    total = time.perf_counter() - t0
    c1 = ad.counters()
    scn = f"S5@{label}"
    return [(scn, "hit_ratio_pct", 100.0 * hits / max(1, hits + misses), "%"),
            (scn, "evictions", c1["evictions"] - c0["evictions"], "count"),
            (scn, "throughput_ops", q_ops / total, "ops/s"),
            (scn, "mem_used_mb", ad.mem_used() / 1e6, "MB")]
