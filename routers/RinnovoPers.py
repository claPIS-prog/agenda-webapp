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
        return {
            "autorizzato": False,
            "telegram_id": "",
            "amico_id": None,
            "nominativo": "Utente",
            "motivo": "ID mancante",
        }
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
        return {
            "autorizzato": False,
            "telegram_id": tg_id,
            "amico_id": None,
            "nominativo": f"ID {tg_id}",
            "motivo": "Amico non trovato",
        }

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
        return {
            "autorizzato": False,
            "telegram_id": tg_id,
            "amico_id": row.get("id"),
            "nominativo": nominativo,
            "motivo": f"Stato {stato}",
        }

    return {
        "autorizzato": True,
        "telegram_id": tg_id,
        "amico_id": row.get("id"),
        "nominativo": nominativo,
        "motivo": "OK",
    }


def _carica_rinnovi_utente(cur, tg_id: str, nominativo: str, amico_id=None) -> list:
    items = []
    try:
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'rinnovi';")
        col_rows = cur.fetchall()
        cols = {
            (r["column_name"] if isinstance(r, dict) else r[0])
            for r in col_rows
        }
        if not cols:
            return []

        has_nominativi = False
        try:
            cur.execute("SELECT to_regclass('public.nominativi');")
            reg = cur.fetchone()
            has_nominativi = bool(reg and (reg[0] if not isinstance(reg, dict) else list(reg.values())[0]))
        except Exception:
            has_nominativi = False

        if has_nominativi and "nominativo_id" in cols and "nominativo" in cols:
            nom_expr = "COALESCE(NULLIF(TRIM(r.nominativo), ''), (SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1), 'Senza nominativo')"
        elif has_nominativi and "nominativo_id" in cols:
            nom_expr = "COALESCE((SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1), 'Senza nominativo')"
        elif "nominativo" in cols:
            nom_expr = "COALESCE(NULLIF(TRIM(r.nominativo), ''), 'Senza nominativo')"
        else:
            nom_expr = "'Senza nominativo'"

        id_expr = "r.id" if "id" in cols else "0"
        data_op_expr = "r.data_operazione" if "data_operazione" in cols else "''"
        scad_expr = "r.scadenza" if "scadenza" in cols else "''"
        ora_expr = "r.orario_scadenza" if "orario_scadenza" in cols else "''"
        tipo_expr = "COALESCE(r.tipo, 'rinnovo')" if "tipo" in cols else "'rinnovo'"
        imp_expr = "COALESCE(r.importo, 0)" if "importo" in cols else "0"
        acc_expr = "COALESCE(r.importo_acconto, 0)" if "importo_acconto" in cols else "0"
        sal_expr = "COALESCE(r.importo_saldo, 0)" if "importo_saldo" in cols else "0"
        pag_expr = "COALESCE(r.modalita_pagamento, '')" if "modalita_pagamento" in cols else "''"
        note_expr = "COALESCE(r.note, '')" if "note" in cols else "''"
        order_col = "r.id DESC" if "id" in cols else "1 DESC"

        where_clauses = []
        params = []

        if "telegram_id" in cols and tg_id:
            where_clauses.append("CAST(r.telegram_id AS TEXT) = %s")
            params.append(str(tg_id))

        if "user_id" in cols and tg_id:
            where_clauses.append("CAST(r.user_id AS TEXT) = %s")
            params.append(str(tg_id))

        if "amico_id" in cols and amico_id is not None:
            where_clauses.append("CAST(r.amico_id AS TEXT) = %s")
            params.append(str(amico_id))

        if nominativo and nominativo.strip() and not nominativo.strip().startswith("ID "):
            nom_pulito = nominativo.strip()
            if has_nominativi and "nominativo_id" in cols:
                where_clauses.append(
                    "LOWER(TRIM(COALESCE((SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1), ''))) = LOWER(TRIM(%s))"
                )
                params.append(nom_pulito)
            if "nominativo" in cols:
                where_clauses.append("LOWER(TRIM(COALESCE(r.nominativo, ''))) = LOWER(TRIM(%s))")
                params.append(nom_pulito)

        if not where_clauses:
            return []

        sql = f"""
            SELECT
                {id_expr} AS id,
                {nom_expr} AS nominativo,
                {data_op_expr} AS data_operazione,
                {scad_expr} AS scadenza,
                {ora_expr} AS orario_scadenza,
                {tipo_expr} AS tipo,
                {imp_expr} AS importo,
                {acc_expr} AS importo_acconto,
                {sal_expr} AS importo_saldo,
                {pag_expr} AS modalita_pagamento,
                {note_expr} AS note
            FROM rinnovi r
            WHERE ({ " OR ".join(where_clauses) })
            ORDER BY {order_col}
            LIMIT 200;
        """
        cur.execute(sql, params)
        rows = cur.fetchall()
        for r in rows:
            if not isinstance(r, dict):
                desc = [d[0] for d in cur.description]
                r = dict(zip(desc, r))
            items.append(
                {
                    "id": r.get("id"),
                    "nominativo": r.get("nominativo") or nominativo or f"ID {tg_id}",
                    "data_operazione": str(r.get("data_operazione") or "")[:10],
                    "scadenza": str(r.get("scadenza") or "")[:10],
                    "orario_scadenza": str(r.get("orario_scadenza") or ""),
                    "tipo": r.get("tipo") or "rinnovo",
                    "importo": r.get("importo") if r.get("importo") is not None else 0,
                    "importo_acconto": r.get("importo_acconto") if r.get("importo_acconto") is not None else 0,
                    "importo_saldo": r.get("importo_saldo") if r.get("importo_saldo") is not None else 0,
                    "modalita_pagamento": r.get("modalita_pagamento") or "",
                    "note": r.get("note") or "",
                }
            )
    except Exception:
        return []

    return items


@router.get("/api/RinnoviPers")
@router.get("/api/rinnovi_personali")
@router.get("/api/rinnovi/personali")
def api_rinnovi_personali(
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
                    "messaggio": "Accesso ai rinnovi personali non consentito.",
                    "items": [],
                }
            items = _carica_rinnovi_utente(
                cur,
                auth["telegram_id"],
                auth["nominativo"],
                auth.get("amico_id"),
            )
            return {
                "autorizzato": True,
                "telegram_id": auth["telegram_id"],
                "nominativo": auth["nominativo"],
                "messaggio": "OK",
                "items": items,
            }
    finally:
        try:
            conn.close()
        except Exception:
            pass
