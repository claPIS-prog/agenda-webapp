import json
import os
import smtplib
import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal
from email.message import EmailMessage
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
SMTP_HOST = os.environ.get("SMTP_HOST") or "smtp.gmail.com"
SMTP_PORT = int(os.environ.get("SMTP_PORT") or "465")
SMTP_USER = os.environ.get("SMTP_USER") or "claudiopiscopo@gmail.com"
SMTP_PASS = os.environ.get("SMTP_PASS") or ""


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


def _invia_backup_email(payload: dict[str, Any], filename: str, destinatario: str) -> tuple[bool, str]:
    if not SMTP_USER or not SMTP_PASS:
        return False, "Variabili SMTP_USER / SMTP_PASS non impostate su Render."

    json_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    msg = EmailMessage()
    msg["Subject"] = f"[AgendaGest] Backup Completo Database - {filename}"
    msg["From"] = SMTP_USER
    msg["To"] = destinatario

    riepilogo_tabelle = "\n".join(
        f"- {tbl}: {cnt} record" for tbl, cnt in payload.get("conteggi_tabelle", {}).items()
    )
    msg.set_content(
        f"Backup completo del database AgendaGest.\n"
        f"Data esportazione (UTC): {payload.get('esportato_il')}\n"
        f"Tabelle totali: {payload.get('tabelle_count')}\n"
        f"Record totali: {payload.get('record_totali')}\n\n"
        f"Dettaglio tabelle:\n{riepilogo_tabelle}\n\n"
        f"Il file JSON completo è allegato a questa email."
    )
    msg.add_attachment(
        json_bytes,
        maintype="application",
        subtype="json",
        filename=filename,
    )

    try:
        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20) as server:
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as server:
                server.starttls()
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
        return True, f"Copia inviata a {destinatario}"
    except Exception as exc:
        return False, f"Invio email non riuscito: {exc}"


@router.get("/api/utilita/backup")
def backup_database(invia_email: bool = True):
    try:
        payload, filename = _build_backup_payload()
        email_ok = False
        email_msg = "Invio email disabilitato"

        if invia_email and BACKUP_EMAIL_TO:
            email_ok, email_msg = _invia_backup_email(payload, filename, BACKUP_EMAIL_TO)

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