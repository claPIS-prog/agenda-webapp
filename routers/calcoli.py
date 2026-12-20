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


def _data_to_iso(val) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    if not s or s == "-":
        return ""
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    if len(s) >= 10 and s[2] == "/" and s[5] == "/":
        parts = s[:10].split("/")
        if len(parts) == 3:
            return f"{parts[2]}-{parts[1]}-{parts[0]}"
    return s[:10]


def _assicura_colonne_calcoli(cur):
    colonne = [
        ("nominativo", "TEXT"),
        ("reseller", "TEXT"),
        ("procuratore", "TEXT"),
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
        ("saldo_crediti", "REAL DEFAULT 0"),
        ("rinnovo_id", "INTEGER"),
    ]
    for col, typ in colonne:
        try:
            cur.execute(f"ALTER TABLE calcoli ADD COLUMN IF NOT EXISTS {col} {typ}")
        except Exception:
            pass


def _estrai_campo_ruolo(d: dict, chiavi: list) -> str:
    for k in chiavi:
        v = d.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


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
    item["reseller"] = _estrai_campo_ruolo(
        item, ["reseller", "reseller_nome", "nome_reseller", "rivenditore", "agente"]
    )
    item["procuratore"] = _estrai_campo_ruolo(
        item, ["procuratore", "procuratore_nome", "nome_procuratore", "referente"]
    )
    return item


def _calcola_conteggi_per_tipo(righe: list) -> dict:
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
            else (
                r.get("importo_acconto")
                if r.get("importo_acconto") not in (None, "")
                else r.get("importo_saldo")
            ),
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
            else (
                r.get("SaldoCrediti")
                if r.get("SaldoCrediti") not in (None, "")
                else r.get("num_credito_saldo")
            ),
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
        "importo_nuovi": round(importo_nuovi, 2),
        "importo_rinnovi": round(importo_rinnovi, 2),
        "importo_omaggi": round(importo_omaggi, 2),
        "crediti_dati": crediti_dati,
        "crediti_omaggi": crediti_omaggi,
        "crediti_da_saldare": crediti_da_saldare,
        "crediti_saldati": crediti_saldati,
        "totale_crediti": totale_crediti,
    }


def _filtra_righe(
    righe: list,
    nominativo: str = "",
    nominativo_da: str = "",
    nominativo_a: str = "",
    reseller: str = "",
    procuratore: str = "",
    tipo: str = "",
    data_da: str = "",
    data_a: str = "",
    credito: str = "",
) -> list:
    nom_l = (nominativo or "").strip().lower()
    nom_da = (nominativo_da or "").strip().lower()
    nom_a = (nominativo_a or "").strip().lower()
    res_l = (reseller or "").strip().lower()
    proc_l = (procuratore or "").strip().lower()
    tipo_l = (tipo or "").strip().lower()
    cred_l = (credito or "").strip().lower()
    iso_da = _data_to_iso(data_da)
    iso_a = _data_to_iso(data_a)

    filtrate = []
    for item in righe:
        nom_val = str(item.get("nominativo") or "").strip()
        if nom_l and nom_val.lower() != nom_l:
            continue
        if nom_da and nom_val.lower() < nom_da:
            continue
        if nom_a and nom_val.lower() > nom_a:
            continue

        res_val = str(item.get("reseller") or "").strip().lower()
        if res_l and res_val != res_l and res_l not in res_val:
            continue

        proc_val = str(item.get("procuratore") or "").strip().lower()
        if proc_l and proc_val != proc_l and proc_l not in proc_val:
            continue

        if tipo_l and str(item.get("tipo") or "").strip().lower() != tipo_l:
            continue
        if cred_l:
            cred_match = (
                str(item.get("numeraz_trans_crediti") or "").strip().lower() == cred_l
                or str(item.get("credito_richiesto") or "").strip().lower() == cred_l
                or str(item.get("numero_credito_saldo") or "").strip().lower() == cred_l
            )
            if not cred_match:
                continue

        iso_riga = _data_to_iso(item.get("data_operazione") or item.get("data") or "")
        if iso_da and iso_riga and iso_riga < iso_da:
            continue
        if iso_a and iso_riga and iso_riga > iso_a:
            continue

        filtrate.append(item)
    return filtrate


def _carica_mappa_nominativi(cur) -> dict:
    mappa = {}
    try:
        cur.execute("SELECT to_regclass('public.nominativi') AS tab")
        trow = cur.fetchone()
        if not (trow and (trow["tab"] if isinstance(trow, dict) else trow[0])):
            return mappa
        cur.execute("SELECT * FROM nominativi")
        for r in (cur.fetchall() or []):
            d = dict(r)
            nome = _estrai_campo_ruolo(d, ["nominativo", "nome", "cliente"])
            res = _estrai_campo_ruolo(
                d, ["reseller", "reseller_nome", "nome_reseller", "rivenditore", "agente"]
            )
            proc = _estrai_campo_ruolo(
                d, ["procuratore", "procuratore_nome", "nome_procuratore", "referente"]
            )
            info = {"reseller": res, "procuratore": proc}
            if d.get("id") is not None:
                mappa[f"id:{d['id']}"] = info
            if nome:
                mappa[f"nome:{nome.lower()}"] = info
    except Exception:
        pass
    return mappa


