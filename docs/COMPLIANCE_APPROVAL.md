# Modul Kepatuhan SOP & Persetujuan Manusia

Dokumen ini menjelaskan modul yang ditambahkan untuk menutup dua kebutuhan
lowongan AI Specialist di lingkungan operasional:

1. **Pemeriksaan kepatuhan SOP** dengan temuan yang bisa ditelusuri ke aturan
   dan dokumen sumber.
2. **Tindak lanjut penyimpangan** dengan status yang jelas.
3. **Aksi yang butuh otorisasi** tidak pernah dijalankan tanpa persetujuan
   manusia yang berbeda dari pemohon.

Prinsipnya sama dengan modul RAG yang sudah ada: hasil harus bisa diperiksa,
bukan sekadar "terlihat pintar".

---

## 1. Alur kerja

```
Laporan operasional
        │
        ▼
POST /compliance/check
  ├─ muat aturan yang tier-nya boleh dilihat user (fail-closed)
  ├─ evaluasi deterministik: wajib_ada / terlarang
  ├─ simpan compliance_check + compliance_finding
  └─ kembalikan temuan + sitasi aturan
        │
        ├── compliant  ──► selesai
        ├── unclear    ──► review manusia (tidak dipaksa menjadi pelanggaran)
        └── violation
                │
                ▼
        POST /deviations            (buka deviasi, tentukan pemilik + tenggat)
                │
                ▼
        POST /deviations/{id}/tindak-lanjut
          open -> acknowledged -> resolved
                │
                ▼
        POST /actions               (usulkan aksi, mis. tutup_deviasi)
                │
                ▼
        POST /actions/{id}/approve  (admin LAIN, bukan pemohon)
                │
                ▼
        aksi deterministik dieksekusi dalam transaksi yang sama
```

---

## 2. Tabel baru

| Tabel | Isi | Kunci integritas |
|---|---|---|
| `compliance_check` | Satu pemeriksaan: laporan, user, engine, latensi | — |
| `compliance_finding` | Temuan per aturan: status, severity, evidence, alasan | FK ke `compliance_check` |
| `deviation` | Penyimpangan yang ditindaklanjuti | FK ke `compliance_finding`, UNIQUE per finding |
| `deviation_follow_up` | Riwayat catatan tindak lanjut | FK ke `deviation` |
| `action_request` | Usulan aksi + status persetujuan | — |
| `approval_event` | Jejak keputusan approver | FK ke `action_request` |

Semua tabel dibuat idempoten lewat `python -m onprem_ai db migrate`.

---

## 3. Format aturan

Aturan disimpan di `data/compliance/rules.json` (bisa dioverride lewat
`COMPLIANCE_RULES_PATH`). Aturan **tidak** ditebak dari teks SOP; harus
disepakati dan ditinjau manusia.

```json
{
  "id": "SOP-VISIT-02",
  "judul": "Status kunjungan",
  "source_file": "sop_kunjungan.md",
  "section": "Saat kunjungan",
  "severity": "high",
  "deskripsi": "Status wajib salah satu dari tiga nilai.",
  "wajib_ada": ["\\b(?:Prospek|Order\\s+Pertama|Repeat\\s+Order)\\b"],
  "terlarang": []
}
```

Semantik:

- `wajib_ada` bersifat **AND** — semua pola harus cocok.
- `terlarang` bersifat **OR** — satu pola yang muncul sudah pelanggaran.
- Aturan tanpa pola dikembalikan sebagai `unclear`, bukan dipaksa `compliant`.
- `severity`: `low` / `medium` / `high` / `critical`.
- Setiap temuan membawa `source_file` dan `section_title` sebagai sitasi.

Contoh aturan untuk domain maritim ada di bagian 7.

---

## 4. API

Semua endpoint butuh `Authorization: Bearer <token>`, kecuali disebut lain.

| Method | Path | Akses | Keterangan |
|---|---|---|---|
| POST | `/compliance/check` | token | Periksa laporan terhadap aturan yang terlihat tier user |
| GET | `/compliance/checks` | token | Riwayat pemeriksaan (admin: semua, lainnya: milik sendiri) |
| GET | `/compliance/checks/{id}` | token | Detail temuan + laporan |
| POST | `/deviations` | token | Buka deviasi dari satu temuan |
| GET | `/deviations` | token | Daftar deviasi (admin: semua, lainnya: milik sendiri) |
| POST | `/deviations/{id}/tindak-lanjut` | pemilik/admin | Ubah status + catat follow-up |
| POST | `/actions` | token | Usulkan aksi (status `pending`) |
| GET | `/actions` | token | Daftar aksi |
| POST | `/actions/{id}/approve` | admin | Setujui aksi |
| POST | `/actions/{id}/reject` | admin | Tolak aksi |
| GET | `/notifications` | token | Inbox polling: deviasi saya, aksi saya, dan (admin) aksi yang menunggu persetujuan |

