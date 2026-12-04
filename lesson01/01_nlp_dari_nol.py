"""
Pelajaran 1 — NLP dari nol: mengubah teks menjadi angka lalu mengklasifikasikannya.

Kita TIDAK memakai library AI. Hanya Python + matematika dasar.
Tujuannya: melihat sendiri bahwa "AI" untuk teks hanyalah:
    teks -> kata -> hitung frekuensi -> keputusan statistik

Jalankan:  python lesson01\01_nlp_dari_nol.py
"""

from collections import Counter
import math

# ---------------------------------------------------------------------------
# 1. DATA — contoh kalimat ulasan (Bahasa Indonesia) + label
# ---------------------------------------------------------------------------
data = [
    ("produk bagus sekali pengiriman cepat", "positif"),
    ("kualitas bagus saya suka", "positif"),
    ("pelayanan ramah dan cepat", "positif"),
    ("barang sesuai deskripsi memuaskan", "positif"),
    ("pengiriman cepat harga bersahabat", "positif"),
    ("produk jelek mudah rusak", "negatif"),
    ("pengiriman lambat saya kecewa", "negatif"),
    ("pelayanan buruk tidak ramah", "negatif"),
    ("barang tidak sesuai kecewa", "negatif"),
    ("harga mahal kualitas jelek", "negatif"),
]

def tokenize(teks):
    """Pecah teks menjadi kata. lowercase, buang tanda baca."""
    bersih = "".join(ch.lower() if ch.isalnum() or ch.isspace() else " " for ch in teks)
    return bersih.split()

# ---------------------------------------------------------------------------
# 2. BAG OF WORDS — hitung berapa kali tiap kata muncul di tiap kelas
# ---------------------------------------------------------------------------
kata_positif = Counter()
kata_negatif = Counter()
jum_kata_pos = 0
jum_kata_neg = 0

for teks, label in data:
    kata = tokenize(teks)
    if label == "positif":
        kata_positif.update(kata)
        jum_kata_pos += len(kata)
    else:
        kata_negatif.update(kata)
        jum_kata_neg += len(kata)

# Gabungan semua kata yang dikenal
vocab = set(kata_positif) | set(kata_negatif)

print("=== KOSAKATA YANG DIKENAL ===")
print(sorted(vocab))
print()

# ---------------------------------------------------------------------------
# 3. NAIVE BAYES — peluang sebuah kata muncul di kelas tertentu
#
# Rumus (Laplace smoothing):
#   P(kata | kelas) = (jumlah kata di kelas + 1) / (total kata kelas + jumlah vocab)
# +1 dan +|vocab| mencegah peluang nol untuk kata yang belum pernah dilihat.
# ---------------------------------------------------------------------------
def peluang_kata(kata, counter, total, n_vocab):
    return (counter[kata] + 1) / (total + n_vocab)

# Prior: dari 5 positif & 5 negatif -> 0.5 : 0.5
prior_pos = 5 / 10
prior_neg = 5 / 10

def skor_kalimat(teks, verbose=False):
    """Hitung skor log untuk tiap kelas. Skor lebih tinggi = lebih cocok."""
    kata = tokenize(teks)
    log_pos = math.log(prior_pos)
    log_neg = math.log(prior_neg)

    for k in kata:
        p_pos = peluang_kata(k, kata_positif, jum_kata_pos, len(vocab))
        p_neg = peluang_kata(k, kata_negatif, jum_kata_neg, len(vocab))
        log_pos += math.log(p_pos)
        log_neg += math.log(p_neg)
        if verbose:
            print(f"  kata '{k:10s}'  P(pos)={p_pos:.4f}  P(neg)={p_neg:.4f}")

    if verbose:
        print(f"  skor log  positif={log_pos:.4f}  negatif={log_neg:.4f}")
    return log_pos, log_neg

def prediksi(teks, verbose=False):
    lp, ln = skor_kalimat(teks, verbose)
    return "positif" if lp > ln else "negatif"

# ---------------------------------------------------------------------------
# 4. UJI — lihat model bekerja pada kalimat baru
# ---------------------------------------------------------------------------
print("=== PREDIKSI KALIMAT BARU ===")
uji = [
    "produk bagus pengiriman cepat",
    "barang jelek saya kecewa",
    "pelayanan ramah harga murah",
    "lambat dan rusak",
]

for kalimat in uji:
    print(f"{kalimat:35s} -> {prediksi(kalimat)}")

print()
print("=== CONTOH PROSES DETAIL (satu kalimat) ===")
print("Kalimat: 'produk bagus pengiriman cepat'")
skor_kalimat("produk bagus pengiriman cepat", verbose=True)

print()
print("=== UJI AKURASI PADA DATA LATIH ===")
benar = 0
for teks, label in data:
    if prediksi(teks) == label:
        benar += 1
akurasi = benar / len(data) * 100
print(f"Benar {benar}/{len(data)} = {akurasi:.0f}%")

print()
print("CATATAN PENTING:")
print("- Uji pada data latih tidak cukup. Minggu depan kita pakai data uji terpisah.")
print("- Model ini hanya tahu kata yang pernah dilihat. Kata baru dianggap netral.")
print("- Inilah kenapa NLP modern memakai embedding: kata dipahami dari maknanya.")