def _esegui_query_calcoli(
    conn,
    nominativo: str = "",
    nominativo_da: str = "",
    nominativo_a: str = "",
    reseller: str = "",
    procuratore: str = "",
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

        _assicura_colonne_calcoli(cur)
        mappa_nom = _carica_mappa_nominativi(cur)

        cur.execute("SELECT * FROM calcoli ORDER BY id DESC")
        rows = cur.fetchall() or []
        tutte = []
        for r in rows:
            item = _normalizza_riga_calcolo(dict(r))
            nom_l = str(item.get("nominativo") or "").strip().lower()
            nom_id = item.get("nominativo_id")
            info = None
            if nom_id is not None and f"id:{nom_id}" in mappa_nom:
                info = mappa_nom[f"id:{nom_id}"]
            elif f"nome:{nom_l}" in mappa_nom:
                info = mappa_nom[f"nome:{nom_l}"]
            if info and (not item["reseller"] or not item["procuratore"]):
                if not item["reseller"]:
                    item["reseller"] = info["reseller"]
                if not item["procuratore"]:
                    item["procuratore"] = info["procuratore"]
            tutte.append(item)

        try:
            cur.execute("""
                SELECT r.*,
                    COALESCE(
                        (SELECT n.nominativo FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1),
                        ''
                    ) as nominativo,
                    COALESCE(
                        (SELECT n.reseller FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1),
                        ''
                    ) as reseller,
                    COALESCE(
                        (SELECT n.procuratore FROM nominativi n WHERE n.id = r.nominativo_id LIMIT 1),
                        ''
                    ) as procuratore
                FROM rinnovi r
                ORDER BY r.id DESC
            """)
            rinnovi_rows = cur.fetchall() or []
            ids_gia_presenti = {
                _to_int(x.get("rinnovo_id")) for x in tutte if x.get("rinnovo_id") not in (None, "")
            }
            chiavi_gia_presenti = {
                (
                    str(x.get("nominativo") or "").strip().lower(),
                    _data_to_iso(x.get("data_operazione") or x.get("data") or ""),
                    _to_float(x.get("importo") or x.get("importo_acconto"), 0.0),
                )
                for x in tutte
            }
            for rr in rinnovi_rows:
                rd = dict(rr)
                rid = _to_int(rd.get("id"))
                nom_r = str(rd.get("nominativo") or "").strip()
                iso_r = _data_to_iso(rd.get("data_operazione") or rd.get("data") or "")
                imp_r = _to_float(
                    rd.get("importo") or rd.get("importo_acconto") or rd.get("importo_saldo"), 0.0
                )
                if rid and rid in ids_gia_presenti:
                    continue
                if (nom_r.lower(), iso_r, imp_r) in chiavi_gia_presenti:
                    continue
                rd["rinnovo_id"] = rid
                tutte.append(_normalizza_riga_calcolo(rd))
        except Exception:
            pass

        righe = _filtra_righe(
            tutte,
            nominativo=nominativo,
            nominativo_da=nominativo_da,
            nominativo_a=nominativo_a,
            reseller=reseller,
            procuratore=procuratore,
            tipo=tipo,
            data_da=data_da,
            data_a=data_a,
            credito=credito,
        )
        totale = len(righe)
        conteggi = _calcola_conteggi_per_tipo(righe)
        return {
            "righe": righe,
            "items": righe,
            "totale": totale,
            "count": totale,
            **conteggi,
        }


@router.get("/api/calcoli/lista")
def api_calcoli_lista(
    nominativo: str = "",
    nominativo_da: str = "",
    nominativo_a: str = "",
    reseller: str = "",
    procuratore: str = "",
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
            reseller=reseller,
            procuratore=procuratore,
            tipo=tipo,
            data_da=data_da,
            data_a=data_a,
            credito=credito,
        )
        return dati["righe"]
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
    reseller: str = "",
    procuratore: str = "",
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
            reseller=reseller,
            procuratore=procuratore,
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
    reseller = str(d.get("reseller") or "").strip()
    procuratore = str(d.get("procuratore") or "").strip()
    data_val = str(
        d.get("data") or d.get("data_operazione") or datetime.now().strftime("%Y-%m-%d")
    ).strip()
    importo = _to_float(d.get("importo"), 0.0)
    note = str(d.get("note") or "").strip()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _assicura_colonne_calcoli(cur)
            cur.execute(
                """
                INSERT INTO calcoli (nominativo, reseller, procuratore, data, data_operazione, importo, note, creato_il)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    nominativo,
                    reseller,
                    procuratore,
                    data_val,
                    data_val,
                    importo,
                    note,
                    datetime.now().isoformat(),
                ),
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