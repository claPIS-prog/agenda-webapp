from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

try:
    from db import db_conn
except Exception:
    db_conn = None

BASE_DIR = Path(__file__).resolve().parent.parent
router = APIRouter()


def _estrai_id(row: Any) -> int | None:
    if not row:
        return None
    if isinstance(row, dict):
        val = row.get("id")
        return int(val) if val is not None else None
    return int(row[0]) if row[0] is not None else None


def _ensure_schema(cur: Any) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS resellers (
            id SERIAL PRIMARY KEY,
            nominativo TEXT NOT NULL UNIQUE
        );
        """
    )
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS codice VARCHAR(50) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS ruolo VARCHAR(100) NOT NULL DEFAULT 'Reseller';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS telegram_id VARCHAR(64) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS telegram_username VARCHAR(100) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS telefono VARCHAR(50) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS whatsapp VARCHAR(50) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS email VARCHAR(255) NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_telegram BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_email BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_sms BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS canale_whatsapp BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS attivo BOOLEAN NOT NULL DEFAULT TRUE;")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS note TEXT NOT NULL DEFAULT '';")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();")
    cur.execute("ALTER TABLE resellers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();")


def _row_to_dict(r: Any) -> dict[str, Any]:
    if isinstance(r, dict):
        return {
            "id": r.get("id"),
            "nominativo": str(r.get("nominativo") or "").strip(),
            "codice": str(r.get("codice") or "").strip(),
            "ruolo": str(r.get("ruolo") or "Reseller").strip(),
            "telegram_id": str(r.get("telegram_id") or "").strip(),
            "telegram_username": str(r.get("telegram_username") or "").strip(),
            "telefono": str(r.get("telefono") or "").strip(),
            "whatsapp": str(r.get("whatsapp") or "").strip(),
            "email": str(r.get("email") or "").strip(),
            "canale_telegram": bool(r.get("canale_telegram", True)),
            "canale_email": bool(r.get("canale_email", True)),
            "canale_sms": bool(r.get("canale_sms", True)),
            "canale_whatsapp": bool(r.get("canale_whatsapp", True)),
            "attivo": bool(r.get("attivo", True)),
            "note": str(r.get("note") or "").strip(),
            "created_at": str(r.get("created_at") or ""),
            "updated_at": str(r.get("updated_at") or ""),
            "_source": "routers/resellers.py",
        }
    return {
        "id": r[0] if len(r) > 0 else None,
        "nominativo": str(r[1] or "").strip() if len(r) > 1 else "",
        "codice": str(r[2] or "").strip() if len(r) > 2 else "",
        "ruolo": str(r[3] or "Reseller").strip() if len(r) > 3 else "Reseller",
        "telegram_id": str(r[4] or "").strip() if len(r) > 4 else "",
        "telegram_username": str(r[5] or "").strip() if len(r) > 5 else "",
        "telefono": str(r[6] or "").strip() if len(r) > 6 else "",
        "whatsapp": str(r[7] or "").strip() if len(r) > 7 else "",
        "email": str(r[8] or "").strip() if len(r) > 8 else "",
        "canale_telegram": bool(r[9]) if len(r) > 9 else True,
        "canale_email": bool(r[10]) if len(r) > 10 else True,
        "canale_sms": bool(r[11]) if len(r) > 11 else True,
        "canale_whatsapp": bool(r[12]) if len(r) > 12 else True,
        "attivo": bool(r[13]) if len(r) > 13 else True,
        "note": str(r[14] or "").strip() if len(r) > 14 else "",
        "created_at": str(r[15] or "") if len(r) > 15 else "",
        "updated_at": str(r[16] or "") if len(r) > 16 else "",
        "_source": "routers/resellers.py",
    }


def _normalizza_dati(dati: dict[str, Any]) -> dict[str, Any]:
    nominativo = str(dati.get("nominativo") or dati.get("nome") or "").strip()
    codice = str(dati.get("codice") or "").strip()
    ruolo = str(dati.get("ruolo") or "Reseller").strip()
    telegram_id = str(dati.get("telegram_id") or "").strip()
    telegram_username = str(dati.get("telegram_username") or "").strip()
    telefono = str(dati.get("telefono") or "").strip()
    whatsapp = str(dati.get("whatsapp") or "").strip() or telefono
    email = str(dati.get("email") or "").strip()
    canale_telegram = bool(dati.get("canale_telegram", True))
    canale_email = bool(dati.get("canale_email", True))
    canale_sms = bool(dati.get("canale_sms", True))
    canale_whatsapp = bool(dati.get("canale_whatsapp", True))
    attivo = bool(dati.get("attivo", True))
    note = str(dati.get("note") or "").strip()
    return {
        "nominativo": nominativo,
        "codice": codice,
        "ruolo": ruolo,
        "telegram_id": telegram_id,
        "telegram_username": telegram_username,
        "telefono": telefono,
        "whatsapp": whatsapp,
        "email": email,
        "canale_telegram": canale_telegram,
        "canale_email": canale_email,
        "canale_sms": canale_sms,
        "canale_whatsapp": canale_whatsapp,
        "attivo": attivo,
        "note": note,
    }


@router.get("/reseller.html")
def pagina_reseller():
    percorso = BASE_DIR / "reseller.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="reseller.html non trovato.")
    return FileResponse(percorso)


@router.get("/api/resellers")
def lista_resellers(request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute(
                """
                SELECT id, nominativo, codice, ruolo, telegram_id, telegram_username,
                       telefono, whatsapp, email, canale_telegram, canale_email,
                       canale_sms, canale_whatsapp, attivo, note, created_at, updated_at
                FROM resellers
                ORDER BY id ASC;
                """
            )
            rows = cur.fetchall() or []
            conn.commit()
            data = [_row_to_dict(r) for r in rows]
            return JSONResponse(content=data, headers={"Cache-Control": "no-store"})
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore lettura resellers: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.post("/api/resellers")
async def crea_reseller(payload: dict, request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload
    d = _normalizza_dati(dati)
    if not d["nominativo"]:
        raise HTTPException(status_code=400, detail="Il campo Nominativo è obbligatorio.")

    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute(
                """
                SELECT id FROM resellers
                WHERE LOWER(TRIM(COALESCE(nominativo, ''))) = LOWER(%s)
                ORDER BY id ASC
                LIMIT 1;
                """,
                (d["nominativo"],),
            )
            esistente = cur.fetchone()
            esistente_id = _estrai_id(esistente)

            if esistente_id is not None:
                cur.execute(
                    """
                    UPDATE resellers SET
                        nominativo = %s,
                        codice = %s,
                        ruolo = %s,
                        telegram_id = %s,
                        telegram_username = %s,
                        telefono = %s,
                        whatsapp = %s,
                        email = %s,
                        canale_telegram = %s,
                        canale_email = %s,
                        canale_sms = %s,
                        canale_whatsapp = %s,
                        attivo = %s,
                        note = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    RETURNING id, nominativo, codice, ruolo, telegram_id, telegram_username,
                              telefono, whatsapp, email, canale_telegram, canale_email,
                              canale_sms, canale_whatsapp, attivo, note, created_at, updated_at;
                    """,
                    (
                        d["nominativo"],
                        d["codice"],
                        d["ruolo"],
                        d["telegram_id"],
                        d["telegram_username"],
                        d["telefono"],
                        d["whatsapp"],
                        d["email"],
                        d["canale_telegram"],
                        d["canale_email"],
                        d["canale_sms"],
                        d["canale_whatsapp"],
                        d["attivo"],
                        d["note"],
                        esistente_id,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO resellers (
                        nominativo, codice, ruolo, telegram_id, telegram_username,
                        telefono, whatsapp, email, canale_telegram, canale_email,
                        canale_sms, canale_whatsapp, attivo, note
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, nominativo, codice, ruolo, telegram_id, telegram_username,
                              telefono, whatsapp, email, canale_telegram, canale_email,
                              canale_sms, canale_whatsapp, attivo, note, created_at, updated_at;
                    """,
                    (
                        d["nominativo"],
                        d["codice"],
                        d["ruolo"],
                        d["telegram_id"],
                        d["telegram_username"],
                        d["telefono"],
                        d["whatsapp"],
                        d["email"],
                        d["canale_telegram"],
                        d["canale_email"],
                        d["canale_sms"],
                        d["canale_whatsapp"],
                        d["attivo"],
                        d["note"],
                    ),
                )

            row = cur.fetchone()
            conn.commit()
            record = _row_to_dict(row)
            return JSONResponse(
                content={"ok": True, "id": record.get("id"), "record": record},
                headers={"Cache-Control": "no-store"},
            )
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore salvataggio reseller: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.put("/api/resellers/{reseller_id}")
async def modifica_reseller(reseller_id: int, payload: dict, request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload
    d = _normalizza_dati(dati)
    if not d["nominativo"]:
        raise HTTPException(status_code=400, detail="Il campo Nominativo è obbligatorio.")

    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute(
                """
                UPDATE resellers SET
                    nominativo = %s,
                    codice = %s,
                    ruolo = %s,
                    telegram_id = %s,
                    telegram_username = %s,
                    telefono = %s,
                    whatsapp = %s,
                    email = %s,
                    canale_telegram = %s,
                    canale_email = %s,
                    canale_sms = %s,
                    canale_whatsapp = %s,
                    attivo = %s,
                    note = %s,
                    updated_at = NOW()
                WHERE id = %s
                RETURNING id, nominativo, codice, ruolo, telegram_id, telegram_username,
                          telefono, whatsapp, email, canale_telegram, canale_email,
                          canale_sms, canale_whatsapp, attivo, note, created_at, updated_at;
                """,
                (
                    d["nominativo"],
                    d["codice"],
                    d["ruolo"],
                    d["telegram_id"],
                    d["telegram_username"],
                    d["telefono"],
                    d["whatsapp"],
                    d["email"],
                    d["canale_telegram"],
                    d["canale_email"],
                    d["canale_sms"],
                    d["canale_whatsapp"],
                    d["attivo"],
                    d["note"],
                    int(reseller_id),
                ),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Reseller non trovato.")
            conn.commit()
            record = _row_to_dict(row)
            return JSONResponse(
                content={"ok": True, "id": record.get("id"), "record": record},
                headers={"Cache-Control": "no-store"},
            )
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore modifica reseller: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@router.delete("/api/resellers/{reseller_id}")
def elimina_reseller(reseller_id: int, request: Request):
    if db_conn is None:
        raise HTTPException(status_code=500, detail="Connessione database non disponibile.")
    conn = None
    try:
        conn = db_conn()
        with conn.cursor() as cur:
            _ensure_schema(cur)
            cur.execute("DELETE FROM resellers WHERE id = %s RETURNING id;", (int(reseller_id),))
            eliminato = cur.fetchone()
            if not eliminato:
                raise HTTPException(status_code=404, detail="Reseller non trovato.")
            conn.commit()
            return JSONResponse(
                content={"ok": True, "id": _estrai_id(eliminato)},
                headers={"Cache-Control": "no-store"},
            )
    except HTTPException:
        raise
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail=f"Errore cancellazione reseller: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
