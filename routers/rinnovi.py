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
            numeraz_trans_crediti TEXT DEFAULT '',
            credito_richiesto NUMERIC(12, 2) DEFAULT 0,
            credito_dato NUMERIC(12, 2) DEFAULT 0,
            credito_resta NUMERIC(12, 2) DEFAULT 0,
            num_credito_rich NUMERIC(12, 2) DEFAULT 0,
            num_credito_dato NUMERIC(12, 2) DEFAULT 0,
            num_credito_dare NUMERIC(12, 2) DEFAULT 0,
            num_credito_saldo NUMERIC(12, 2) DEFAULT 0,
            numero_credito_saldo TEXT DEFAULT '',
            data_credito_rinnovo_rich TEXT DEFAULT '',
            data_credito_rinnovo_dato TEXT DEFAULT '',
            data_credito_saldo TEXT DEFAULT '',
            data_saldo TEXT DEFAULT '',
            note TEXT DEFAULT '',
            creato_il TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    alter_statements = [
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS nominativo_id INTEGER;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS tipo TEXT DEFAULT 'rinnovo';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS data_operazione TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS scadenza TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS orario_scadenza TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS mesi INTEGER DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS importo NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS importo_acconto NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS importo_saldo NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS modalita_pagamento TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS numeraz_trans_crediti TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS credito_richiesto NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS credito_dato NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS credito_resta NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS num_credito_rich NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS num_credito_dato NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS num_credito_dare NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS num_credito_saldo NUMERIC(12, 2) DEFAULT 0;",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS numero_credito_saldo TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS data_credito_rinnovo_rich TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS data_credito_rinnovo_dato TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS data_credito_saldo TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS data_saldo TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS note TEXT DEFAULT '';",
        "ALTER TABLE rinnovi ADD COLUMN IF NOT EXISTS creato_il TIMESTAMP DEFAULT CURRENT_TIMESTAMP;",
    ]
    for stmt in alter_statements:
        cur.execute(stmt)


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


