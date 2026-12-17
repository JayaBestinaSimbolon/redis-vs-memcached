"""Diagnosis latensi tulis value besar. Lokal: python scripts/diag_s4.py
Dalam jaringan Docker: lihat README (bagian Diagnosis)."""
import os, time, statistics
import redis
from pymemcache.client.base import Client


def avg_ms(fn, n=30):
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.mean(ts)


mc = Client((os.environ.get("MC_HOST", "localhost"), 11211), no_delay=True)
r = redis.Redis(host=os.environ.get("REDIS_HOST", "localhost"), port=6379)
print("Ukuran |  mc set |  mc get | redis set | redis get   (ms, rata-rata 30x)")
for kb in (1, 4, 16, 32, 64, 128):
    v = b"x" * (kb * 1024)
    a = avg_ms(lambda: mc.set("diag", v)); b = avg_ms(lambda: mc.get("diag"))
    c = avg_ms(lambda: r.set("diag", v)); d = avg_ms(lambda: r.get("diag"))
    print(f"{kb:>4} KB | {a:7.2f} | {b:7.2f} | {c:9.2f} | {d:9.2f}")


def gets_cas():
    val, cas = mc.gets("diag")
    mc.cas("diag", val, cas)


print(f"\nmemcached gets+cas (128 KB): {avg_ms(gets_cas):.2f} ms")
