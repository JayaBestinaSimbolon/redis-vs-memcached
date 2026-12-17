"""Membuat dataset sintetis pasangan tanya-jawab chatbot akademik (JSONL).

Tiap baris = satu record yang akan menjadi VALUE di Redis dan Memcached.
Seed tetap -> dataset selalu identik (reproduktibel).
Contoh: python scripts/make_dataset.py --n 100000
"""
import argparse, json, random, time

TOPIK = ["jadwal kuliah", "registrasi ulang", "pengisian KRS", "cuti akademik", "beasiswa", "tugas akhir",
         "kerja praktik", "nilai dan transkrip", "ujian susulan", "pembayaran UKT", "perpustakaan", "asrama",
         "magang", "sertifikasi", "wisuda", "kegiatan kemahasiswaan", "laboratorium", "e-learning", "yudisium",
         "pindah program studi"]
KATA = ("mahasiswa dosen wali program studi semester sks ipk portal akademik batas waktu prosedur syarat "
        "dokumen formulir pengajuan persetujuan fakultas jurusan kelas ruang jadwal pengumuman panduan "
        "peraturan kebijakan institut layanan administrasi koordinator evaluasi penilaian kehadiran "
        "kewajiban hak sanksi konfirmasi verifikasi laporan unggah unduh tautan sistem informasi "
        "pendaftaran periode gelombang tahun ajaran ganjil genap kurikulum modul praktikum seminar "
        "proposal bimbingan penguji revisi sidang").split()


def kalimat(rng, n):
    return " ".join(rng.choice(KATA) for _ in range(n)).capitalize() + "."


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--out", default="data/dataset.jsonl")
    ap.add_argument("--target-bytes", type=int, default=1500, help="ukuran rata-rata value (byte)")
    ap.add_argument("--msgs-per-session", type=int, default=20)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    t0 = time.time()
    total = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for i in range(a.n):
            topik = rng.choice(TOPIK)
            q = f"Bagaimana {topik}? " + kalimat(rng, rng.randint(6, 14))
            base = len(q) + 120
            target = max(200, int(rng.gauss(a.target_bytes, a.target_bytes * 0.2)) - base)
            ans, parts = "", []
            while sum(map(len, parts)) < target:
                parts.append(kalimat(rng, rng.randint(8, 18)))
            ans = " ".join(parts)[:target]
            rec = {"id": i, "session_id": i // a.msgs_per_session,
                   "role": "user" if i % 2 == 0 else "assistant",
                   "topic": topik, "question": q, "answer": ans, "ts": 1_700_000_000 + i}
            line = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
            total += len(line.encode("utf-8"))
            f.write(line + "\n")
    print(f"{a.n} record ditulis ke {a.out} | rata-rata {total / a.n:.0f} byte/record | total {total / 1e6:.1f} MB | {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
