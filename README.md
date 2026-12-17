# Benchmark Redis vs Memcached sebagai Lapisan Cache dan Memori Sesi untuk Chatbot RAG

Mata Kuliah 12S3102 Basis Data Lanjut, Institut Teknologi Del.

## Arsitektur eksekusi
Skrip benchmark (`scripts/worker.py`) berjalan **di dalam jaringan Docker** (image `bench-runner`), terhubung ke
`redis` dan `memcached` lewat nama layanan. Alasannya: pada pengujian awal, penulisan value besar dari Python di
Windows lewat port Docker Desktop tersendat sekitar 40 ms pada kedua basis data (artefak jaringan), yang
hilang (di bawah 1 ms) ketika klien berada di jaringan Docker. Orkestrator (`run_all.py`, `run_s5.py`)
berjalan di Windows untuk me-restart container, membuat ulang container (S5), dan membaca `docker stats`.

## Prasyarat
Windows 10/11, Docker Desktop (WSL 2), Python 3.10+ (diuji pada 3.13), RAM 8 GB.

## Langkah menjalankan (Command Prompt, dari folder proyek)
```
docker compose up -d
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
docker build -t bench-runner -f Dockerfile.runner .

python scripts/make_dataset.py --n 100000
python scripts/run_all.py --n 100000 --runs 3
python scripts/run_s5.py --limits 16,32,64,128,256 --runs 3
python scripts/analyze.py
```
Uji cepat (hasilnya dihapus sebelum run resmi):
```
python scripts/make_dataset.py --n 5000
python scripts/run_all.py --n 5000 --runs 1 --reads 5000 --sess-ops 2000 --updates 1000 --conc-ops 5000 --out results/raw/results_uji.csv
```
Hapus `results/raw/results_uji.csv` dan `meta.json` sebelum run resmi, karena `analyze.py` membaca semua `results*.csv`.

## Diagnosis latensi (opsional)
```
docker run --rm --network redis-vs-memcached_default -v "%cd%":/app -w /app -e REDIS_HOST=redis -e MC_HOST=memcached bench-runner python scripts/diag_s4.py
python scripts/diag_s4.py
```
Perintah pertama dari dalam jaringan Docker, perintah kedua dari Windows. Bandingkan hasilnya.

## Skenario
| ID | Operasi |
|---|---|
| S1 | Bulk load 100.000 record (pipeline pada Redis, set_many pada Memcached) |
| S2 | Read by key (cache lookup): latensi rata-rata, p95, p99 |
| S3 | Riwayat sesi: ambil 5 pesan terakhir (S3a) dan hitung jumlah pesan (S3b) |
| S4 | Update: tambah pesan ke riwayat sesi (Redis: RPUSH+EXPIRE; Memcached: gets+cas) |
| S5 | Hit ratio dan eviction, akses Zipfian, batas memori divariasikan |
| S6 | Konkurensi 1, 10, 50 klien (thread) pada read by key |

## Keadilan perbandingan
Dataset, serialisasi JSON ringkas, ukuran connection pool, batas memori data (512 MB), batas CPU/RAM container,
persistensi Redis (mati) disamakan. Urutan Redis/Memcached diselang-seling antar run dan container di-restart
sebelum tiap fase agar kondisi awal bersih.

## Keterbatasan yang perlu dilaporkan
- Dataset sintetis (seed 42), bukan lalu lintas pengguna nyata.
- Klien Python tunggal; pada S6 thread dibatasi GIL, sehingga bukan kapasitas maksimum server.
- Statistik memori berbeda definisi: Redis `used_memory`, Memcached `bytes` (tanpa overhead slab). Gunakan juga
  `docker stats` (kolom container_mem_mib).
- Akuntansi batas memori Redis dan Memcached berbeda, jadi hit ratio S5 bukan perbandingan byte per byte.

## Keluaran
`results/raw/*.csv` (mentah) dan `meta.json` (versi), `results/processed/*.csv` (rata-rata ± SD), `figures/*.png`.
