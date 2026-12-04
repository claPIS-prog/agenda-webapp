import base64
import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import Any

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse

router = APIRouter()

DATABASE_URL = (
    os.environ.get("DATABASE_URL")
    or os.environ.get("POSTGRES_URL")
    or os.environ.get("DB_URL")
    or ""
)

BACKUP_EMAIL_TO = os.environ.get("BACKUP_EMAIL_TO") or "claudiopiscopo@gmail.com"
RESEND_API_KEY = os.environ.get("RESEND_API_KEY") or ""
RESEND_FROM = os.environ.get("RESEND_FROM") or "AgendaGest Backup <onboarding@resend.dev>"


def _get_connection():
    if not DATABASE_URL:
        raise HTTPException(
            status_code=500,
            detail="DATABASE_URL non configurata nell'ambiente.",
        )
    conn_str = DATABASE_URL
    if conn_str.startswith("postgres://"):
        conn_str = "postgresql://" + conn_str[len("postgres://") :]
    return psycopg2.connect(conn_str, cursor_factory=RealDictCursor)


def _list_public_tables(cur) -> list[str]:
    cur.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_type = 'BASE TABLE'
        ORDER BY table_name ASC
        """
    )
    rows = cur.fetchall()
    return [str(r["table_name"]) for r in rows if r.get("table_name")]


def _serialize_value(val: Any) -> Any:
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, time):
        return val.isoformat()
    if isinstance(val, Decimal):
        return float(val) if val % 1 else int(val)
    if isinstance(val, uuid.UUID):
        return str(val)
    if isinstance(val, (bytes, bytearray, memoryview)):
        return bytes(val).decode("utf-8", errors="replace")
    if isinstance(val, list):
        return [_serialize_value(v) for v in val]
    if isinstance(val, dict):
        return {str(k): _serialize_value(v) for k, v in val.items()}
    return val


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: _serialize_value(v) for k, v in row.items()}


def _build_backup_payload() -> tuple[dict[str, Any], str]:
    conn = None
    try:
        conn = _get_connection()
        with conn.cursor() as cur:
            tables = _list_public_tables(cur)
            tabelle_dati: dict[str, list[dict[str, Any]]] = {}
            conteggi: dict[str, int] = {}

            for tbl in tables:
                cur.execute(sql.SQL("SELECT * FROM {}").format(sql.Identifier("public", tbl)))
                raw_rows = cur.fetchall()
                serialized = [_serialize_row(dict(r)) for r in raw_rows]
                tabelle_dati[tbl] = serialized
                conteggi[tbl] = len(serialized)

        now_utc = datetime.now(timezone.utc)
        payload = {
            "app": "AgendaGest",
            "tipo": "backup_completo_bot",
            "esportato_il": now_utc.isoformat(),
            "tabelle_count": len(tables),
            "record_totali": sum(conteggi.values()),
            "conteggi_tabelle": conteggi,
            "dati": tabelle_dati,
        }
        filename = f"agendagest_backup_{now_utc.strftime('%Y%m%d_%H%M%S')}.json"
        return payload, filename
    finally:
        if conn is not None:
            conn.close()


def _invia_backup_email_http(payload: dict[str, Any], filename: str, destinatario: str) -> tuple[bool, str]:
    if not RESEND_API_KEY:
        return False, "Imposta RESEND_API_KEY su Render per inviare email via HTTPS."

    json_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    b64_content = base64.b64encode(json_bytes).decode("ascii")

    riepilogo_tabelle = "\n".join(
        f"- {tbl}: {cnt} record" for tbl, cnt in payload.get("conteggi_tabelle", {}).items()
    )
    testo_email = (
        f"Backup completo del database AgendaGest.\n"
        f"Data esportazione (UTC): {payload.get('esportato_il')}\n"
        f"Tabelle totali: {payload.get('tabelle_count')}\n"
        f"Record totali: {payload.get('record_totali')}\n\n"
        f"Dettaglio tabelle:\n{riepilogo_tabelle}\n\n"
        f"Il file JSON completo e' allegato a questa email."
    )

    body_req = json.dumps(
        {
            "from": RESEND_FROM,
            "to": [destinatario],
            "subject": f"[AgendaGest] Backup Completo Database - {filename}",
            "text": testo_email,
            "attachments": [
                {
                    "filename": filename,
                    "content": b64_content,
                }
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=body_req,
        headers={
            "Authorization": f"Bearer {RESEND_API_KEY}",
            "Content-Type": "application/json",
            "User-Agent": "AgendaGest/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            if 200 <= resp.status < 300:
                return True, f"Copia inviata a {destinatario}"
            return False, f"Risposta HTTP {resp.status} dal servizio email"
    except urllib.error.HTTPError as exc:
        err_detail = exc.read().decode("utf-8", errors="ignore")
        return False, f"Errore API email ({exc.code}): {err_detail[:180]}"
    except Exception as exc:
        return False, f"Invio email non riuscito: {exc}"


@router.get("/api/utilita/backup")
def backup_database(invia_email: bool = True):
    try:
        payload, filename = _build_backup_payload()
        email_ok = False
        email_msg = "Invio email disabilitato"

        if invia_email and BACKUP_EMAIL_TO:
            email_ok, email_msg = _invia_backup_email_http(payload, filename, BACKUP_EMAIL_TO)

        return JSONResponse(
            content=payload,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
                "X-Backup-Filename": filename,
                "X-Backup-Email-Sent": "1" if email_ok else "0",
                "X-Backup-Email-Status": email_msg.encode("ascii", errors="ignore").decode("ascii"),
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Errore backup database: {exc}") from exc


@router.post("/api/utilita/reset")
def reset_database(body: dict[str, Any] = Body(default={})):
    conferma = str((body or {}).get("conferma") or "").strip().upper()
    if conferma != "AZZERA":
        raise HTTPException(
            status_code=400,
            detail="Conferma non valida. Invia conferma='AZZERA' per procedere.",
        )

    conn = None
    try:
        conn = _get_connection()
        with conn.cursor() as cur:
            tables = _list_public_tables(cur)
            if not tables:
                conn.commit()
                return {
                    "ok": True,
                    "message": "Nessuna tabella trovata nello schema public.",
                    "tabelle_azzerate": [],
                }

            identifiers = [sql.Identifier("public", t) for t in tables]
            query = sql.SQL("TRUNCATE TABLE {} RESTART IDENTITY CASCADE").format(
                sql.SQL(", ").join(identifiers)
            )
            cur.execute(query)
        conn.commit()

        return {
            "ok": True,
            "message": "Database azzerato con successo.",
            "azzerato_il": datetime.now(timezone.utc).isoformat(),
            "tabelle_azzerate": tables,
        }
    except HTTPException:
        if conn is not None:
            conn.rollback()
        raise
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore azzeramento database: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()