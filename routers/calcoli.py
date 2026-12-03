from datetime import datetime
from fastapi import APIRouter, HTTPException, Request
from db import db_conn, estrai_dati, get_current_user

router = APIRouter()


def _to_int(val, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(str(val).replace(",", ".").strip()))
    except (ValueError, TypeError):
        return default


def _to_float(val, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(str(val).replace(",", ".").strip())
    except (ValueError, TypeError):
        return default


def _normalizza_riga_calcolo(row: dict) -> dict:
    item = dict(row)
    if "data_operazione" not in item and "data" in item:
        item["data_operazione"] = item.get("data")
    if "data" not in item and "data_operazione" in item:
        item["data"] = item.get("data_operazione")
    if "importo_acconto" not in item and "importo" in item:
        item["importo_acconto"] = _to_float(item.get("importo"), 0.0)
    if "importo_saldo" not in item or item.get("importo_saldo") is None:
        item["importo_saldo"] = _to_float(item.get("importo_resta"), 0.0)
    if "tipo" not in item or not item.get("tipo"):
        item["tipo"] = "nuovo"
    return item


def _calcola_conteggi_per_tipo(righe: list) -> dict:
    """Calcola conteggi, importi e crediti per tipo e stato saldo."""
    nuovi = 0
    rinnovi = 0
    omaggi = 0
    importo_nuovi = 0.0
    importo_rinnovi = 0.0
    importo_omaggi = 0.0
    crediti_dati = 0.0
    crediti_omaggi = 0.0
    crediti_da_saldare = 0.0
    crediti_saldati = 0.0

    for r in righe:
        tipo = str(r.get("tipo") or "").strip().lower()
        importo = _to_float(
            r.get("importo")
            if r.get("importo") not in (None, "")
            else (r.get("importo_acconto") if r.get("importo_acconto") not in (None, "") else r.get("importo_saldo")),
            0.0,
        )

        cred_rich = _to_float(
            r.get("credito_richiesto")
            if r.get("credito_richiesto") not in (None, "")
            else r.get("num_credito_rich"),
            0.0,
        )
        cred_dato = _to_float(
            r.get("credito_dato")
            if r.get("credito_dato") not in (None, "")
            else r.get("num_credito_dato"),
            0.0,
        )
        cred_saldati_riga = _to_float(
            r.get("saldo_crediti")
            if r.get("saldo_crediti") not in (None, "")
            else (r.get("SaldoCrediti") if r.get("SaldoCrediti") not in (None, "") else r.get("num_credito_saldo")),
            0.0,
        )
        raw_resta = (
            r.get("credito_resta")
            if r.get("credito_resta") not in (None, "")
            else r.get("num_credito_dare")
        )
        if raw_resta is not None and str(raw_resta).strip() != "":
            cred_resta_riga = max(0.0, _to_float(raw_resta, 0.0))
        else:
            cred_resta_riga = max(0.0, cred_rich - cred_dato)

        if tipo == "nuovo":
            nuovi += 1
            importo_nuovi += importo
            crediti_dati += cred_dato if cred_dato > 0 else cred_rich
        elif tipo == "rinnovo":
            rinnovi += 1
            importo_rinnovi += importo
            crediti_dati += cred_dato if cred_dato > 0 else cred_rich
        elif tipo == "omaggio":
            omaggi += 1
            importo_omaggi += importo
            qta_omaggio = cred_dato if cred_dato > 0 else (cred_rich if cred_rich > 0 else 1.0)
            crediti_omaggi += qta_omaggio
        else:
            nuovi += 1
            importo_nuovi += importo
            crediti_dati += cred_dato if cred_dato > 0 else cred_rich

        crediti_da_saldare += cred_resta_riga
        crediti_saldati += cred_saldati_riga

    totale_crediti = crediti_dati + crediti_omaggi + crediti_saldati

    return {
        "nuovi": nuovi,
        "rinnovi": rinnovi,
        "omaggi": omaggi,
        "importo_nuovi": importo_nuovi,
        "importo_rinnovi": importo_rinnovi,
        "importo_omaggi": importo_omaggi,
        "crediti_dati": crediti_dati,
        "crediti_omaggi": crediti_omaggi,
        "crediti_da_saldare": crediti_da_saldare,
        "crediti_saldati": crediti_saldati,
        "totale_crediti": totale_crediti,
    }


def _estrai_righe_e_conteggi(cur, query: str, params: list):
    cur.execute(query, params)
    rows = cur.fetchall() or []
    righe = [_normalizza_riga_calcolo(dict(r)) for r in rows]
    totale = len(righe)
    conteggi = _calcola_conteggi_per_tipo(righe)
    return {
        "righe": righe,
        "items": righe,
        "totale": totale,
        "count": totale,
        **conteggi,
    }


def _esegui_query_calcoli(
    conn,
    nominativo: str = "",
    nominativo_da: str = "",
    nominativo_a: str = "",
    tipo: str = "",
    data_da: str = "",
    data_a: str = "",
    credito: str = "",
):
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.calcoli') AS tab")
        tab_row = cur.fetchone()
        tab_exists = bool(
            tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
        )
        if not tab_exists:
            return {
                "righe": [],
                "items": [],
                "totale": 0,
                "count": 0,
                "nuovi": 0,
                "rinnovi": 0,
                "omaggi": 0,
                "importo_nuovi": 0.0,
                "importo_rinnovi": 0.0,
                "importo_omaggi": 0.0,
                "crediti_dati": 0.0,
                "crediti_omaggi": 0.0,
                "crediti_da_saldare": 0.0,
                "crediti_saldati": 0.0,
                "totale_crediti": 0.0,
            }
        query = "SELECT * FROM calcoli WHERE 1=1"
        params = []
        if nominativo:
            query += " AND LOWER(COALESCE(nominativo::text, '')) = LOWER(%s)"
            params.append(nominativo.strip())
        if nominativo_da:
            query += " AND COALESCE(nominativo::text, '') >= %s"
            params.append(nominativo_da.strip())
        if nominativo_a:
            query += " AND COALESCE(nominativo::text, '') <= %s"
            params.append(nominativo_a.strip())
        if tipo:
            query += " AND LOWER(COALESCE(tipo::text, '')) = LOWER(%s)"
            params.append(tipo.strip())
        if credito:
            # Filtra se il calcolo è collegato a questo credito
            # (cerca nei campi più comuni che possono riferirsi al credito)
            query += """ AND (
                LOWER(COALESCE(numeraz_trans_crediti::text, '')) = LOWER(%s)
                OR LOWER(COALESCE(credito_richiesto::text, '')) = LOWER(%s)
                OR LOWER(COALESCE(numero_credito_saldo::text, '')) = LOWER(%s)
            )"""
            params.extend([credito.strip(), credito.strip(), credito.strip()])
        if data_da:
            query += " AND COALESCE(data::text, '') >= %s"
            params.append(data_da.strip())
        if data_a:
            query += " AND COALESCE(data::text, '') <= %s"
            params.append(data_a.strip())
        query += " ORDER BY id DESC"
        try:
            return _estrai_righe_e_conteggi(cur, query, params)
        except Exception:
            conn.rollback()
            with conn.cursor() as cur2:
                return _estrai_righe_e_conteggi(
                    cur2, "SELECT * FROM calcoli ORDER BY id DESC", []
                )


@router.get("/api/calcoli/lista")
def api_calcoli_lista(
    nominativo: str = "",
    nominativo_da: str = "",
    nominativo_a: str = "",
    tipo: str = "",
    data_da: str = "",
    data_a: str = "",
    credito: str = "",
    request: Request = None,
):
    get_current_user(request)
    conn = db_conn()
    try:
        dati = _esegui_query_calcoli(
            conn,
            nominativo=nominativo,
            nominativo_da=nominativo_da,
            nominativo_a=nominativo_a,
            tipo=tipo,
            data_da=data_da,
            data_a=data_a,
            credito=credito,
        )
        righe = dati["righe"]
        if nominativo or tipo or data_da or data_a or nominativo_da or nominativo_a or credito:
            filtrate = []
            for item in righe:
                if nominativo and str(item.get("nominativo") or " ").strip().lower() != nominativo.strip().lower():
                    continue
                if tipo and str(item.get("tipo") or " ").strip().lower() != tipo.strip().lower():
                    continue
                if credito:
                    cred_match = (
                        str(item.get("numeraz_trans_crediti") or "").strip().lower() == credito.strip().lower()
                        or str(item.get("credito_richiesto") or "").strip().lower() == credito.strip().lower()
                        or str(item.get("numero_credito_saldo") or "").strip().lower() == credito.strip().lower()
                    )
                    if not cred_match:
                        continue
                data_riga = str(item.get("data_operazione") or item.get("data") or " ")[:10]
                if data_da and data_riga and data_riga < data_da[:10]:
                    continue
                if data_a and data_riga and data_riga > data_a[:10]:
                    continue
                filtrate.append(item)
            righe = filtrate
        return righe
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore lettura lista calcoli: {e}")
    finally:
        conn.close()


@router.get("/api/calcoli")
@router.get("/api/lista_calcoli")
def api_calcoli(
    nominativo: str = "",
    nominativo_da: str = "",
    nominativo_a: str = "",
    tipo: str = "",
    data_da: str = "",
    data_a: str = "",
    credito: str = "",
    request: Request = None,
):
    get_current_user(request)
    conn = db_conn()
    try:
        return _esegui_query_calcoli(
            conn,
            nominativo=nominativo,
            nominativo_da=nominativo_da,
            nominativo_a=nominativo_a,
            tipo=tipo,
            data_da=data_da,
            data_a=data_a,
            credito=credito,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore lettura calcoli: {e}")
    finally:
        conn.close()


@router.post("/api/calcoli")
async def api_calcoli_crea(request: Request):
    get_current_user(request)
    try:
        raw_body = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    d = estrai_dati(raw_body)
    nominativo = str(d.get("nominativo") or "").strip()
    data_val = str(d.get("data") or d.get("data_operazione") or datetime.now().strftime("%Y-%m-%d")).strip()
    importo = _to_float(d.get("importo"), 0.0)
    note = str(d.get("note") or "").strip()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO calcoli (nominativo, data, importo, note, creato_il)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (nominativo, data_val, importo, note, datetime.now().isoformat()),
            )
            row = cur.fetchone()
            record_id = row["id"] if isinstance(row, dict) else (row[0] if row else None)
        conn.commit()
        return {"ok": True, "id": record_id}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore salvataggio calcolo: {e}")
    finally:
        conn.close()


@router.delete("/api/calcoli/{id}")
def api_calcoli_elimina(id: int, request: Request):
    get_current_user(request)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM calcoli WHERE id = %s", (int(id),))
        conn.commit()
        return {"ok": True}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore cancellazione calcolo: {e}")
    finally:
        conn.close()
