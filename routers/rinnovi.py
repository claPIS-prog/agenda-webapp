from datetime import datetime
from fastapi import APIRouter, Request, HTTPException, Query
from db import db_conn, get_current_user

router = APIRouter()

# -----------------------------------------------------------------------------
# Helper: assicura colonne
# -----------------------------------------------------------------------------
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

# -----------------------------------------------------------------------------
# 1. LISTA RINNOVI
# -----------------------------------------------------------------------------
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
                if isinstance(row, dict):
                    rec = dict(row)
                else:
                    continue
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

# -----------------------------------------------------------------------------
# 2. CREA / AGGIORNA RINNOVO
# -----------------------------------------------------------------------------
@router.post("/api/rinnovi")
async def api_rinnovi_crea(request: Request):
    return await _salva_rinnovo(request, item_id=None)

@router.put("/api/rinnovi/{item_id}")
@router.patch("/api/rinnovi/{item_id}")
async def api_rinnovi_aggiorna(item_id: int, request: Request):
    return await _salva_rinnovo(request, item_id=item_id)

async def _salva_rinnovo(request: Request, item_id: int | None):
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
            conn.commit()
            if row and isinstance(row, dict):
                return {"ok": True, **dict(row)}
            return {"ok": True, "id": item_id}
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

# -----------------------------------------------------------------------------
# 3. SCADENZE
# -----------------------------------------------------------------------------
@router.get("/api/scadenze")
def api_scadenze(request: Request):
    get_current_user(request)
    oggi = datetime.now().date()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.id, r.scadenza, r.orario_scadenza, r.nominativo_id, n.nominativo, r.data_operazione
                FROM rinnovi r JOIN nominativi n ON n.id = r.nominativo_id ORDER BY r.scadenza ASC
            """)
            rows = cur.fetchall()
            out = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                raw_date = r.get("scadenza")
                scad_date = None
                if raw_date:
                    date_str = str(raw_date).strip()
                    if '/' in date_str:
                        try:
                            scad_date = datetime.strptime(date_str, "%d/%m/%Y").date()
                        except Exception:
                            pass
                    elif '-' in date_str:
                        try:
                            scad_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                        except Exception:
                            pass
                if not scad_date:
                    continue
                delta = (scad_date - oggi).days
                if delta <= 7:
                    out.append({
                        "id": r.get("id"),
                        "nominativo_id": r.get("nominativo_id"),
                        "nominativo": r.get("nominativo"),
                        "scadenza": raw_date,
                        "orario_scadenza": r.get("orario_scadenza", ""),
                        "scaduta": delta < 0,
                        "giorni": delta
                    })
            return out
    finally:
        conn.close()

# -----------------------------------------------------------------------------
# 4. CALCOLI LISTA
# -----------------------------------------------------------------------------
@router.get("/api/calcoli/lista")
def api_calcoli_lista(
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
            if data_da:
                query += " AND r.data_operazione >= %s"
                params.append(data_da)
            if data_a:
                query += " AND r.data_operazione <= %s"
                params.append(data_a)
            query += " ORDER BY r.id DESC"
            cur.execute(query, params)
            rows = cur.fetchall() or []
            result = []
            for row in rows:
                if isinstance(row, dict):
                    record = dict(row)
                    for k in list(record.keys()):
                        if record[k] is None:
                            record[k] = "" if k not in ("id", "nominativo_id") else 0
                    result.append(record)
            return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()