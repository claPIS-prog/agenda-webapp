from typing import Optional
from fastapi import APIRouter, Request, Query
from db import db_conn

router = APIRouter()


def _resolve_telegram_id(request: Request, explicit_id: Optional[str] = None) -> str:
    if explicit_id and str(explicit_id).strip():
        return str(explicit_id).strip()
    for key in ("telegram_id", "user_id", "tg_id", "id"):
        val = request.query_params.get(key)
        if val and str(val).strip():
            return str(val).strip()
        hdr = request.headers.get(f"X-{key.replace('_', '-')}")
        if hdr and str(hdr).strip():
            return str(hdr).strip()
    return ""


def _lookup_amico(cur, tg_id: str) -> dict:
    if not tg_id:
        return {"autorizzato": False, "telegram_id": "", "nominativo": "Utente", "motivo": "ID mancante"}
    try:
        cur.execute(
            """
            SELECT *
            FROM amici
            WHERE CAST(telegram_id AS TEXT) = %s
            LIMIT 1;
            """,
            (tg_id,),
        )
        row = cur.fetchone()
    except Exception:
        row = None

    if not row:
        return {"autorizzato": False, "telegram_id": tg_id, "nominativo": f"ID {tg_id}", "motivo": "Amico non trovato"}

    if not isinstance(row, dict):
        cols = [d[0] for d in cur.description]
        row = dict(zip(cols, row))

    nominativo = (
        row.get("nominativo")
        or row.get("nome")
        or row.get("username")
        or f"ID {tg_id}"
    )
    stato = str(row.get("stato") or "attivo").strip().lower()
    if stato in ("bloccato", "sospeso", "disattivo", "scaduto", "revocato"):
        return {"autorizzato": False, "telegram_id": tg_id, "nominativo": nominativo, "motivo": f"Stato {stato}"}

    return {"autorizzato": True, "telegram_id": tg_id, "nominativo": nominativo, "motivo": "OK"}


@router.get("/api/scadenziario")
@router.get("/api/scadenziario/personale")
def api_scadenziario_personale(
    request: Request,
    telegram_id: Optional[str] = Query(default=None),
    user_id: Optional[str] = Query(default=None),
):
    resolved_id = _resolve_telegram_id(request, telegram_id or user_id)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            auth = _lookup_amico(cur, resolved_id)
            if not auth["autorizzato"]:
                return {
                    "autorizzato": False,
                    "telegram_id": auth["telegram_id"],
                    "nominativo": auth["nominativo"],
                    "messaggio": "Accesso allo scadenzario non consentito.",
                    "items": [],
                }
            return {
                "autorizzato": True,
                "telegram_id": auth["telegram_id"],
                "nominativo": auth["nominativo"],
                "messaggio": "OK",
                "items": [],
            }
    finally:
        try:
            conn.close()
        except Exception:
            pass