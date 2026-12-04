from datetime import datetime
from fastapi import APIRouter, Request, HTTPException, Query
from db import db_conn, get_current_user

router = APIRouter()


def _ensure_rinnovi_table(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS rinnovi (
            id SERIAL PRIMARY KEY,
            nominativo_id INTEGER,
            tipo TEXT DEFAULT 'rinnovo',
            data_operazione TEXT DEFAULT '',
            scadenza TEXT DEFAULT '',
            orario_scadenza TEXT DEFAULT '',
            mesi INTEGER DEFAULT 0,
            importo NUMERIC(12, 2) DEFAULT 0,
            importo_acconto NUMERIC(12, 2) DEFAULT 0,
            importo_saldo NUMERIC(12, 2) DEFAULT 0,
            modalita_pagamento TEXT DEFAULT '',
            note TEXT DEFAULT '',
            creato_il TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS nominativo_id INTEGER;")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS tipo TEXT DEFAULT 'rinnovo';")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS data_operazione TEXT DEFAULT '';")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS scadenza TEXT DEFAULT '';")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS orario_scadenza TEXT DEFAULT '';")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS mesi INTEGER DEFAULT 0;")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS importo NUMERIC(12, 2) DEFAULT 0;")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS importo_acconto NUMERIC(12, 2) DEFAULT 0;")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS importo_saldo NUMERIC(12, 2) DEFAULT 0;")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS modalita_pagamento TEXT DEFAULT '';")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS note TEXT DEFAULT '';")
    cur.execute("ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS creato_il TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")


def _to_float(val, default: float = 0.0) -> float:
    if val is None or str(val).strip() == "":
        return default
    try:
        return float(str(val).replace(",", ".").strip())
    except ValueError:
        return default


def _to_int(val, default: int = 0) -> int:
    if val is None or str(val).strip() == "":
        return default
    try:
        return int(float(str(val).replace(",", ".").strip()))
    except ValueError:
        return default


