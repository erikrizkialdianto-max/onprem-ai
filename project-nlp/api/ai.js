/* Contoh endpoint serverless (Vercel) untuk menyambung model ke dashboard.

   Model Python TIDAK bisa jalan langsung di Node. Jadi arsitekturnya:
     browser -> /api/ai (file ini) -> service Python (serve.py di-deploy) -> model

   Set Environment Variable di Vercel:
     AI_SERVICE_URL = https://alamat-service-python-kamu

   File ini cukup disalin ke folder api/ pada proyek bd-dashboard.
*/

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    res.status(405).json({ ok: false, error: 'Gunakan POST' });
    return;
  }

  const teks = String((req.body && req.body.teks) || '').trim();
  if (!teks) {
    res.status(400).json({ ok: false, error: "field 'teks' wajib diisi" });
    return;
  }

  const base = process.env.AI_SERVICE_URL;
  if (!base) {
    res.status(500).json({ ok: false, error: 'AI_SERVICE_URL belum diset' });
    return;
  }

  try {
    const upstream = await fetch(base.replace(/\/$/, '') + '/predict', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ teks }),
    });
    const data = await upstream.json();
    res.status(upstream.ok ? 200 : 502).json(data);
  } catch (e) {
    res.status(502).json({ ok: false, error: 'Gagal menghubungi service AI: ' + e.message });
  }
}
