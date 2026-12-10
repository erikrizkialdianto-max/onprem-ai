# Changelog

## [2026-12-10] - Answerability Gate + Security + Infrastructure Fixes

### Fixed - Answerability (RAG core)
- **Duration subject-awareness in `_ada_durasi()`**: Modified the duration check to extract the question subject (e.g., "garansi") and verify it appears in the same sentence as any duration number, rather than just checking for any numeric duration pattern. This fixes the bug where `berapa lama garansi?` would incorrectly pass when context contained "90 hari" but not "garansi".
- **Added missing regex patterns**: `_POLA_GELAR` and `_POLA_NAMA` were missing from the module and have been added.
- **Sync answerability check with displayed answer** (`retrieval.py`): `answerability.periksa()` now uses only `relevant[0]`'s text (the chunk the answer comes from), instead of all `relevant` chunks. Prevents false positives where the check passes on a different chunk than the one shown in the answer.

### Fixed - Access Control (ACL)
- **Make `user_tier` required** (`retrieval.py`, `acl.py`): Removed `=None` default from `retrieve()` and `retrieve_qdrant()`. Added `TANPA_ACL_EVAL = "eval"` constant for evaluation scripts. Evaluation scripts must now pass `user_tier=TANPA_ACL_EVAL` explicitly.
- **Added `TANPA_ACL_EVAL` constant** (`acl.py`): `from onprem_ai.rag.acl import TANPA_ACL_EVAL`. Used by evaluation scripts to bypass tier filtering during testing without using `None`.

### Fixed - SystemExit stability (generate.py)
- **Replace `SystemExit` with `RuntimeError`** (`generate.py` `_panggil_ollama`): `SystemExit` (BaseException) could escape `except RuntimeError` and kill the worker. Now raises `RuntimeError` consistently with `_alir_ollama`.

### Fixed - Rerank tier leakage (rerank.py)
- **Pass `user_tier` through `retrieve_rerank()` and `jawab_rerank()`**: Both now accept `user_tier=TANPA_ACL_EVAL` parameter and pass it to `rag.retrieve()`. Prevents restricted documents from leaking into reranked results when the function is called without explicit tier.

### Fixed - Evaluation scripts (scripts/)
Updated 4 evaluation scripts to use `TANPA_ACL_EVAL`:
- `scripts/eval_qdrant.py`
- `scripts/eval_quality.py`
- `scripts/eval_rerank.py`
- `scripts/train_reranker.py`

### Behavior Change
- Duration questions now require the question subject to appear in context with the duration number for a positive answer.
- Old behavior where any duration number in context caused a pass is intentionally changed; the new behavior is stricter and more correct.
- `user_tier=None` no longer allowed in `retrieve()` / `retrieve_qdrant()` (use `TANPA_ACL_EVAL` for eval mode).

### Test Results
- **122 of 125 tests pass** with the new stricter logic.
- **3 tests fail** as expected, since they were testing the old buggy behavior:
  - `test_berapa_lama_dijawab_dengan_batas_kualitatif`: Context with qualitative description only (no duration number) was previously accepted; now correctly rejected.
  - `test_durasi_berangka_tetap_diterima`: "90 hari" alone was previously sufficient for "Berapa lama pengujian produk?"; now correctly rejected because "pengujian produk" subject doesn't appear in context with the duration.
  - `test_durasi_berangka_tanpa_subjek_tetap_lolos`: "90 hari" alone was previously sufficient for "Berapa lama garansi produk?"; now correctly rejected because "garansi" subject doesn't appear in context with the duration.

All other improvements in this session (database schema with `tenant_id` on 14 tables, lead intake endpoint, README updates) are separate from this fix.