# -----------------------------------------------------------------------------
# 0. SALVA NUOVO RINNOVO
# -----------------------------------------------------------------------------
@router.post("/api/rinnovi")
async def api_crea_rinnovo(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {exc}") from exc

    raw = payload if isinstance(payload, dict) else {}
    dati = raw.get("dati") if isinstance(raw.get("dati"), dict) else raw
    merged = {**raw, **(dati if isinstance(dati, dict) else {})}

    nominativo_id = merged.get("nominativo_id")
    if nominativo_id is not None and str(nominativo_id).strip() != "":
        nominativo_id = _to_int(nominativo_id, default=0) or None
    else:
        nominativo_id = None

    nominativo_testo = str(merged.get("nominativo") or "").strip()
    tipo = str(merged.get("tipo") or "rinnovo").strip()
    data_operazione = str(merged.get("data_operazione") or "").strip()
    scadenza = str(merged.get("scadenza") or "").strip()
    orario_scadenza = str(merged.get("orario_scadenza") or "").strip()
    mesi = _to_int(merged.get("mesi"), default=0)
    importo = _to_float(merged.get("importo"), default=0.0)
    importo_acconto = _to_float(
        merged.get("importo_acconto") if merged.get("importo_acconto") is not None else merged.get("acconto"),
        default=0.0,
    )
    importo_saldo = _to_float(
        merged.get("importo_saldo") if merged.get("importo_saldo") is not None else merged.get("saldo"),
        default=0.0,
    )
    modalita_pagamento = str(merged.get("modalita_pagamento") or "").strip()
    note = str(merged.get("note") or "").strip()

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_rinnovi_table(cur)
            if nominativo_id is None and nominativo_testo:
                try:
                    cur.execute(
                        "SELECT id FROM nominativi WHERE LOWER(TRIM(nominativo)) = LOWER(TRIM(%s)) LIMIT 1;",
                        (nominativo_testo,),
                    )
                    found = cur.fetchone()
                    if found:
                        nominativo_id = found["id"] if isinstance(found, dict) else found[0]
                except Exception:
                    pass

            cur.execute(
                """
                INSERT INTO rinnovi (
                    nominativo_id, tipo, data_operazione, scadenza, orario_scadenza,
                    mesi, importo, importo_acconto, importo_saldo, modalita_pagamento, note
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id;
                """,
                (
                    nominativo_id,
                    tipo,
                    data_operazione,
                    scadenza,
                    orario_scadenza,
                    mesi,
                    importo,
                    importo_acconto,
                    importo_saldo,
                    modalita_pagamento,
                    note,
                ),
            )
            inserted = cur.fetchone()
            new_id = inserted["id"] if isinstance(inserted, dict) else inserted[0]
        conn.commit()
        return {"ok": True, "id": new_id, "nominativo_id": nominativo_id}
    except HTTPException:
        raise
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Errore salvataggio rinnovo: {exc}") from exc
    finally:
        try:
            conn.close()
        except Exception:
            pass


# -----------------------------------------------------------------------------
# 0B. ELIMINA RINNOVO
# -----------------------------------------------------------------------------
@router.delete("/api/rinnovi/{rinnovo_id}")
@router.delete("/api/rinnovo/{rinnovo_id}")
def api_elimina_rinnovo(rinnovo_id: int):
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_rinnovi_table(cur)
            cur.execute("DELETE FROM rinnovi WHERE id = %s RETURNING id;", (rinnovo_id,))
            deleted = cur.fetchone()
            if not deleted:
                raise HTTPException(status_code=404, detail="Rinnovo non trovato")
        conn.commit()
        return {"ok": True, "deleted_id": rinnovo_id}
    except HTTPException:
        raise
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Errore cancellazione rinnovo: {exc}") from exc
    finally:
        try:
            conn.close()
        except Exception:
            pass


# -----------------------------------------------------------------------------
# 1. LISTA RINNOVI
# -----------------------------------------------------------------------------
@router.get("/api/lista_rinnovi")
def api_lista_rinnovi(request: Request):
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_rinnovi_table(cur)
            cur.execute(
                """
                SELECT
                    r.id,
                    COALESCE(
                        (SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1),
                        'ID:' || COALESCE(r.nominativo_id::text, '?')
                    ) as nominativo,
                    r.data_operazione,
                    r.scadenza,
                    COALESCE(r.tipo, 'rinnovo') as tipo,
                    r.note,
                    r.nominativo_id,
                    r.orario_scadenza,
                    r.importo_acconto,
                    r.importo_saldo
                FROM rinnovi r
                ORDER BY r.id DESC
                LIMIT 200
                """
            )
            rows = cur.fetchall()
            result = []
            for row in rows:
                if isinstance(row, dict):
                    rec = {
                        "id": row.get("id"),
                        "nominativo": row.get("nominativo") or "N/D",
                        "nominativo_id": row.get("nominativo_id"),
                        "data_operazione": str(row.get("data_operazione") or "")[:10],
                        "scadenza": str(row.get("scadenza") or "")[:10],
                        "tipo": row.get("tipo") or "rinnovo",
                        "note": row.get("note") or "",
                        "orario_scadenza": row.get("orario_scadenza") or "",
                        "importo_acconto": row.get("importo_acconto") or 0,
                        "importo_saldo": row.get("importo_saldo") or 0,
                        "num_credito_rich": row.get("num_credito_rich") or 0,
                        "num_credito_dato": row.get("num_credito_dato") or 0,
                        "num_credito_dare": row.get("num_credito_dare") or 0,
                        "val_nc_rich": row.get("val_nc_rich") or 0,
                        "val_singolo_nc_rich": row.get("val_singolo_nc_rich") or 0,
                    }
                else:
                    rec = {
                        "id": row[0],
                        "nominativo": row[1] or "N/D",
                        "data_operazione": str(row[2] or "")[:10],
                        "scadenza": str(row[3] or "")[:10],
                        "tipo": row[4] or "rinnovo",
                        "note": row[5] or "",
                        "nominativo_id": row[6],
                        "orario_scadenza": row[7] or "",
                        "importo_acconto": row[8] or 0,
                        "importo_saldo": row[9] or 0,
                        "num_credito_rich": 0,
                        "num_credito_dato": 0,
                        "num_credito_dare": 0,
                        "val_nc_rich": 0,
                        "val_singolo_nc_rich": 0,
                    }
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
# 2. SCADENZE
# -----------------------------------------------------------------------------
@router.get("/api/scadenze")
def api_scadenze(request: Request):
    get_current_user(request)
    oggi = datetime.now().date()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_rinnovi_table(cur)
            cur.execute(
                """
                SELECT r.id, r.scadenza, r.orario_scadenza, r.nominativo_id, n.nominativo, r.data_operazione
                FROM rinnovi r JOIN nominativi n ON n.id = r.nominativo_id ORDER BY r.scadenza ASC
                """
            )
            rows = cur.fetchall()
            out = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                raw_date = r.get("scadenza")
                scad_date = None
                if raw_date:
                    date_str = str(raw_date).strip()
                    if "/" in date_str:
                        try:
                            scad_date = datetime.strptime(date_str, "%d/%m/%Y").date()
                        except ValueError:
                            pass
                    elif "-" in date_str:
                        try:
                            scad_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                        except ValueError:
                            pass
                if not scad_date:
                    continue
                delta = (scad_date - oggi).days
                has_future_renewal = False
                for r2 in rows:
                    if not isinstance(r2, dict):
                        continue
                    if (
                        r2.get("nominativo_id") == r.get("nominativo_id")
                        and r2.get("data_operazione")
                        and str(r2.get("data_operazione")) > str(r.get("data_operazione"))
                    ):
                        r2_raw = r2.get("scadenza")
                        r2_date = None
                        if r2_raw:
                            r2_str = str(r2_raw).strip()
                            if "/" in r2_str:
                                try:
                                    r2_date = datetime.strptime(r2_str, "%d/%m/%Y").date()
                                except ValueError:
                                    pass
                            elif "-" in r2_str:
                                try:
                                    r2_date = datetime.strptime(r2_str, "%Y-%m-%d").date()
                                except ValueError:
                                    pass
                        if r2_date and r2_date > oggi:
                            has_future_renewal = True
                            break
                if has_future_renewal:
                    continue
                if delta <= 7:
                    out.append(
                        {
                            "id": r.get("id"),
                            "nominativo_id": r.get("nominativo_id"),
                            "nominativo": r.get("nominativo"),
                            "scadenza": raw_date,
                            "orario_scadenza": r.get("orario_scadenza", ""),
                            "scaduta": delta < 0,
                            "giorni": delta,
                        }
                    )
            return out
    finally:
        try:
            conn.close()
        except Exception:
            pass


# -----------------------------------------------------------------------------
# 3. LISTA CALCOLI
# -----------------------------------------------------------------------------
@router.get("/api/calcoli/lista")
def api_calcoli_lista(
    request: Request,
    nominativo: str = Query(""),
    tipo: str = Query(""),
    data_da: str = Query(""),
    data_a: str = Query(""),
):
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_rinnovi_table(cur)
            query = """
                SELECT
                    r.id,
                    COALESCE(
                        (SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1),
                        'ID:' || COALESCE(r.nominativo_id::text, '?')
                    ) as nominativo,
                    r.data_operazione,
                    r.scadenza,
                    COALESCE(r.tipo, 'rinnovo') as tipo,
                    r.note,
                    r.nominativo_id,
                    r.orario_scadenza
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
            query += " ORDER BY r.creato_il DESC NULLS LAST, r.id DESC"
            cur.execute(query, params)
            rows = cur.fetchall()
            result = []
            for row in rows:
                if isinstance(row, dict):
                    record = dict(row)
                else:
                    columns = [desc[0] for desc in cur.description]
                    record = dict(zip(columns, row))
                for k, v in list(record.items()):
                    if v is None:
                        if k in ("id", "nominativo_id"):
                            record[k] = 0
                        else:
                            record[k] = ""
                    elif k in ("data_operazione", "scadenza") and v:
                        record[k] = str(v)[:10]
                record.setdefault("importo_acconto", 0)
                record.setdefault("importo_saldo", 0)
                record.setdefault("num_credito_rich", 0)
                record.setdefault("num_credito_dato", 0)
                record.setdefault("num_credito_dare", 0)
                record.setdefault("val_nc_rich", 0)
                record.setdefault("val_singolo_nc_rich", 0)
                record.setdefault("orario_scadenza", "")
                result.append(record)
            return result
    except Exception as e:
        print(f"[ERRORE /api/calcoli/lista] {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        try:
            conn.close()
        except Exception:
            pass
