from datetime import datetime
from fastapi import APIRouter, Request, HTTPException, Query
from db import db_conn, get_current_user

router = APIRouter()


def _assicura_colonne_rinnovi(cur):
    colonne = [
        ("nominativo_id", "INTEGER"),
        ("data_operazione", "TEXT"),
        ("scadenza", "TEXT"),
        ("orario_scadenza", "TEXT"),
        ("tipo", "TEXT"),
        ("mesi", "INTEGER DEFAULT 1"),
        ("importo_acconto", "NUMERIC DEFAULT 0"),
        ("importo_saldo", "NUMERIC DEFAULT 0"),
        ("importo_resta", "NUMERIC DEFAULT 0"),
        ("saldato", "NUMERIC DEFAULT 0"),
        ("data_acconto", "TEXT"),
        ("data_saldo", "TEXT"),
        ("data_saldato", "TEXT"),
        ("num_credito_rich", "NUMERIC DEFAULT 0"),
        ("num_credito_dato", "NUMERIC DEFAULT 0"),
        ("num_credito_dare", "NUMERIC DEFAULT 0"),
        ("val_singolo_nc_rich", "NUMERIC DEFAULT 0"),
        ("val_nc_rich", "NUMERIC DEFAULT 0"),
        ("data_credito_rinnovo_rich", "TEXT"),
        ("data_credito_rinnovo_dato", "TEXT"),
        ("metodo_pagamento", "TEXT"),
        ("note", "TEXT"),
        ("importo", "NUMERIC DEFAULT 0"),
    ]
    for col, tipo in colonne:
        try:
            cur.execute(f"ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS {col} {tipo}")
        except Exception:
            pass


