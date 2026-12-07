"""Klasifikasi teks: TF-IDF + Logistic Regression."""

import joblib

from onprem_ai import settings

_cache = None


def muat_model():
    global _cache
    if _cache is None:
        if not settings.MODEL_NLP_PATH.exists():
            raise FileNotFoundError(
                f"Model NLP belum ada di {settings.MODEL_NLP_PATH}. "
                "Jalankan: python -m onprem_ai train-nlp"
            )
        _cache = joblib.load(settings.MODEL_NLP_PATH)
    return _cache


def klasifikasi(teks):
    """Kembalikan label, keyakinan, dan sebaran peluang semua kelas."""
    model = muat_model()
    label = model.predict([teks])[0]
    prob = model.predict_proba([teks])[0]
    kelas = list(model.named_steps["klasifikasi"].classes_)
    return {
        "label": str(label),
        "confidence": round(float(max(prob)), 4),
        "probabilities": {str(k): round(float(p), 4) for k, p in zip(kelas, prob)},
    }
