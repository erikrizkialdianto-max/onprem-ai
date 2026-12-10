"""
Pembatas laju sederhana (token bucket) untuk permukaan MCP/HTTP.

Kenapa token bucket, bukan penghitung per menit: bucket memberi kelonggaran
burst singkat (mis. agen mengirim beberapa tool call berurutan) tetapi tetap
membatasi laju rata-rata. Implementasi ini lokal, thread-safe, dan tidak
memerlukan Redis; batasnya jelas: bila API dijalankan multi-proses, setiap
proses punya bucket sendiri. Untuk deployment multi-worker, ganti penyimpanan
state dengan Redis/PostgreSQL.

Batas jujur: pembatas ini melindungi dari penyalahgunaan kasar dan loop agen,
bukan dari penyerang terdistribusi dengan banyak kredensial.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class TokenBucket:
    rate_per_menit: float
    burst: int
    _isi: dict[str, float] = field(default_factory=dict)
    _waktu: dict[str, float] = field(default_factory=dict)
    _kunci: threading.Lock = field(default_factory=threading.Lock)
    _terakhir_pembersihan: float = 0.0

    def __post_init__(self):
        if self.rate_per_menit <= 0:
            raise ValueError("rate_per_menit harus > 0")
        if self.burst <= 0:
            raise ValueError("burst harus > 0")

    def _laju_per_detik(self) -> float:
        return self.rate_per_menit / 60.0

    def izinkan(self, kunci: str, sekarang: float | None = None) -> tuple[bool, float]:
        """Catat satu permintaan.

        Mengembalikan (diizinkan, tunggu_detik). `tunggu_detik` > 0 berarti
        permintaan ditolak dan klien sebaiknya mencoba lagi setelah itu.
        """
        sekarang = time.monotonic() if sekarang is None else sekarang
        with self._kunci:
            isi = self._isi.get(kunci, float(self.burst))
            terakhir = self._waktu.get(kunci, sekarang)
            isi = min(
                float(self.burst),
                isi + (sekarang - terakhir) * self._laju_per_detik(),
            )
            if isi < 1.0:
                butuh = (1.0 - isi) / self._laju_per_detik()
                self._isi[kunci] = isi
                self._waktu[kunci] = sekarang
                return False, max(butuh, 0.0)
            self._isi[kunci] = isi - 1.0
            self._waktu[kunci] = sekarang
            self._bersihkan(sekarang)
            return True, 0.0

    def _bersihkan(self, sekarang: float) -> None:
        # Buang kunci yang sudah penuh lagi supaya kamus tidak tumbuh tanpa
        # batas saat banyak token unik dicoba (mis. brute force).
        if sekarang - self._terakhir_pembersihan < 300:
            return
        self._terakhir_pembersihan = sekarang
        penuh = float(self.burst)
        mati = [
            k
            for k, v in self._isi.items()
            if v + (sekarang - self._waktu.get(k, sekarang)) * self._laju_per_detik()
            >= penuh
        ]
        for k in mati:
            self._isi.pop(k, None)
            self._waktu.pop(k, None)

    def reset(self) -> None:
        with self._kunci:
            self._isi.clear()
            self._waktu.clear()
            self._terakhir_pembersihan = 0.0
