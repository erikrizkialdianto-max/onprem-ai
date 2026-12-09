# Streaming LLM (`POST /ask/stream`)

Endpoint ini mengirim jawaban mode `llm` sebagai **Server-Sent Events**. Tujuannya
satu: pengguna melihat teks muncul bertahap, bukan menunggu satu jawaban utuh.

Mode ekstraktif (default) tidak butuh streaming — jawabannya selesai dalam
~150 ms. Streaming hanya relevan saat `mode: "llm"` dan Ollama aktif.

---

## Protokol

Request sama dengan `/ask`, ditambah path baru:

```http
POST /ask/stream
Authorization: Bearer <token>
Content-Type: application/json

{"pertanyaan": "Apa saja kategori catatan kunjungan?", "mode": "llm"}
```

Respons `text/event-stream` berisi tiga jenis event:

| Event | Kapan | Isi |
|---|---|---|
| `meta` | setelah retrieval & cek topik lolos | `mode`, `user_tier`, `sitasi[]`, `skor_teratas` |
| `delta` | selama model menulis | `teks` (potongan, sudah disensor) |
| `selesai` | akhir | `jawaban` final (dirapikan), `sitasi[]`, `token`, `detik`, `ditolak` |
| `galat` | infrastruktur gagal | `pesan` |

Penolakan dikirim sebagai satu event `selesai` dengan `ditolak: true` dan
`alasan` — tidak ada `delta`, karena tidak ada jawaban yang boleh dikirim.

Catatan: teks `delta` adalah keluaran mentah model yang sudah disensor, sedangkan
`selesai.jawaban` sudah dirapikan (Markdown dibuang, kalimat duplikat dihapus,
spasi dirapatkan). Keduanya bisa berbeda sedikit; klien sebaiknya mengganti
tampilan dengan `selesai.jawaban` saat event terakhir tiba.

```text
event: meta
data: {"mode":"llm","user_tier":"restricted","sitasi":[...],"skor_teratas":0.464}

event: delta
data: {"teks":"Kategori catatan kunjungan adalah: "}

event: selesai
data: {"jawaban":"...","ditolak":false,"token":{"prompt":439,"output":100}}
```

---

## Keamanan

1. **Tier difilter sebelum model dipanggil.** Sama seperti `/ask`: chunk
   restricted tidak pernah masuk prompt, jadi tidak mungkin muncul di delta.
2. **Penjaga input berjalan lebih dulu.** Permintaan injeksi/dump/rahasia
   ditolak sebelum retrieval; model tidak pernah dipanggil.
3. **Redaksi per potongan dengan penahan 64 karakter.** Teks ditahan sedikit
   sebelum dikirim supaya pola rahasia yang terbelah antar-token masih bisa
   disensor utuh.

   Batas jujur: pola yang **lebih panjang dari 64 karakter** dan terbelah tepat
   di batas flush bisa lolos. Ini pertahanan berlapis, bukan jaminan tunggal;
   lapisan utamanya tetap filter tier di query.

4. **Audit tetap ditulis** untuk setiap hasil: `answered`, `not_found`,
   `blocked`, atau `error`, dengan kanal `api-stream`.

---

## Angka terukur

Mesin uji: Intel i5-6300U (2 inti/4 thread), Ollama `qwen2.5:1.5b`, CPU 100%.

| Skenario | Time-to-first-token | Total |
|---|---|---|
| Generator langsung, model sudah dimuat | ~0,8 detik | ~2,9 detik (23 token) |
| Endpoint, request pertama (cold start) | ~36 detik | ~46 detik |
| Endpoint, request kedua dan seterusnya | ~8 detik | ~18 detik |
| Jawaban 100 token, model baru dimuat | ~46–90 detik | ~57–100 detik |

Angka baris kedua dan ketiga penting: **streaming tidak menghapus biaya
inferensi**. Yang mahal adalah cek kelayakan (satu panggilan model penuh) dan
kecepatan token (~10 token/detik di CPU 2 inti). Request pertama juga memuat
index retrieval dan model embedding (~30 detik pada mesin ini).

Karena itu `/ask/stream` tidak dijadikan default dan generator LLM tetap
opsional.

Catatan pengukuran: angka di atas dari mesin uji yang sama; variasi antar-run
bisa besar kalau CPU dipakai proses lain. Jangan mengutip angka terbaik tanpa
menyebut kondisi mesinnya.

---

## Menguji

```powershell
# server + Ollama harus hidup
python -m onprem_ai serve

# contoh klien yang mengukur TTFT (pakai read1, bukan iterasi baris)
python scripts/stream_client.py "Apa saja kategori catatan kunjungan?"
```

Catatan teknis: pembacaan **wajib** memakai `read1()`/potongan kecil. Iterasi
baris pada `HTTPResponse` menunggu buffer penuh, sehingga semua token terlihat
datang sekaligus di akhir — pengukuran jadi salah, bukan streaming-nya yang
lambat.