def _primo_valore(merged: dict, chiavi: list, default=""):
    for k in chiavi:
        if k in merged and merged[k] is not None and str(merged[k]).strip() != "":
            return merged[k]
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
    data_operazione = str(_primo_valore(merged, ["data_operazione", "data"], "")).strip()
    scadenza = str(_primo_valore(merged, ["scadenza", "data_scadenza"], "")).strip()
    orario_scadenza = str(merged.get("orario_scadenza") or "").strip()
    mesi = _to_int(merged.get("mesi"), default=0)
    importo = _to_float(merged.get("importo"), default=0.0)
    importo_acconto = _to_float(
        _primo_valore(merged, ["importo_acconto", "acconto"], 0.0),
        default=0.0,
    )
    importo_saldo = _to_float(
        _primo_valore(merged, ["importo_saldo", "saldo", "importo_resta", "resta"], 0.0),
        default=0.0,
    )
    modalita_pagamento = str(_primo_valore(merged, ["modalita_pagamento", "metodo_pagamento", "pagamento"], "")).strip()

    numeraz_trans_crediti = str(
        _primo_valore(merged, ["numeraz_trans_crediti", "NumerazTransCrediti", "credito_id"], "")
    ).strip()
    cred_rich = _to_float(
        _primo_valore(merged, ["credito_richiesto", "num_credito_rich", "CreditoRichiesto", "creditorichiesto"], 0.0),
        default=0.0,
    )
    cred_dato = _to_float(
        _primo_valore(merged, ["credito_dato", "num_credito_dato", "CreditoDato", "creditodato"], 0.0),
        default=0.0,
    )
    cred_resta = _to_float(
        _primo_valore(
            merged,
            ["credito_resta", "num_credito_dare", "CreditoResta", "creditoresta"],
            max(0.0, cred_rich - cred_dato),
        ),
        default=max(0.0, cred_rich - cred_dato),
    )
    cred_saldo = _to_float(
        _primo_valore(merged, ["num_credito_saldo", "SaldoCrediti", "saldo_crediti"], 0.0),
        default=0.0,
    )
    numero_credito_saldo = str(
        _primo_valore(merged, ["numero_credito_saldo", "NumeroCreditoSaldo"], "")
    ).strip()
    data_cred_rich = str(
        _primo_valore(merged, ["data_credito_rinnovo_rich", "data_cred_richiesto", "DataCreditoRichiesto"], "")
    ).strip()
    data_cred_dato = str(
        _primo_valore(merged, ["data_credito_rinnovo_dato", "data_cred_dato", "DataCreditoDato"], "")
    ).strip()
    data_cred_saldo = str(
        _primo_valore(merged, ["data_credito_saldo", "DataCreditoSaldo"], "")
    ).strip()
    data_saldo = str(
        _primo_valore(merged, ["data_saldo", "DataSaldo", "data_credito_rinnovo_saldo"], data_cred_saldo)
    ).strip()

    note = str(_primo_valore(merged, ["note", "informazioni", "info", "informazioni_note"], "")).strip()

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
                    mesi, importo, importo_acconto, importo_saldo, modalita_pagamento,
                    numeraz_trans_crediti, credito_richiesto, credito_dato, credito_resta,
                    num_credito_rich, num_credito_dato, num_credito_dare, num_credito_saldo,
                    numero_credito_saldo, data_credito_rinnovo_rich, data_credito_rinnovo_dato,
                    data_credito_saldo, data_saldo, note
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s
                )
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
                    numeraz_trans_crediti,
                    cred_rich,
                    cred_dato,
                    cred_resta,
                    cred_rich,
                    cred_dato,
                    cred_resta,
                    cred_saldo,
                    numero_credito_saldo,
                    data_cred_rich,
                    data_cred_dato,
                    data_cred_saldo,
                    data_saldo,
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
# 0A. REGISTRA SALDO RINNOVO
# -----------------------------------------------------------------------------
@router.post("/api/saldo_rinnovi")
@router.post("/api/rinnovi_saldati")
@router.post("/api/rinnovi/saldo_credito")
async def api_registra_saldo_rinnovo(request: Request):
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {exc}") from exc

    data = payload if isinstance(payload, dict) else {}
    rinnovo_id = data.get("rinnovo_id")
    nominativo = str(data.get("nominativo") or "").strip()
    saldo_importo = _to_float(_primo_valore(data, ["SaldoImporto", "importo_saldo", "importo_resta"], 0.0), 0.0)
    saldo_crediti = _to_float(_primo_valore(data, ["SaldoCrediti", "num_credito_saldo", "saldo_crediti"], 0.0), 0.0)
    data_saldo = str(_primo_valore(data, ["data_credito_saldo", "data_saldo", "data_credito_rinnovo_saldo", "DataSaldo"], "")).strip()
    note = str(data.get("note") or "").strip()

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_rinnovi_table(cur)
            row = None
            if rinnovo_id is not None and str(rinnovo_id).strip() != "":
                cur.execute("SELECT * FROM rinnovi WHERE id = %s LIMIT 1;", (_to_int(rinnovo_id, 0),))
                row = cur.fetchone()
            if not row and nominativo:
                cur.execute(
                    """
                    SELECT r.*
                    FROM rinnovi r
                    LEFT JOIN nominativi n ON n.id = r.nominativo_id
                    WHERE LOWER(TRIM(COALESCE(n.nominativo, ''))) = LOWER(TRIM(%s))
                    ORDER BY r.id DESC
                    LIMIT 1;
                    """,
                    (nominativo,),
                )
                row = cur.fetchone()

            if not row:
                raise HTTPException(status_code=404, detail="Rinnovo di riferimento non trovato")

            d = row if isinstance(row, dict) else dict(zip([desc[0] for desc in cur.description], row))
            rid = d["id"]
            acc_att = _to_float(d.get("importo_acconto"), 0.0)
            imp_tot = max(_to_float(d.get("importo"), 0.0), acc_att + saldo_importo)
            nuovo_acc = acc_att + saldo_importo
            nuovo_saldo_imp = max(0.0, imp_tot - nuovo_acc)

            cred_rich = _to_float(_primo_valore(d, ["credito_richiesto", "num_credito_rich"], 0.0), 0.0)
            cred_dato_att = _to_float(_primo_valore(d, ["credito_dato", "num_credito_dato"], 0.0), 0.0)
            nuovo_cred_dato = cred_dato_att + saldo_crediti
            nuovo_cred_resta = max(0.0, cred_rich - nuovo_cred_dato)

            cur.execute(
                """
                UPDATE rinnovi
                SET
                    importo = %s,
                    importo_acconto = %s,
                    importo_saldo = %s,
                    credito_dato = %s,
                    credito_resta = %s,
                    num_credito_dato = %s,
                    num_credito_dare = %s,
                    num_credito_saldo = %s,
                    data_credito_saldo = %s,
                    data_saldo = %s,
                    note = %s
                WHERE id = %s;
                """,
                (
                    imp_tot,
                    nuovo_acc,
                    nuovo_saldo_imp,
                    nuovo_cred_dato,
                    nuovo_cred_resta,
                    nuovo_cred_dato,
                    nuovo_cred_resta,
                    saldo_crediti,
                    data_saldo,
                    data_saldo,
                    note,
                    rid,
                ),
            )
        conn.commit()
        return {"ok": True, "id": rid}
    except HTTPException:
        raise
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Errore registrazione saldo: {exc}") from exc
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
                    r.importo,
                    r.importo_acconto,
                    r.importo_saldo,
                    r.modalita_pagamento,
                    r.numeraz_trans_crediti,
                    r.credito_richiesto,
                    r.credito_dato,
                    r.credito_resta,
                    r.num_credito_rich,
                    r.num_credito_dato,
                    r.num_credito_dare,
                    r.num_credito_saldo,
                    r.numero_credito_saldo,
                    r.data_credito_rinnovo_rich,
                    r.data_credito_rinnovo_dato,
                    r.data_credito_saldo,
                    r.data_saldo
                FROM rinnovi r
                ORDER BY r.id DESC
                LIMIT 200
                """
            )
            rows = cur.fetchall()
            result = []
            for row in rows:
                if isinstance(row, dict):
                    d = row
                else:
                    cols = [desc[0] for desc in cur.description]
                    d = dict(zip(cols, row))

                cred_rich = _to_float(_primo_valore(d, ["credito_richiesto", "num_credito_rich"], 0), 0.0)
                cred_dato = _to_float(_primo_valore(d, ["credito_dato", "num_credito_dato"], 0), 0.0)
                cred_resta = _to_float(
                    _primo_valore(d, ["credito_resta", "num_credito_dare"], max(0.0, cred_rich - cred_dato)),
                    max(0.0, cred_rich - cred_dato),
                )
                cred_saldo = _to_float(_primo_valore(d, ["num_credito_saldo", "saldo_crediti"], 0), 0.0)

                rec = {
                    "id": d.get("id"),
                    "nominativo": d.get("nominativo") or "N/D",
                    "nominativo_id": d.get("nominativo_id"),
                    "data_operazione": str(d.get("data_operazione") or "")[:10],
                    "scadenza": str(d.get("scadenza") or "")[:10],
                    "tipo": d.get("tipo") or "rinnovo",
                    "note": d.get("note") or "",
                    "orario_scadenza": d.get("orario_scadenza") or "",
                    "importo": _to_float(d.get("importo"), 0),
                    "importo_acconto": _to_float(d.get("importo_acconto"), 0),
                    "importo_saldo": _to_float(d.get("importo_saldo"), 0),
                    "metodo_pagamento": d.get("modalita_pagamento") or "",
                    "modalita_pagamento": d.get("modalita_pagamento") or "",
                    "numeraz_trans_crediti": d.get("numeraz_trans_crediti") or "",
                    "credito_richiesto": cred_rich,
                    "credito_dato": cred_dato,
                    "credito_resta": cred_resta,
                    "num_credito_rich": cred_rich,
                    "num_credito_dato": cred_dato,
                    "num_credito_dare": cred_resta,
                    "num_credito_saldo": cred_saldo,
                    "SaldoCrediti": cred_saldo,
                    "numero_credito_saldo": d.get("numero_credito_saldo") or "",
                    "data_credito_rinnovo_rich": str(d.get("data_credito_rinnovo_rich") or "")[:10],
                    "data_credito_rinnovo_dato": str(d.get("data_credito_rinnovo_dato") or "")[:10],
                    "data_credito_saldo": str(d.get("data_credito_saldo") or "")[:10],
                    "data_saldo": str(d.get("data_saldo") or "")[:10],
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
