# Eksperimen answerability ONNX (hasil negatif)

Dokumen ini mencatat percobaan menjadikan **cross-encoder ONNX CPU** sebagai
gerbang answerability, sesuai usulan roadmap 0.8.0. Hasilnya **tidak dipakai**
karena tidak memisahkan pertanyaan yang bisa dijawab dari yang tidak.

## Setup

| Item | Nilai |
|---|---|
| Model | `Xenova/bge-reranker-base`, `onnx/model_quantized.onnx` |
| Runtime | `onnxruntime` 1.32, `CPUExecutionProvider` |
| Tokenizer | `tokenizer.json` dari repo yang sama, truncation 512 token |
| Skor | logit `logits[0]` untuk pasangan (pertanyaan, chunk) |
| Kandidat | 2 chunk teratas dari `retrieval.retrieve()` yang sama dengan jalur jawaban |
| Perangkat | Windows, CPU-only, tanpa GPU |
| Waktu | 30,4 detik untuk 23 pertanyaan (2 chunk/pertanyaan), sekitar 1,3 detik/pertanyaan |

Model diunduh ke `storage/models/bge-reranker-base/` (tidak masuk git) dengan
`huggingface_hub`. Tidak ada data yang dikirim ke layanan inferensi pihak
ketiga; unduhan model adalah langkah build, bukan runtime.

## Hasil

Skor lebih tinggi = model menganggap chunk relevan.

| Set | Rentang skor |
|---|---|
| Pengembangan, harus dijawab (7) | -8,444 sampai +4,462 |
| Pengembangan, harus ditolak (6) | -10,181 sampai +0,273 |
| Held-out, harus dijawab (5) | -5,878 sampai +2,997 |
| Held-out, harus ditolak (5) | -10,179 sampai +3,526 |

Tidak ada ambang yang memisahkan kelas:

- Jawaban sah "Siapa yang meninjau catatan kunjungan?" mendapat **-8,444**,
  sedangkan pertanyaan tanpa jawaban "Berapa persen pangsa pasar kita di Jawa
  Barat?" mendapat **+0,273**.
- Pada held-out, jawaban sah "Mengapa disk harus dienkripsi?" mendapat
  **-5,878**, sedangkan jebakan "Berapa lama garansi produk?" justru mendapat
  **+3,526**.

Ambang yang menahan semua negatif akan menolak banyak jawaban sah; ambang yang
meloloskan semua jawaban sah akan meloloskan jebakan. Karena itu model tidak
dijadikan gerbang dan `onnxruntime` tidak ditambahkan sebagai dependensi.

## Kenapa ini tidak mengejutkan

`bge-reranker` dilatih untuk **relevansi** pasangan, bukan untuk memutuskan
apakah konteks memuat jawaban. Pertanyaan "berapa lama garansi" memang relevan
dengan chunk yang membahas durasi produk, walaupun chunk itu tidak menyebut
garansi. Kasus seperti ini butuh model NLI/groundedness yang dilatih pada data
Bahasa Indonesia, bukan reranker umum.

## Yang tetap dipakai

Gerbang aturan `rag/answerability.py` tetap menjadi default. Batasnya sudah
didokumentasikan dan diukur: set pengembangan 7/7 dijawab + 6/6 ditolak,
held-out 3/5 dijawab + 4/5 ditolak. Angka held-out **tidak** diubah setelah
eksperimen ini; hasil negatif dilaporkan apa adanya.

## Reproduksi

```powershell
python -m pip install onnxruntime
python -c "from huggingface_hub import hf_hub_download as d; [d('Xenova/bge-reranker-base', f, local_dir='storage/models/bge-reranker-base') for f in ['tokenizer.json','tokenizer_config.json','special_tokens_map.json','config.json','onnx/model_quantized.onnx']]"
```

Skrip evaluasi lengkap tidak dimasukkan ke repo karena eksperimennya negatif;
angka di atas berasal dari skrip sekali pakai yang memakai `retrieval.retrieve()`
dan tokenizer ONNX yang sama.