### Contoh

```powershell
# 1. periksa laporan
curl -s -X POST http://127.0.0.1:8788/compliance/check `
  -H "Authorization: Bearer $TOKEN" `
  -H "Content-Type: application/json" `
  -d '{
    "laporan": "Kunjungan ke Toko Jaya. Target kunjungan sudah dicek, katalog dan daftar harga dibawa. Status: Prospek. Catatan: harga. Laporan disinkronkan ke Google Sheet hari ini."
  }'

# 2. buka deviasi dari temuan
curl -s -X POST http://127.0.0.1:8788/deviations `
  -H "Authorization: Bearer $TOKEN" `
  -H "Content-Type: application/json" `
  -d '{"finding_id": 12, "owner_email": "staf@local", "due_date": "2026-12-15"}'

# 3. usulkan penutupan deviasi
curl -s -X POST http://127.0.0.1:8788/actions `
  -H "Authorization: Bearer $TOKEN" `
  -H "Content-Type: application/json" `
  -d '{"action_type": "tutup_deviasi", "payload": {"deviation_id": 3}, "reason": "Bukti perbaikan sudah dilampirkan."}'

# 4. admin lain menyetujui
curl -s -X POST http://127.0.0.1:8788/actions/7/approve `
  -H "Authorization: Bearer $ADMIN_TOKEN" `
  -H "Content-Type: application/json" `
  -d '{"note": "Bukti sesuai, deviasi boleh ditutup."}'
```

Respons `/compliance/check`:

```json
{
  "ok": true,
  "check_id": 4,
  "user_tier": "restricted",
  "aturan_dipakai": ["SOP-VISIT-01", "SOP-VISIT-02", "..."],
  "jumlah_aturan": 6,
  "temuan": [
    {
      "id": 21,
      "rule_id": "SOP-VISIT-02",
      "status": "compliant",
      "severity": "high",
      "source_file": "sop_kunjungan.md",
      "section_title": "Saat kunjungan",
      "evidence": "Prospek",
      "reason": null
    }
  ],
  "ringkasan": {"total": 6, "compliant": 4, "violation": 1, "unclear": 1},
  "latency_ms": 3
}
```

---

## 5. Jaminan keamanan & tata kelola

| Risiko | Kontrol |
|---|---|
| User publik melihat aturan dokumen restricted | `service.aturan_terlihat()` memfilter dengan tier; default `restricted` (fail-closed) |
| Pemohon menyetujui aksinya sendiri | `approval.boleh_memutuskan()` menolak email yang sama |
| Aksi dieksekusi dua kali | Status harus `pending`; keputusan berikutnya ditolak |
| Deviasi sudah resolved sebelum aksi disetujui | Eksekutor idempoten: `already_resolved`, `resolved_at`/catatan tidak ditimpa |
| Notifikasi basi atau hilang | `/notifications` dihitung langsung dari tabel `deviation` dan `action_request`; tidak ada salinan yang bisa menyimpang |
| Aksi disetujui tapi eksekusi gagal | Eksekusi deterministik berada di transaksi yang sama; gagal = rollback |
| Riwayat tindak lanjut hilang | `deviation_follow_up` append-only per perubahan status |
| Deviasi ganda untuk satu temuan | UNIQUE `deviation.finding_id` |
| Non-admin menutup deviasi tanpa persetujuan | `resolved` langsung hanya untuk admin; non-admin wajib mengajukan aksi `tutup_deviasi` |
| Non-admin menugaskan deviasi ke orang lain | Hanya admin yang boleh memilih pemilik selain dirinya |
| Laporan berisi rahasia | Endpoint memakai token; laporan disimpan di DB lokal; redaksi tetap berlaku di jalur jawaban |

Batas yang jujur:

- `engine` saat ini **rule-based**. LLM sebagai pemeriksa opsional belum
  diaktifkan; hasil rule-based sengaja deterministik agar bisa diuji.
- Aksi di luar `tutup_deviasi` hanya dicatat dan menunggu executor terpisah.
- Belum ada notifikasi otomatis (email/chat) saat deviasi dibuat.
- Pemisahan tugas butuh **minimal dua akun admin**: satu mengusulkan, satu
  menyetujui. Dengan satu admin, aksi akan tertahan (ini disengaja).
- Belum ada role `manajer`; daftar deviasi non-admin hanya menampilkan milik
  sendiri. Role terpisah perlu ditambahkan sebelum dipakai lintas tim.

---

## 6. Demo cepat (tanpa API/DB)

```powershell
# lihat aturan yang terpasang
python -m onprem_ai compliance rules

