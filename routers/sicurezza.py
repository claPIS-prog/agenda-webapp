import os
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


@router.get("/api/utilita/backup")
def backup_database():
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

        payload = {
            "app": "AgendaGest",
            "tipo": "backup_completo_bot",
            "esportato_il": datetime.now(timezone.utc).isoformat(),
            "tabelle_count": len(tables),
            "record_totali": sum(conteggi.values()),
            "conteggi_tabelle": conteggi,
            "dati": tabelle_dati,
        }

        filename = f"agendagest_backup_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json"
        return JSONResponse(
            content=payload,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Errore backup database: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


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