def _parse_data(val):
    if not val:
        return None
    s = str(val).strip()[:10]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _sincronizza_calcoli_da_rinnovo(cur, dati: dict, nominativo: str, rinnovo_id: int | None):
    cur.execute("SELECT to_regclass('public.calcoli') AS tab")
    tab_row = cur.fetchone()
    tab_exists = bool(tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0]))
    if not tab_exists:
        return

    for col, typ in [
        ("nominativo", "TEXT"),
        ("tipo", "TEXT"),
        ("data", "TEXT"),
        ("data_operazione", "TEXT"),
        ("scadenza", "TEXT"),
        ("importo", "REAL DEFAULT 0"),
        ("importo_acconto", "REAL DEFAULT 0"),
        ("importo_saldo", "REAL DEFAULT 0"),
        ("importo_resta", "REAL DEFAULT 0"),
        ("metodo_pagamento", "TEXT"),
        ("numeraz_trans_crediti", "TEXT"),
        ("credito_richiesto", "REAL DEFAULT 0"),
        ("credito_dato", "REAL DEFAULT 0"),
        ("credito_resta", "REAL DEFAULT 0"),
        ("rinnovo_id", "INTEGER"),
    ]:
        try:
            cur.execute(f"ALTER TABLE calcoli ADD COLUMN IF NOT EXISTS {col} {typ}")
        except Exception:
            pass

    tipo = (dati.get("tipo") or "rinnovo").strip().lower()
    data_op = (dati.get("data_operazione") or dati.get("data") or "").strip()
    scadenza = (dati.get("scadenza") or "").strip()
    metodo = (dati.get("metodo_pagamento") or dati.get("pagamento") or dati.get("modalita_pagamento") or "").strip()
    note = (dati.get("note") or "").strip()

    importo = dati.get("importo")
    if importo in (None, ""):
        importo = dati.get("importo_acconto") or dati.get("importo_saldo") or 0
    importo_acconto = dati.get("importo_acconto") if dati.get("importo_acconto") not in (None, "") else importo
    importo_saldo = dati.get("importo_saldo") if dati.get("importo_saldo") not in (None, "") else 0
    importo_resta = dati.get("importo_resta") if dati.get("importo_resta") not in (None, "") else importo_saldo

    cred_rich = dati.get("credito_richiesto") if dati.get("credito_richiesto") not in (None, "") else (dati.get("num_credito_rich") or 0)
    cred_dato = dati.get("credito_dato") if dati.get("credito_dato") not in (None, "") else (dati.get("num_credito_dato") or 0)
    cred_resta = dati.get("credito_resta") if dati.get("credito_resta") not in (None, "") else (dati.get("num_credito_dare") or 0)
    num_trans = dati.get("numeraz_trans_crediti") or dati.get("NumerazTransCrediti") or ""

    if rinnovo_id is not None:
        cur.execute("DELETE FROM calcoli WHERE rinnovo_id = %s", (rinnovo_id,))

    cur.execute(
        """
        INSERT INTO calcoli (
            nominativo, tipo, data, data_operazione, scadenza,
            importo, importo_acconto, importo_saldo, importo_resta,
            metodo_pagamento, numeraz_trans_crediti,
            credito_richiesto, credito_dato, credito_resta,
            note, creato_il, rinnovo_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            nominativo, tipo, data_op, data_op, scadenza,
            importo, importo_acconto, importo_saldo, importo_resta,
            metodo, num_trans,
            cred_rich, cred_dato, cred_resta,
            note, datetime.now().isoformat(), rinnovo_id,
        ),
    )


@router.get("/api/lista_rinnovi")
@router.get("/api/rinnovi")
def api_lista_rinnovi(request: Request):
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _assicura_colonne_rinnovi(cur)
            cur.execute("""
                SELECT
                    r.*,
                    COALESCE(
                        (SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1),
                        'ID:' || COALESCE(r.nominativo_id::text, '?')
                    ) as nominativo
                FROM rinnovi r
                ORDER BY r.id DESC
                LIMIT 300
            """)
            rows = cur.fetchall() or []
            result = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                rec = dict(row)
                rec["nominativo"] = rec.get("nominativo") or "N/D"
                for campo in (
                    "data_operazione", "scadenza", "data_acconto",
                    "data_saldo", "data_saldato",
                    "data_credito_rinnovo_rich", "data_credito_rinnovo_dato"
                ):
                    if rec.get(campo):
                        rec[campo] = str(rec[campo])[:10]
                rec.setdefault("tipo", "rinnovo")
                rec.setdefault("note", "")
                rec.setdefault("orario_scadenza", "")
                rec.setdefault("importo_acconto", 0)
                rec.setdefault("importo_saldo", 0)
                rec.setdefault("importo_resta", rec.get("importo_saldo", 0))
                rec.setdefault("saldato", 0)
                rec.setdefault("num_credito_rich", 0)
                rec.setdefault("num_credito_dato", 0)
                rec.setdefault("num_credito_dare", 0)
                rec.setdefault("val_nc_rich", 0)
                rec.setdefault("val_singolo_nc_rich", 0)
                rec.setdefault("metodo_pagamento", "")
                rec.setdefault("mesi", 1)
                result.append(rec)
            return result
    except Exception as e:
        print(f"[ERRORE lista_rinnovi] {e}")
        return []
    finally:
        try:
            conn.close()
        except Exception:
            pass


@router.post("/api/rinnovi")
async def api_rinnovi_crea(request: Request):
    return await _salva_rinnovo(request, item_id=None)


@router.put("/api/rinnovi/{item_id}")
@router.patch("/api/rinnovi/{item_id}")
async def api_rinnovi_aggiorna(item_id: int, request: Request):
    return await _salva_rinnovo(request, item_id=item_id)


async def _salva_rinnovo(request: Request, item_id: int | None):
    get_current_user(request)
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")

    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload
    if not dati:
        raise HTTPException(status_code=400, detail="Nessun dato ricevuto")

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _assicura_colonne_rinnovi(cur)

            campi = [
                "nominativo_id", "data_operazione", "scadenza", "orario_scadenza",
                "tipo", "mesi", "importo", "importo_acconto", "importo_saldo",
                "importo_resta", "saldato", "data_acconto", "data_saldo",
                "data_saldato", "num_credito_rich", "num_credito_dato",
                "num_credito_dare", "val_singolo_nc_rich", "val_nc_rich",
                "data_credito_rinnovo_rich", "data_credito_rinnovo_dato",
                "metodo_pagamento", "note"
            ]

            valori = {}
            for c in campi:
                if c in dati:
                    valori[c] = dati[c]

            if not valori.get("nominativo_id") and dati.get("nominativo"):
                cur.execute(
                    "SELECT id FROM nominativi WHERE LOWER(TRIM(nominativo)) = LOWER(TRIM(%s)) LIMIT 1",
                    (str(dati["nominativo"]),),
                )
                row_nom = cur.fetchone()
                if row_nom:
                    valori["nominativo_id"] = row_nom["id"] if isinstance(row_nom, dict) else row_nom[0]

            if not valori:
                raise HTTPException(status_code=400, detail="Nessun campo valido")

            if item_id is None:
                cols = list(valori.keys())
                placeholders = ", ".join(["%s"] * len(cols))
                cols_sql = ", ".join(cols)
                cur.execute(
                    f"INSERT INTO rinnovi ({cols_sql}) VALUES ({placeholders}) RETURNING *",
                    list(valori.values())
                )
            else:
                sets = ", ".join([f"{k} = %s" for k in valori.keys()])
                cur.execute(
                    f"UPDATE rinnovi SET {sets} WHERE id = %s RETURNING *",
                    list(valori.values()) + [item_id]
                )

            row = cur.fetchone()
            row_dict = dict(row) if row and isinstance(row, dict) else {}
            row_id = row_dict.get("id") if row_dict.get("id") is not None else item_id

            nom_txt = str(dati.get("nominativo") or "").strip()
            nom_id = valori.get("nominativo_id") or row_dict.get("nominativo_id")
            if not nom_txt and nom_id:
                cur.execute("SELECT nominativo FROM nominativi WHERE id = %s LIMIT 1", (nom_id,))
                nr = cur.fetchone()
                if nr:
                    nom_txt = str(nr["nominativo"] if isinstance(nr, dict) else nr[0]).strip()

            _sincronizza_calcoli_da_rinnovo(cur, dati, nom_txt or "N/D", row_id)
            conn.commit()
            if row_dict:
                return {"ok": True, **row_dict}
            return {"ok": True, "id": row_id}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore salvataggio rinnovo: {e}")
    finally:
        try:
            conn.close()
        except Exception:
            pass


@router.get("/api/scadenze")
def api_scadenze(request: Request, giorni_max: int | None = Query(default=None)):
    get_current_user(request)
    oggi = datetime.now().date()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _assicura_colonne_rinnovi(cur)
            cur.execute("""
                SELECT
                    r.id,
                    r.nominativo_id,
                    COALESCE(n.nominativo, 'ID:' || COALESCE(r.nominativo_id::text, '?')) AS nominativo,
                    r.data_operazione,
                    r.scadenza,
                    r.orario_scadenza,
                    COALESCE(r.tipo, 'rinnovo') AS tipo,
                    COALESCE(r.importo, 0) AS importo,
                    COALESCE(r.note, '') AS note
                FROM rinnovi r
                LEFT JOIN nominativi n ON n.id = r.nominativo_id
                WHERE r.scadenza IS NOT NULL AND TRIM(r.scadenza::text) <> ''
            """)
            rows = cur.fetchall() or []
            out = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                raw_date = r.get("scadenza")
                scad_date = _parse_data(raw_date)
                if not scad_date:
                    continue
                delta = (scad_date - oggi).days
                if giorni_max is not None and delta > giorni_max:
                    continue
                out.append({
                    "id": r.get("id"),
                    "nominativo_id": r.get("nominativo_id"),
                    "nominativo": r.get("nominativo"),
                    "data_operazione": str(r.get("data_operazione") or "")[:10],
                    "scadenza": str(raw_date)[:10],
                    "data_fine": str(raw_date)[:10],
                    "orario_scadenza": r.get("orario_scadenza") or "",
                    "tipo": r.get("tipo") or "rinnovo",
                    "importo": r.get("importo") if r.get("importo") is not None else 0,
                    "note": r.get("note") or "",
                    "scaduta": delta < 0,
                    "giorni": delta,
                    "_sort_date": scad_date,
                })
            out.sort(key=lambda x: x["_sort_date"])
            for item in out:
                item.pop("_sort_date", None)
            return out
    finally:
        try:
            conn.close()
        except Exception:
            pass


@router.get("/api/rinnovi/calcoli_lista")
def api_rinnovi_calcoli_lista(
    request: Request,
    nominativo: str = Query(""),
    tipo: str = Query(""),
    data_da: str = Query(""),
    data_a: str = Query("")
):
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            query = """
                SELECT r.*,
                    COALESCE(
                        (SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1),
                        ''
                    ) as nominativo
                FROM rinnovi r
                WHERE 1=1
            """
            params = []
            if nominativo:
                query += " AND COALESCE((SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1), '') ILIKE %s"
                params.append(f"%{nominativo}%")
            if tipo:
                query += " AND COALESCE(r.tipo, 'rinnovo') ILIKE %s"
                params.append(f"%{tipo}%")
            query += " ORDER BY r.id DESC"
            cur.execute(query, params)
            rows = cur.fetchall() or []

            d_da = _parse_data(data_da)
            d_a = _parse_data(data_a)

            result = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                d_op = _parse_data(row.get("data_operazione"))
                if d_da and d_op and d_op < d_da:
                    continue
                if d_a and d_op and d_op > d_a:
                    continue
                record = dict(row)
                for k in list(record.keys()):
                    if record[k] is None:
                        record[k] = "" if k not in ("id", "nominativo_id") else 0
                result.append(record)
            return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        try:
            conn.close()
        except Exception:
            pass