# periksa satu laporan; exit code 2 bila ada pelanggaran
python -m onprem_ai compliance check `
  --teks "Target kunjungan Toko Jaya. Status: Prospek. Catatan: harga. Sinkron ke Google Sheet."
```

## 7. Pengujian

```powershell
# unit: aturan + kebijakan approval (tanpa DB)
python -m pytest tests/test_compliance.py tests/test_approval.py -q

# integrasi alur penuh (butuh PostgreSQL + db migrate)
python -m pytest -m integration -v

# seluruh unit + integrasi
python -m pytest tests -q
```

Yang diuji:

- laporan yang memenuhi semua aturan → `compliant`;
- pola wajib yang hilang → `violation` dengan alasan;
- pola terlarang yang muncul → `violation` dengan evidence;
- aturan tanpa pola → `unclear`, bukan lolos diam-diam;
- aturan restricted tidak dipakai user publik;
- pemohon tidak bisa menyetujui aksinya sendiri;
- transisi deviasi yang tidak sah ditolak.

Yang **belum** diuji dan perlu ditambahkan sebelum produksi:

- uji integrasi endpoint dengan PostgreSQL (butuh service DB di CI);
- uji beban untuk `/compliance/check` pada laporan 20.000 karakter;
- uji properti: setiap `violation` harus punya `source_file` + `section_title`.

---

## 8. Adaptasi ke domain maritim

Ganti/ tambahkan aturan di `rules.json` dengan mengacu ke SOP maritim yang
disepakati, misalnya:

```json
[
  {
    "id": "MAR-01",
    "judul": "Checklist sebelum keberangkatan",
    "source_file": "sop_operasional_kapal.md",
    "section": "Persiapan keberangkatan",
    "severity": "critical",
    "deskripsi": "Laporan wajib menyebut checklist keselamatan dan cuaca.",
    "wajib_ada": [
      "(?:checklist|daftar\\s+periksa)[^.]{0,80}(?:keselamatan|safety)",
      "(?:cuaca|weather|BMKG)"
    ],
    "terlarang": []
  },
  {
    "id": "MAR-02",
    "judul": "Larangan berlayar tanpa izin",
    "source_file": "sop_operasional_kapal.md",
    "section": "Otorisasi",
    "severity": "critical",
    "wajib_ada": [],
    "terlarang": [
      "(?:berlayar|berangkat|sail)[^.]{0,40}(?:tanpa\\s+izin|tanpa\\s+persetujuan)"
    ]
  }
]
```

Langkah adaptasi:

1. Tambahkan SOP maritim ke `data/docs/` (boleh dokumen publik + sintetis).
2. Daftarkan tier-nya di `acl.STATIC_POLICY` dan `db/migrate.py` seed.
3. Tulis aturan yang benar-benar disepakati tim operasi.
4. Jalankan `python -m onprem_ai db migrate` lalu `python -m onprem_ai ingest`.
5. Uji dengan 20–30 laporan nyata (dianonimkan) dan catat presisi temuan.

---

## 9. Rencana rilis bertahap

| Fase | Isi | Kriteria selesai |
|---|---|---|
| 1 (sekarang) | Rule engine + deviasi + approval + audit | Unit test lulus; demo end-to-end dengan 1 laporan |
| 2 | Integrasi DB di CI + uji endpoint | Semua endpoint punya test integrasi |
| 3 | LLM assist untuk aturan `unclear` | Presisi ≥ rule engine pada set uji, tetap wajib review manusia |
| 4 | Executor aksi + notifikasi | Aksi `tutup_deviasi` dan `buat_tugas` berjalan dengan approval |
| 5 | Pilot 3–5 pengguna operasi | Waktu pemeriksaan turun, temuan bisa ditelusuri 100% |

---

## 10. Batasan yang harus disebut saat demo

- Rule engine hanya memeriksa pola yang disepakati; parafrase baru bisa lolos.
- `unclear` sengaja tidak dianggap pelanggaran; manusia tetap memutuskan.
- Approval hanya untuk role `admin`; belum ada role `approver` terpisah.
- Eksekusi aksi masih terbatas pada `tutup_deviasi`.
- Belum ada SLA/notifikasi; cocok untuk pilot, bukan produksi penuh.
