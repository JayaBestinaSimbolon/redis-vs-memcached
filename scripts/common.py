"""Konfigurasi bersama, adapter klien, dan fungsi bantu pengukuran."""
import json, os, re, subprocess, time
import numpy as np
import redis
from pymemcache.client.base import PooledClient

REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")   # di dalam jaringan Docker: "redis"
REDIS_PORT = 6379
MC_HOST = os.environ.get("MC_HOST", "localhost")         # di dalam jaringan Docker: "memcached"
MC_PORT = 11211
POOL_SIZE = 10          # ukuran connection pool, SAMA untuk kedua klien
CONTAINERS = {"redis": "bench-redis", "memcached": "bench-memcached"}
SESSION_TTL = 3600      # detik, dipakai pada S4


def jdumps(obj):
    """JSON ringkas, dipakai SAMA oleh kedua basis data."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def load_dataset(path, limit=None):
    """Baca JSONL. Mengembalikan list of (id, session_id, json_string)."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            out.append((rec["id"], rec["session_id"], line.strip()))
            if limit and len(out) >= limit:
                break
    return out


def pct(lat_ns, q):
    return float(np.percentile(lat_ns, q)) / 1e6  # ms


def lat_summary(lat_ns):
    a = np.asarray(lat_ns, dtype=np.int64)
    return {"lat_avg_ms": float(a.mean()) / 1e6, "lat_p95_ms": pct(a, 95), "lat_p99_ms": pct(a, 99)}


def docker_mem_mib(container):
    """Memori container dari `docker stats` (MiB). None jika docker tidak tersedia."""
    try:
        out = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", container],
            capture_output=True, text=True, timeout=30).stdout.strip()
        m = re.match(r"([\d.]+)\s*([KMG]i?B)", out)
        if not m:
            return None
        v, u = float(m.group(1)), m.group(2).lower()
        return v * {"kib": 1 / 1024, "mib": 1, "gib": 1024, "kb": 1 / 1024, "mb": 1, "gb": 1024}[u]
    except Exception:
        return None


class RedisAdapter:
    name = "redis"

    def __init__(self):
        pool = redis.ConnectionPool(host=REDIS_HOST, port=REDIS_PORT, max_connections=64)
        self.r = redis.Redis(connection_pool=pool, decode_responses=True)
        self.conflicts = 0

    def ping(self):
        return self.r.ping()

    def flush(self):
        self.r.flushall()
        self.r.config_resetstat()

    def set_many(self, items, batch=1000):
        keys = list(items)
        for i in range(0, len(keys), batch):
            p = self.r.pipeline(transaction=False)
            for k in keys[i:i + batch]:
                p.set(k, items[k])
            p.execute()

    def get(self, key):
        return self.r.get(key)

    def set(self, key, value):
        self.r.set(key, value)

    # --- riwayat sesi ---
    def sess_build(self, sessions, batch=500):
        sids = list(sessions)
        for i in range(0, len(sids), batch):
            p = self.r.pipeline(transaction=False)
            for sid in sids[i:i + batch]:
                p.rpush(f"sess:{sid}", *sessions[sid])
                p.expire(f"sess:{sid}", SESSION_TTL)
            p.execute()

    def sess_last(self, sid, n):
        return [json.loads(x) for x in self.r.lrange(f"sess:{sid}", -n, -1)]

    def sess_count(self, sid):
        return self.r.llen(f"sess:{sid}")

    def sess_append(self, sid, msg):
        p = self.r.pipeline(transaction=False)
        p.rpush(f"sess:{sid}", msg)
        p.expire(f"sess:{sid}", SESSION_TTL)
        p.execute()

    # --- statistik server ---
    def mem_used(self):
        return int(self.r.info("memory")["used_memory"])

    def counters(self):
        s = self.r.info("stats")
        return {"hits": s["keyspace_hits"], "misses": s["keyspace_misses"], "evictions": s["evicted_keys"]}


class MemcachedAdapter:
    name = "memcached"

    def __init__(self):
        self.c = PooledClient((MC_HOST, MC_PORT), max_pool_size=64, no_delay=True)
        self.conflicts = 0

    def ping(self):
        return bool(self.c.stats())

    def flush(self):
        self.c.flush_all()

    def set_many(self, items, batch=1000):
        keys = list(items)
        for i in range(0, len(keys), batch):
            self.c.set_many({k: items[k] for k in keys[i:i + batch]}, noreply=False)

    def get(self, key):
        v = self.c.get(key)
        return v.decode() if v is not None else None

    def set(self, key, value):
        self.c.set(key, value)

    # --- riwayat sesi: satu blob JSON per sesi ---
    def sess_build(self, sessions, batch=500):
        sids = list(sessions)
        for i in range(0, len(sids), batch):
            self.c.set_many({f"sess:{s}": jdumps([json.loads(m) for m in sessions[s]]) for s in sids[i:i + batch]},
                            expire=SESSION_TTL, noreply=False)

    def sess_last(self, sid, n):
        v = self.c.get(f"sess:{sid}")
        return json.loads(v)[-n:] if v else []

    def sess_count(self, sid):
        v = self.c.get(f"sess:{sid}")
        return len(json.loads(v)) if v else 0

    def sess_append(self, sid, msg):
        key = f"sess:{sid}"
        while True:
            v, cas = self.c.gets(key)
            if v is None:
                self.c.set(key, jdumps([json.loads(msg)]), expire=SESSION_TTL)
                return
            lst = json.loads(v)
            lst.append(json.loads(msg))
            if self.c.cas(key, jdumps(lst), cas, expire=SESSION_TTL):
                return
            self.conflicts += 1

    def _stats(self):
        return {k.decode(): (v.decode() if isinstance(v, bytes) else v) for k, v in self.c.stats().items()}

    def mem_used(self):
        return int(self._stats()["bytes"])

    def counters(self):
        s = self._stats()
        return {"hits": s["get_hits"], "misses": s["get_misses"], "evictions": s["evictions"]}


ADAPTERS = {"redis": RedisAdapter, "memcached": MemcachedAdapter}


def restart_container(db):
    subprocess.run(["docker", "restart", CONTAINERS[db]], capture_output=True, check=True)


def wait_ready(adapter, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if adapter.ping():
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"{adapter.name} tidak siap setelah {timeout} detik")
