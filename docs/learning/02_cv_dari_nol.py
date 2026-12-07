"""
Pelajaran 1 — Computer Vision dari nol: gambar hanyalah matriks angka.

Kita TIDAK memakai OpenCV. Hanya Pillow + numpy.
Tujuannya: melihat sendiri bahwa "melihat" oleh komputer = operasi matematika
pada angka pixel, yang hasilnya deteksi tepi (edge) sederhana.

Jalankan:  python lesson01\02_cv_dari_nol.py
"""

import numpy as np
from PIL import Image, ImageDraw

# ---------------------------------------------------------------------------
# 1. BUAT GAMBAR SINTETIS
#    Kita gambar sendiri supaya tidak butuh file eksternal.
# ---------------------------------------------------------------------------
lebar, tinggi = 200, 120
img = Image.new("L", (lebar, tinggi), color=30)  # "L" = grayscale 0-255
draw = ImageDraw.Draw(img)
draw.rectangle([30, 20, 100, 90], fill=220)       # kotak terang
draw.ellipse([120, 30, 180, 90], fill=140)        # lingkaran abu-abu
img.save("lesson01/contoh_gambar.png")

# ---------------------------------------------------------------------------
# 2. GAMBAR = MATRIKS
#    Setiap pixel adalah satu angka 0-255.
# ---------------------------------------------------------------------------
arr = np.asarray(img, dtype=np.float64)
print("=== BENTUK MATRIKS GAMBAR ===")
print("shape (tinggi, lebar) :", arr.shape)
print("nilai minimum         :", arr.min())
print("nilai maksimum        :", arr.max())
print("rata-rata pixel       :", round(arr.mean(), 2))
print()
print("=== POTONGAN PIXEL (5x8 di kiri-atas) ===")
print(arr[:5, :8].astype(int))
print()

# ---------------------------------------------------------------------------
# 3. KONVOLUSI — inti dari "melihat"
#    Kita geser sebuah kernel (matriks kecil) ke seluruh gambar.
#    Kernel Sobel mendeteksi perubahan nilai yang tajam = tepi objek.
# ---------------------------------------------------------------------------
def konvolusi(gambar, kernel):
    """Konvolusi 2D 'valid' tanpa padding, memakai numpy murni."""
    kh, kw = kernel.shape
    h, w = gambar.shape
    hasil = np.zeros((h - kh + 1, w - kw + 1))
    for y in range(hasil.shape[0]):
        for x in range(hasil.shape[1]):
            potongan = gambar[y:y + kh, x:x + kw]
            hasil[y, x] = np.sum(potongan * kernel)
    return hasil

sobel_x = np.array([
    [-1, 0, 1],
    [-2, 0, 2],
    [-1, 0, 1],
], dtype=np.float64)

tepi = konvolusi(arr, sobel_x)
print("=== HASIL KONVOLUSI SOBEL (deteksi tepi vertikal) ===")
print("shape hasil :", tepi.shape)
print("nilai min   :", round(tepi.min(), 1))
print("nilai max   :", round(tepi.max(), 1))
print()

# ---------------------------------------------------------------------------
# 4. NORMALISASI ke 0-255 lalu simpan supaya bisa dilihat mata
# ---------------------------------------------------------------------------
tepi_abs = np.abs(tepi)
tepi_normal = (tepi_abs / tepi_abs.max() * 255).astype(np.uint8)
Image.fromarray(tepi_normal).save("lesson01/contoh_tepi.png")

print("Gambar dibuat:")
print("  lesson01/contoh_gambar.png  (asli)")
print("  lesson01/contoh_tepi.png    (hasil deteksi tepi)")
print()
print("Buka kedua file itu dan bandingkan.")
print("Yang tadinya 'kotak' dan 'lingkaran' sekarang jadi garis tepi.")
print()
print("CATATAN PENTING:")
print("- Model CV modern (CNN) memakai operasi konvolusi yang sama,")
print("  hanya jumlah kernel dan lapisannya ribuan, dan nilainya DIPELAJARI")
print("  otomatis dari data, bukan ditentukan manusia seperti Sobel ini.")
print("- Deteksi tepi = langkah paling dasar sebelum klasifikasi & deteksi objek.")
