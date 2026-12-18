"""
CLI tunggal: python -m onprem_ai <perintah>

  serve        jalankan API (uvicorn)
  ingest       bangun index hybrid, opsional isi Qdrant (--qdrant)
  train-nlp    latih model klasifikasi
  predict      klasifikasi satu teks
  db migrate   buat/ubah skema + seed metadata dokumen
  user ...     kelola akun (create/list/disable/password)
  maintenance  perawatan terjadwal (audit-retention, session-retention)
  mcp          jalankan MCP server (stdio/HTTP) untuk agen lokal
"""

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from onprem_ai import __version__, settings


def _password_diminta(email):
    dari_env = os.environ.get("ONPREM_USER_PASSWORD")
    if dari_env:
        return dari_env
    if not sys.stdin.isatty():
        raise SystemExit(
            "Password tidak bisa ditanyakan di sesi non-interaktif. "
            "Set ONPREM_USER_PASSWORD (atau jalankan di terminal)."
        )
    print(f"Membuat password untuk {email}")
    pertama = getpass.getpass("Password   : ")
    kedua = getpass.getpass("Ulangi     : ")
    if pertama != kedua:
        raise SystemExit("Password tidak sama.")
    return pertama


def cmd_serve(args):
    import uvicorn

    print(f"API     : http://{args.host}:{args.port}")
    print(f"Swagger : http://{args.host}:{args.port}/docs")
    uvicorn.run(
        "onprem_ai.api.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )
    return 0


def cmd_ingest(args):
    from onprem_ai.rag import acl, store
    from onprem_ai.rag.ingest import bangun_index, daftar_tenant

    tenant_arg = getattr(args, "tenant", None)
    daftar = [tenant_arg] if tenant_arg else daftar_tenant()
    if settings.DATABASE_URL:
        try:
            from onprem_ai.db import repository

            for tenant in daftar:
                acl.set_tier_map(repository.dokumen_tier(tenant), tenant)
            print("Kebijakan tier : PostgreSQL (tabel document)")
        except Exception as exc:  # noqa: BLE001
            print(f"Kebijakan tier : statis ({exc.__class__.__name__})")
    else:
        print("Kebijakan tier : statis (DATABASE_URL kosong)")

    bangun_index(tenant_arg)
    if args.qdrant:
        store.bangun(paksa=args.paksa)
        store.tutup()
    else:
        print("\nIndex numpy selesai. Untuk vector store + ACL:")
        print("  python -m onprem_ai ingest --qdrant")
    return 0


def cmd_train_nlp(args):
    from onprem_ai.nlp.train import main

    main()
    return 0


def cmd_predict(args):
    from onprem_ai.nlp.predict import main

    return main(args.teks)


def cmd_db(args):
    if args.aksi != "migrate":
        raise SystemExit("Perintah db yang tersedia: migrate")
    from onprem_ai.db.migrate import main

    return main()


def cmd_compliance(args):
    from onprem_ai.compliance import rules as rules_mod
    from onprem_ai.compliance import service as compliance

    if args.aksi == "rules":
        aturan = rules_mod.muat_rules()
        if not aturan:
            print(f"Belum ada aturan di {settings.COMPLIANCE_RULES_PATH}")
            return 0
        print(f"{'id':16s} {'severity':9s} sumber")
        for r in aturan:
            print(f"{r['id']:16s} {r.get('severity', 'medium'):9s} {r['source_file']}")
        return 0

    if args.file:
        teks = Path(args.file).read_text(encoding="utf-8")
    elif args.teks:
        teks = args.teks
    else:
        raise SystemExit("Isi --file <path> atau --teks <teks>.")

    hasil = compliance.periksa(teks, args.tier)
    print(json.dumps(hasil, indent=2, ensure_ascii=False))
    return 0 if hasil["ringkasan"]["violation"] == 0 else 2


def cmd_mcp(args):
    from onprem_ai import settings
    from onprem_ai.mcp_server import main as mcp_main

    mcp_main(
        [
            "--transport",
            args.transport,
            "--host",
            args.host or settings.MCP_HTTP_HOST,
            "--port",
            str(args.port or settings.MCP_HTTP_PORT),
        ]
    )
    return 0


def cmd_maintenance(args):
    from onprem_ai import maintenance

    if args.aksi == "session-retention":
        hasil = maintenance.bersihkan_sesi(args.days, apply=args.apply)
        if args.json:
            print(json.dumps(hasil, indent=2, ensure_ascii=False))
        elif hasil["diterapkan"]:
            print(f"Retensi sesi diterapkan: {hasil['terhapus']} baris dihapus.")
        else:
            print(
                f"Dry-run retensi sesi: {hasil['kandidat']} sesi basi. "
                "Tambahkan --apply untuk menghapus."
            )
        return 0
    if args.aksi != "audit-retention":
        raise SystemExit(
            "Perintah maintenance yang tersedia: audit-retention, session-retention"
        )
    hasil = maintenance.bersihkan_audit(
        args.days,
        apply=args.apply,
        tenant_id=args.tenant,
    )
    if args.json:
        print(json.dumps(hasil, indent=2, ensure_ascii=False))
    elif hasil["diterapkan"]:
        print(
            f"Retensi audit diterapkan: {hasil['terhapus']} baris dihapus "
            f"(batas {hasil['batas']})."
        )
    else:
        print(
            f"Dry-run retensi audit: {hasil['kandidat']} baris lebih lama dari "
            f"{hasil['batas']}. Tambahkan --apply untuk menghapus."
        )
    return 0


def cmd_user(args):
    from onprem_ai.auth import service as auth
    from onprem_ai.db import repository
    from onprem_ai.rag import acl

    if args.aksi == "create":
        password = _password_diminta(args.email)
        tenant = getattr(args, "tenant", acl.DEFAULT_TENANT)
        try:
            user = auth.buat_user(args.email, password, args.role, tenant)
        except auth.AuthError as exc:
            raise SystemExit(f"Gagal: {exc}") from exc
        print(
            f"User dibuat: {user['email']} "
            f"(role {user['role']}, tenant {user['tenant_id']}, id {user['id']})"
        )
        return 0

    if args.aksi == "list":
        baris = repository.daftar_user()
        if not baris:
            print("Belum ada user.")
            return 0
        print(f"{'id':>3}  {'email':32s} {'role':11s} {'tenant':14s} aktif")
        for u in baris:
            print(
                f"{u['id']:>3}  {u['email']:32s} {u['role']:11s} "
                f"{u['tenant_id']:14s} {u['is_active']}"
            )
        return 0

    if args.aksi == "disable":
        hasil = repository.set_aktif(args.email, False)
        if not hasil:
            raise SystemExit(f"User tidak ditemukan: {args.email}")
        repository.cabut_semua_sesi(hasil["id"])
        print(f"User dinonaktifkan dan semua sesinya dicabut: {hasil['email']}")
        return 0

    if args.aksi == "enable":
        hasil = repository.set_aktif(args.email, True)
        if not hasil:
            raise SystemExit(f"User tidak ditemukan: {args.email}")
        print(f"User diaktifkan: {hasil['email']}")
        return 0

    if args.aksi == "password":
        from onprem_ai.auth import passwords

        password = _password_diminta(args.email)
        try:
            auth.validasi_password(password)
        except auth.AuthError as exc:
            raise SystemExit(f"Gagal: {exc}") from exc
        hasil = repository.ganti_password(args.email, passwords.hash_password(password))
        if not hasil:
            raise SystemExit(f"User tidak ditemukan: {args.email}")
        repository.cabut_semua_sesi(hasil["id"])
        print(f"Password diganti, semua sesi lama dicabut: {hasil['email']}")
        return 0

    raise SystemExit(f"Perintah user tidak dikenal: {args.aksi}")


def bangun_parser():
    p = argparse.ArgumentParser(
        prog="onprem-ai",
        description="Asisten dokumen on-premise (RAG + ACL + klasifikasi).",
    )
    p.add_argument("--version", action="version", version=f"onprem-ai {__version__}")
    sub = p.add_subparsers(dest="perintah", required=True)

    s = sub.add_parser("serve", help="jalankan API HTTP")
    s.add_argument("--host", default=settings.HOST)
    s.add_argument("--port", type=int, default=settings.PORT)
    s.add_argument("--reload", action="store_true")
    s.set_defaults(func=cmd_serve)

    s = sub.add_parser("ingest", help="bangun index hybrid + Qdrant")
    s.add_argument("--qdrant", action="store_true", help="isi koleksi Qdrant")
    s.add_argument("--paksa", action="store_true", help="bangun ulang koleksi")
    s.add_argument(
        "--tenant",
        default=None,
        help="hanya tenant ini (default: default + semua folder data/docs/tenants/*)",
    )
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("train-nlp", help="latih model klasifikasi")
    s.set_defaults(func=cmd_train_nlp)

    s = sub.add_parser("predict", help="klasifikasi satu teks")
    s.add_argument("teks", nargs="*")
    s.set_defaults(func=cmd_predict)

    s = sub.add_parser("db", help="operasi database")
    s.add_argument("aksi", choices=["migrate"])
    s.set_defaults(func=cmd_db)

    s = sub.add_parser(
        "mcp", help="jalankan MCP server (stdio atau HTTP) untuk agen lokal"
    )
    s.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default="stdio",
    )
    s.add_argument("--host", default=None)
    s.add_argument("--port", type=int, default=None)
    s.set_defaults(func=cmd_mcp)

    s = sub.add_parser("compliance", help="periksa kepatuhan terhadap SOP")
    sc = s.add_subparsers(dest="aksi", required=True)
    sc.add_parser("rules").set_defaults(func=cmd_compliance)
    c = sc.add_parser("check", help="periksa satu laporan")
    c.add_argument("--file", help="path laporan (.txt/.md)")
    c.add_argument("--teks", help="laporan langsung di argumen")
    c.add_argument(
        "--tier",
        choices=["public", "restricted"],
        default="restricted",
        help="tier akses untuk memilih aturan (default: restricted)",
    )
    c.set_defaults(func=cmd_compliance)

    s = sub.add_parser("maintenance", help="perawatan terjadwal")
    sm = s.add_subparsers(dest="aksi", required=True)
    mr = sm.add_parser(
        "audit-retention", help="hitung/hapus audit_event melewati retensi"
    )
    mr.add_argument("--days", type=int, default=settings.AUDIT_RETENTION_DAYS)
    mr.add_argument("--tenant", default=None)
    mr.add_argument("--apply", action="store_true")
    mr.add_argument("--json", action="store_true")
    mr.set_defaults(func=cmd_maintenance)
    ms = sm.add_parser(
        "session-retention",
        help="hitung/hapus sesi kedaluwarsa/dicabut melewati retensi",
    )
    ms.add_argument("--days", type=int, default=30)
    ms.add_argument("--apply", action="store_true")
    ms.add_argument("--json", action="store_true")
    ms.set_defaults(func=cmd_maintenance)

    s = sub.add_parser("user", help="kelola akun")
    su = s.add_subparsers(dest="aksi", required=True)
    c = su.add_parser("create")
    c.add_argument("--email", required=True)
    c.add_argument(
        "--role",
        choices=["public", "restricted", "approver", "admin"],
        default="public",
    )
    c.add_argument("--tenant", default="default")
    c.set_defaults(func=cmd_user)
    su.add_parser("list").set_defaults(func=cmd_user)
    for nama in ("disable", "enable", "password"):
        d = su.add_parser(nama)
        d.add_argument("--email", required=True)
        d.set_defaults(func=cmd_user)

    return p


def main(argv=None):
    args = bangun_parser().parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
