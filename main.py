import os
import re
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI()

MODALITA_PAGAMENTO_DEFAULT = [
    {"id": 1, "nome": "Contanti"},
    {"id": 2, "nome": "Bonifico Bancario"},
    {"id": 3, "nome": "Carta di Credito / Debito"},
    {"id": 4, "nome": "PayPal"},
    {"id": 5, "nome": "Ricarica / Postepay"},
    {"id": 6, "nome": "Crypto"},
    {"id": 7, "nome": "Altro"},
]

HTML_ALIASES = {
    "contabilita_dettaglio": ["contabilita_dettagli.html", "contabilita_dettaglio.html"],
    "contabilita_dettagli": ["contabilita_dettagli.html", "contabilita_dettaglio.html"],
    "tabella": ["tabelle.html", "tabella.html"],
    "tabelle": ["tabelle.html", "tabella.html"],
    "elencazione": ["elencazione.html", "contatti.html"],
}


def _nome_tabella_sicuro(nome: str) -> str:
    pulito = re.sub(r"[^a-zA-Z0-9_]", "", (nome or "").strip().lower())
    if not pulito:
        raise HTTPException(status_code=400, detail="Nome tabella non valido")
    return pulito


def _trova_file_html(page_name: str):
    safe_name = os.path.basename(page_name).strip()
    if safe_name.lower().endswith(".html"):
        safe_name = safe_name[:-5]
    if not safe_name:
        return None
    nomi_candidati = HTML_ALIASES.get(safe_name, [f"{safe_name}.html"])
    for nome in nomi_candidati:
        for base_dir in ("", "static", "templates"):
            percorso = os.path.join(base_dir, nome) if base_dir else nome
            if os.path.isfile(percorso):
                return percorso
    return None


def _costruisci_whatsapp(numero: str) -> str:
    cifre = re.sub(r"\D+", "", str(numero or ""))
    return f"https://wa.me/{cifre}" if cifre else ""


def _verifica_utente_se_disponibile(request: Request = None):
    try:
        from db import get_current_user
        if request is not None:
            get_current_user(request)
    except HTTPException:
        raise
    except Exception:
        pass


def _leggi_tabella_semplice(table_name: str, order_col: str = "id"):
    tab = _nome_tabella_sicuro(table_name)
    try:
        from db import db_conn
    except Exception:
        return []

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass(%s) AS tab", (f"public.{tab}",))
            tab_row = cur.fetchone()
            tab_exists = bool(
                tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
            )
            if not tab_exists:
                return []
            try:
                cur.execute(f"SELECT * FROM {tab} ORDER BY {order_col} DESC")
            except Exception:
                conn.rollback()
                try:
                    cur.execute(f"SELECT * FROM {tab} ORDER BY {order_col} ASC")
                except Exception:
                    conn.rollback()
                    cur.execute(f"SELECT * FROM {tab}")
            rows = cur.fetchall() or []
            return [dict(r) for r in rows]
    finally:
        conn.close()


def _normalizza_voci_tabella(rows: list[dict], chiavi_extra: tuple[str, ...]) -> list[dict]:
    normalizzate = []
    for r in rows:
        d = dict(r)
        val = ""
        for k in ("nome", *chiavi_extra, "nominativo", "valore", "descrizione"):
            if d.get(k) is not None and str(d.get(k)).strip():
                val = str(d.get(k)).strip()
                break
        if val and not d.get("nome"):
            d["nome"] = val
        normalizzate.append(d)
    return normalizzate


async def _crea_voce_tabella(table_name: str, request: Request, campi_chiave: tuple[str, ...]):
    tab = _nome_tabella_sicuro(table_name)
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")

    raw_data = payload or {}
    data = raw_data.get("dati") if isinstance(raw_data.get("dati"), dict) else raw_data
    merged = {**raw_data, **(data if isinstance(data, dict) else {})}

    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass(%s) AS tab", (f"public.{tab}",))
            tab_row = cur.fetchone()
            tab_exists = bool(
                tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
            )

            if tab == "note":
                if not tab_exists:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS note (
                            id SERIAL PRIMARY KEY,
                            nominativo_id INTEGER,
                            nominativo TEXT,
                            messaggio TEXT,
                            creato_il TIMESTAMPTZ DEFAULT NOW()
                        )
                        """
                    )

                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = 'note'
                    """
                )
                cols_rows = cur.fetchall() or []
                colonne_reali = {
                    (r["column_name"] if isinstance(r, dict) else r[0]) for r in cols_rows
                }

                nom_id = merged.get("nominativo_id")
                try:
                    nom_id = int(nom_id) if nom_id not in (None, "") else None
                except Exception:
                    nom_id = None

                nom_testo = str(merged.get("nominativo") or merged.get("nome") or "").strip()
                if not nom_testo and nom_id is not None:
                    for t_nom in ("nominativi", "contatti", "clienti", "anagrafica"):
                        try:
                            cur.execute(f"SELECT * FROM {t_nom} WHERE id = %s LIMIT 1", (nom_id,))
                            r_nom = cur.fetchone()
                            if r_nom:
                                d_nom = dict(r_nom) if isinstance(r_nom, dict) else {}
                                nom_testo = str(
                                    d_nom.get("nominativo") or d_nom.get("nome") or d_nom.get("cliente") or ""
                                ).strip()
                                if nom_testo:
                                    break
                        except Exception:
                            conn.rollback()

                msg_testo = str(
                    merged.get("messaggio") or merged.get("testo") or merged.get("nota") or ""
                ).strip()
                if not msg_testo and not nom_testo:
                    raise HTTPException(status_code=400, detail="Messaggio obbligatorio")

                mappa_note = {
                    "nominativo_id": nom_id,
                    "nominativo": nom_testo,
                    "nome": nom_testo,
                    "messaggio": msg_testo,
                    "testo": msg_testo,
                    "nota": msg_testo,
                    "creato_il": datetime.now(timezone.utc).isoformat(),
                }

                cols_insert = []
                vals_insert = []
                for col_name, val in mappa_note.items():
                    if col_name in colonne_reali and val is not None and col_name != "id":
                        cols_insert.append(col_name)
                        vals_insert.append(val)

                if not cols_insert:
                    raise HTTPException(status_code=500, detail="Nessuna colonna compatibile trovata nella tabella note")

                placeholders = ", ".join(["%s"] * len(cols_insert))
                cols_sql = ", ".join(cols_insert)
                cur.execute(
                    f"INSERT INTO note ({cols_sql}) VALUES ({placeholders}) RETURNING *",
                    vals_insert,
                )
                row = cur.fetchone()
                conn.commit()
                if isinstance(row, dict):
                    res_row = dict(row)
                    if "nominativo" not in res_row and nom_testo:
                        res_row["nominativo"] = nom_testo
                    if "messaggio" not in res_row and msg_testo:
                        res_row["messaggio"] = msg_testo
                    if "creato_il" not in res_row:
                        res_row["creato_il"] = mappa_note["creato_il"]
                    return {"ok": True, **res_row}
                return {"ok": True, "nominativo": nom_testo, "messaggio": msg_testo}

            valore = ""
            for chiave in campi_chiave:
                if merged.get(chiave) is not None and str(merged.get(chiave)).strip():
                    valore = str(merged.get(chiave)).strip()
                    break
            if not valore:
                for v in merged.values():
                    if v is not None and str(v).strip() and not isinstance(v, (dict, list)):
                        valore = str(v).strip()
                        break
            if not valore:
                raise HTTPException(status_code=400, detail="Valore obbligatorio")

            if not tab_exists:
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {tab} (
                        id SERIAL PRIMARY KEY,
                        nome TEXT NOT NULL
                    )
                    """
                )
            cur.execute(
                f"INSERT INTO {tab} (nome) VALUES (%s) RETURNING id, nome",
                (valore,),
            )
            row = cur.fetchone()
        conn.commit()
        if isinstance(row, dict):
            return {"ok": True, **row}
        return {"ok": True, "id": row[0] if row else None, "nome": valore}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore salvataggio in {tab}: {e}")
    finally:
        conn.close()


def _elimina_voce_tabella(table_name: str, item_id: int, request: Request):
    tab = _nome_tabella_sicuro(table_name)
    _verifica_utente_se_disponibile(request)
    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass(%s) AS tab", (f"public.{tab}",))
            tab_row = cur.fetchone()
            tab_exists = bool(
                tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
            )
            if tab_exists:
                cur.execute(f"DELETE FROM {tab} WHERE id = %s", (int(item_id),))
        conn.commit()
        return {"ok": True}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore eliminazione da {tab}: {e}")
    finally:
        conn.close()


def _assicura_colonne_nominativi(cur, tab_name: str):
    tab = _nome_tabella_sicuro(tab_name)
    colonne = [
        ("nominativo", "TEXT"),
        ("telefono", "TEXT"),
        ("cellulare", "TEXT"),
        ("whatsapp", "TEXT"),
        ("email", "TEXT"),
        ("user", "TEXT"),
        ("password", "TEXT"),
        ("vpn", "TEXT"),
        ("quale_vpn", "TEXT"),
        ("genere", "TEXT"),
        ("residenza", "TEXT"),
        ("applicazioni", "TEXT"),
        ("buffett", "TEXT"),
        ("modalita_pagamento", "TEXT"),
        ("prezzo_concordato", "NUMERIC"),
        ("cadenza", "TEXT"),
        ("linea", "TEXT"),
        ("tipo_linea", "TEXT"),
        ("server", "TEXT"),
        ("reseller", "TEXT"),
        ("procuratore", "TEXT"),
        ("data", "TEXT"),
        ("data_fine", "TEXT"),
        ("scadenza", "TEXT"),
        ("note", "TEXT"),
        ("informazioni", "TEXT"),
    ]
    for col, col_type in colonne:
        try:
            cur.execute(f"ALTER TABLE {tab} ADD COLUMN IF NOT EXISTS {col} {col_type}")
        except Exception:
            conn_err = getattr(cur, "connection", None)
            if conn_err is not None:
                try:
                    conn_err.rollback()
                except Exception:
                    pass


def _aggiorna_record_dinamico(
    item_id: int,
    data: dict,
    request: Request = None,
    tabelle_target: tuple[str, ...] = (
        "nominativi",
        "contatti",
        "clienti",
        "anagrafica",
        "scadenze",
        "calcoli",
        "rinnovi",
    ),
):
    _verifica_utente_se_disponibile(request)
    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")

    payload_dati = dict(data or {})
    tel_cand = payload_dati.get("telefono") or payload_dati.get("cellulare")
    if tel_cand is not None:
        payload_dati["whatsapp"] = _costruisci_whatsapp(tel_cand)

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            for tab in tabelle_target:
                cur.execute("SELECT to_regclass(%s) AS tab", (f"public.{tab}",))
                tab_row = cur.fetchone()
                tab_exists = bool(
                    tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
                )
                if not tab_exists:
                    continue

                if tab in ("nominativi", "contatti"):
                    _assicura_colonne_nominativi(cur, tab)

                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = %s
                    """,
                    (tab,),
                )
                cols_rows = cur.fetchall() or []
                colonne_tabella = {
                    (r["column_name"] if isinstance(r, dict) else r[0]) for r in cols_rows
                }

                aggiornabili = []
                valori = []
                for k, v in payload_dati.items():
                    col_pulita = re.sub(r"[^a-zA-Z0-9_]", "", str(k))
                    if col_pulita and col_pulita != "id" and col_pulita in colonne_tabella:
                        aggiornabili.append(f"{col_pulita} = %s")
                        valori.append(v)

                if not aggiornabili:
                    continue

                cur.execute(f"SELECT id FROM {tab} WHERE id = %s", (int(item_id),))
                esiste = cur.fetchone()
                if not esiste:
                    continue

                valori.append(int(item_id))
                sql = f"UPDATE {tab} SET {', '.join(aggiornabili)} WHERE id = %s RETURNING *"
                cur.execute(sql, valori)
                row = cur.fetchone()
                conn.commit()
                if isinstance(row, dict):
                    return {"ok": True, "tabella": tab, **row}
                return {"ok": True, "tabella": tab, "id": item_id}
        return {"ok": True, "id": item_id}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore aggiornamento record: {e}")
    finally:
        conn.close()


def _elimina_record_nominativo(
    item_id: int,
    request: Request = None,
    tabelle_target: tuple[str, ...] = (
        "nominativi",
        "contatti",
        "clienti",
        "anagrafica",
        "scadenze",
        "calcoli",
        "rinnovi",
    ),
):
    _verifica_utente_se_disponibile(request)
    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            for tab in tabelle_target:
                cur.execute("SELECT to_regclass(%s) AS tab", (f"public.{tab}",))
                tab_row = cur.fetchone()
                tab_exists = bool(
                    tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
                )
                if not tab_exists:
                    continue
                cur.execute(f"DELETE FROM {tab} WHERE id = %s RETURNING id", (int(item_id),))
                deleted = cur.fetchone()
                if deleted:
                    conn.commit()
                    return {"ok": True, "tabella": tab, "id": item_id}
        conn.commit()
        return {"ok": True, "id": item_id}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore eliminazione record: {e}")
    finally:
        conn.close()


def _to_float(val) -> float:
    if val is None or val == "":
        return 0.0
    try:
        return float(str(val).replace(",", ".").strip())
    except Exception:
        return 0.0


def _in_range_str(val: str, d_da: str, d_a: str) -> bool:
    s = str(val or "").strip()
    if d_da and (not s or s < d_da.strip()):
        return False
    if d_a and (not s or s > d_a.strip()):
        return False
    return True


def _format_range(coppie: list[tuple[str, str]]) -> str:
    parti = []
    for d1, d2 in coppie:
        a = (d1 or "").strip()
        b = (d2 or "").strip()
        if a or b:
            parti.append(f"{a or '...'} -> {b or '...'}")
    return " | ".join(parti) if parti else "Tutte le date"


def _calcola_resoconto(filtro: dict) -> dict:
    f = filtro or {}
    nom_da = str(f.get("nominativo_da") or "").strip()
    nom_a = str(f.get("nominativo_a") or "").strip()
    res_da = str(f.get("reseller_da") or "").strip()
    res_a = str(f.get("reseller_a") or "").strip()

    cred_rich_da = str(f.get("crediti_richiesti_da") or "").strip()
    cred_rich_a = str(f.get("crediti_richiesti_a") or "").strip()
    cred_dati_da = str(f.get("crediti_dati_da") or "").strip()
    cred_dati_a = str(f.get("crediti_dati_a") or "").strip()
    cred_sald_da = str(f.get("crediti_saldati_da") or "").strip()
    cred_sald_a = str(f.get("crediti_saldati_a") or "").strip()

    pag_conc_da = str(f.get("pagamenti_concordati_da") or "").strip()
    pag_conc_a = str(f.get("pagamenti_concordati_a") or "").strip()
    pag_acc_da = str(f.get("pagamenti_acconti_da") or "").strip()
    pag_acc_a = str(f.get("pagamenti_acconti_a") or "").strip()
    pag_sald_da = str(f.get("pagamenti_saldati_da") or "").strip()
    pag_sald_a = str(f.get("pagamenti_saldati_a") or "").strip()

    calcoli = _leggi_tabella_semplice("calcoli", "id")
    crediti_rows = _leggi_tabella_semplice("crediti", "id")

    nominativi_trovati = []
    visti_nom = set()

    crediti_stock_iniziale = 0.0
    crediti_acquistati = 0.0
    crediti_dati = 0.0
    crediti_saldati = 0.0

    pagamenti_per_acquisti = 0.0
    pagamenti_concordati_rinnovi = 0.0
    pagamenti_acconto_rinnovi = 0.0
    pagamenti_saldati_rinnovi = 0.0

    for c in crediti_rows:
        crediti_stock_iniziale += _to_float(
            c.get("stock_iniziale") or c.get("credito_iniziale") or c.get("stock") or 0
        )
        crediti_acquistati += _to_float(
            c.get("acquistati") or c.get("credito_acquistato") or c.get("crediti") or 0
        )
        pagamenti_per_acquisti += _to_float(
            c.get("importo_acquisto") or c.get("pagamento_acquisto") or c.get("importo") or 0
        )

    for r in calcoli:
        nom = str(r.get("nominativo") or r.get("nome") or r.get("cliente") or "").strip()
        res = str(r.get("reseller") or "").strip()
        tipo = str(r.get("tipo") or r.get("categoria") or "").strip().lower()
        data_op = str(r.get("data") or r.get("data_operazione") or "").strip()
        data_saldo_cred = str(r.get("data_credito_saldo") or data_op).strip()

        if nom and not _in_range_str(nom.lower(), nom_da.lower(), nom_a.lower()):
            continue
        if res and not _in_range_str(res.lower(), res_da.lower(), res_a.lower()):
            continue
        if (res_da or res_a) and not res:
            continue

        if nom and nom.lower() not in visti_nom:
            visti_nom.add(nom.lower())
            nominativi_trovati.append(nom)

        c_rich = _to_float(r.get("credito_richiesto"))
        c_dato = _to_float(r.get("credito_dato"))
        c_resta = _to_float(r.get("credito_resta"))

        if _in_range_str(data_op, cred_rich_da, cred_rich_a):
            if "acquisto" in tipo:
                crediti_acquistati += c_rich if c_rich else c_dato
                pagamenti_per_acquisti += _to_float(r.get("importo"))

        if _in_range_str(data_op, cred_dati_da, cred_dati_a):
            crediti_dati += c_dato

        if _in_range_str(data_saldo_cred, cred_sald_da, cred_sald_a):
            saldato_cred = c_dato - c_resta if (c_dato or c_resta) else 0.0
            if r.get("data_credito_saldo") or r.get("numero_credito_saldo") or (c_dato > 0 and c_resta == 0):
                crediti_saldati += max(0.0, saldato_cred if saldato_cred > 0 else c_dato)

        if "rinnovo" in tipo:
            imp = _to_float(r.get("importo"))
            acc = _to_float(r.get("importo_acconto"))
            resta_imp = _to_float(r.get("importo_resta"))
            if _in_range_str(data_op, pag_conc_da, pag_conc_a):
                pagamenti_concordati_rinnovi += imp
            if _in_range_str(data_op, pag_acc_da, pag_acc_a):
                pagamenti_acconto_rinnovi += acc
            if _in_range_str(data_op, pag_sald_da, pag_sald_a):
                saldato_rin = max(0.0, imp - resta_imp) if (imp or resta_imp) else acc
                pagamenti_saldati_rinnovi += saldato_rin

    crediti_da_saldare = max(0.0, crediti_dati - crediti_saldati)
    pagamenti_da_avere_rinnovi = max(
        0.0, pagamenti_concordati_rinnovi - pagamenti_acconto_rinnovi - pagamenti_saldati_rinnovi
    )

    if nom_da or nom_a:
        testo_nom = f"{nom_da or '...'} -> {nom_a or '...'}"
    elif nominativi_trovati:
        testo_nom = ", ".join(nominativi_trovati[:10]) + ("..." if len(nominativi_trovati) > 10 else "")
    else:
        testo_nom = "Tutti"

    return {
        "nominativi": testo_nom,
        "range_date_crediti": _format_range([
            (cred_rich_da, cred_rich_a),
            (cred_dati_da, cred_dati_a),
            (cred_sald_da, cred_sald_a),
        ]),
        "range_date_pagamenti": _format_range([
            (pag_conc_da, pag_conc_a),
            (pag_acc_da, pag_acc_a),
            (pag_sald_da, pag_sald_a),
        ]),
        "crediti_stock_iniziale": round(crediti_stock_iniziale, 2),
        "crediti_acquistati": round(crediti_acquistati, 2),
        "crediti_dati": round(crediti_dati, 2),
        "crediti_saldati": round(crediti_saldati, 2),
        "crediti_da_saldare": round(crediti_da_saldare, 2),
        "pagamenti_per_acquisti": round(pagamenti_per_acquisti, 2),
        "pagamenti_concordati_su_rinnovi": round(pagamenti_concordati_rinnovi, 2),
        "pagamenti_in_acconto_su_rinnovi": round(pagamenti_acconto_rinnovi, 2),
        "pagamenti_saldati_su_rinnovi": round(pagamenti_saldati_rinnovi, 2),
        "pagamenti_da_avere_su_rinnovi": round(pagamenti_da_avere_rinnovi, 2),
    }


def _leggi_calcoli_fallback(
    nominativo: str = "",
    nominativo_da: str = "",
    nominativo_a: str = "",
    tipo: str = "",
    data_da: str = "",
    data_a: str = "",
    request: Request = None,
):
    try:
        from db import db_conn
        _verifica_utente_se_disponibile(request)
    except HTTPException:
        raise
    except Exception:
        return {"righe": [], "items": [], "totale": 0, "count": 0, "nuovi": 0, "rinnovi": 0, "omaggi": 0}

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.calcoli') AS tab")
            tab_row = cur.fetchone()
            tab_exists = bool(
                tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
            )
            if not tab_exists:
                return {"righe": [], "items": [], "totale": 0, "count": 0, "nuovi": 0, "rinnovi": 0, "omaggi": 0}

            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'calcoli'
                """
            )
            cols_rows = cur.fetchall() or []
            colonne = {
                (r["column_name"] if isinstance(r, dict) else r[0]) for r in cols_rows
            }
            col_nom = next((c for c in ("nominativo", "nome", "cliente") if c in colonne), None)
            col_data = next((c for c in ("data", "data_operazione", "data_op") if c in colonne), None)
            col_tipo = next((c for c in ("tipo", "categoria") if c in colonne), None)

            query = "SELECT * FROM calcoli WHERE 1=1"
            params = []
            if nominativo and col_nom:
                query += f" AND LOWER(COALESCE({col_nom}::text, '')) = LOWER(%s)"
                params.append(nominativo.strip())
            if data_da and col_data:
                query += f" AND COALESCE({col_data}::text, '') >= %s"
                params.append(data_da.strip())
            if data_a and col_data:
                query += f" AND COALESCE({col_data}::text, '') <= %s"
                params.append(data_a.strip())
            if nominativo_da and col_nom:
                query += f" AND COALESCE({col_nom}::text, '') >= %s"
                params.append(nominativo_da.strip())
            if nominativo_a and col_nom:
                query += f" AND COALESCE({col_nom}::text, '') <= %s"
                params.append(nominativo_a.strip())
            if tipo and col_tipo:
                query += f" AND LOWER(COALESCE({col_tipo}::text, '')) LIKE LOWER(%s)"
                params.append(f"%{tipo.strip()}%")
            if "id" in colonne:
                query += " ORDER BY id DESC"

            cur.execute(query, params)
            rows = cur.fetchall() or []
            righe = []
            for r in rows:
                d = dict(r)
                if "nominativo" not in d and col_nom and d.get(col_nom) is not None:
                    d["nominativo"] = d[col_nom]
                righe.append(d)

            totale = len(righe)
            return {
                "righe": righe,
                "items": righe,
                "totale": totale,
                "count": totale,
                "nuovi": totale,
                "rinnovi": 0,
                "omaggi": 0,
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore lettura calcoli: {e}")
    finally:
        conn.close()


def _leggi_scadenze_aggregate(request: Request = None):
    _verifica_utente_se_disponibile(request)
    rows_tab = _leggi_tabella_semplice("scadenze", "id")
    if rows_tab:
        return rows_tab

    risultati = []
    for tab in ("nominativi", "contatti", "clienti", "anagrafica", "calcoli"):
        rows = _leggi_tabella_semplice(tab, "id")
        for r in rows:
            scad = r.get("data_fine") or r.get("scadenza") or r.get("data_scadenza") or ""
            if str(scad).strip():
                copia = dict(r)
                if not copia.get("nominativo"):
                    copia["nominativo"] = copia.get("nome") or copia.get("cliente") or ""
                if not copia.get("scadenza"):
                    copia["scadenza"] = str(scad).strip()
                if not copia.get("data_fine"):
                    copia["data_fine"] = str(scad).strip()
                risultati.append(copia)
        if risultati:
            return risultati
    return []


def _assicura_colonne_rinnovi(cur, tab_name: str = "calcoli"):
    tab = _nome_tabella_sicuro(tab_name)
    colonne_extra = [
        ("nominativo", "TEXT"),
        ("tipo", "TEXT"),
        ("categoria", "TEXT"),
        ("data", "TEXT"),
        ("scadenza", "TEXT"),
        ("numeraz_trans_crediti", "TEXT"),
        ("credito_richiesto", "NUMERIC DEFAULT 0"),
        ("credito_dato", "NUMERIC DEFAULT 0"),
        ("credito_resta", "NUMERIC DEFAULT 0"),
        ("importo", "NUMERIC DEFAULT 0"),
        ("importo_acconto", "NUMERIC DEFAULT 0"),
        ("importo_resta", "NUMERIC DEFAULT 0"),
        ("data_credito_saldo", "TEXT"),
        ("numero_credito_saldo", "TEXT"),
        ("metodo_pagamento", "TEXT"),
        ("note", "TEXT"),
    ]
    for col, col_type in colonne_extra:
        try:
            cur.execute(f"ALTER TABLE {tab} ADD COLUMN IF NOT EXISTS {col} {col_type}")
        except Exception:
            conn_err = getattr(cur, "connection", None)
            if conn_err is not None:
                try:
                    conn_err.rollback()
                except Exception:
                    pass


def _inserisci_rinnovo_adattivo(cur, valori_mappati: dict):
    cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'calcoli'
        """
    )
    cols_rows = cur.fetchall() or []
    colonne_reali = {
        (r["column_name"] if isinstance(r, dict) else r[0]) for r in cols_rows
    }

    aliases = {
        "nominativo": ["nominativo", "nome", "cliente"],
        "tipo": ["tipo"],
        "categoria": ["categoria"],
        "data": ["data", "data_operazione", "data_op"],
        "scadenza": ["scadenza", "data_scadenza", "data_fine"],
        "numeraz_trans_crediti": ["numeraz_trans_crediti", "numeraztranscrediti"],
        "credito_richiesto": ["credito_richiesto", "creditorichiesto"],
        "credito_dato": ["credito_dato", "creditodato"],
        "credito_resta": ["credito_resta", "creditoresta"],
        "importo": ["importo"],
        "importo_acconto": ["importo_acconto", "importoacconto"],
        "importo_resta": ["importo_resta", "importoresta"],
        "metodo_pagamento": ["metodo_pagamento", "pagamento", "modalita_pagamento"],
        "note": ["note", "informazioni", "info"],
    }

    colonne_insert = []
    valori_insert = []
    for log_col, val in valori_mappati.items():
        if val is None:
            continue
        candidati = aliases.get(log_col, [log_col])
        col_target = next((c for c in candidati if c in colonne_reali), None)
        if col_target and col_target not in colonne_insert:
            colonne_insert.append(col_target)
            valori_insert.append(val)

    if not colonne_insert:
        raise HTTPException(status_code=500, detail="Nessuna colonna compatibile trovata nella tabella calcoli")

    placeholders = ", ".join(["%s"] * len(colonne_insert))
    cols_sql = ", ".join(colonne_insert)
    cur.execute(
        f"INSERT INTO calcoli ({cols_sql}) VALUES ({placeholders}) RETURNING *",
        valori_insert,
    )
    row = cur.fetchone()
    return dict(row) if isinstance(row, dict) else {}


_router_calcoli_caricato = False
try:
    from routers.calcoli import router as calcoli_router
    app.include_router(calcoli_router)
    _router_calcoli_caricato = True
except Exception as e:
    print(f"Avviso import routers.calcoli: {e}")

if not _router_calcoli_caricato:
    @app.get("/api/calcoli")
    @app.get("/api/lista_calcoli")
    def api_calcoli_diretto(
        nominativo: str = "",
        nominativo_da: str = "",
        nominativo_a: str = "",
        tipo: str = "",
        data_da: str = "",
        data_a: str = "",
        request: Request = None,
    ):
        return _leggi_calcoli_fallback(
            nominativo, nominativo_da, nominativo_a, tipo, data_da, data_a, request
        )

    @app.get("/api/calcoli/lista")
    def api_calcoli_lista_diretto(
        nominativo: str = "",
        nominativo_da: str = "",
        nominativo_a: str = "",
        tipo: str = "",
        data_da: str = "",
        data_a: str = "",
        request: Request = None,
    ):
        dati = _leggi_calcoli_fallback(
            nominativo, nominativo_da, nominativo_a, tipo, data_da, data_a, request
        )
        return dati.get("righe", [])

_router_crediti_caricato = False
try:
    from routers.crediti import router as crediti_router
    app.include_router(crediti_router)
    _router_crediti_caricato = True
except Exception as e:
    print(f"Avviso import routers.crediti: {e}")


@app.get("/")
@app.head("/")
def root():
    percorso = _trova_file_html("index")
    if percorso:
        return FileResponse(percorso)
    return {"ok": True, "service": "AgendaGest WebApp"}


@app.get("/health")
@app.head("/health")
def health():
    return {"ok": True}


@app.post("/api/resoconto")
@app.get("/api/resoconto")
async def api_resoconto(request: Request):
    _verifica_utente_se_disponibile(request)
    filtro = dict(request.query_params)
    if request.method == "POST":
        try:
            body = await request.json()
            if isinstance(body, dict):
                filtro.update(body)
        except Exception:
            pass
    return _calcola_resoconto(filtro)


@app.get("/api/scadenze")
@app.get("/api/scadenza")
def api_scadenze_lista(request: Request = None):
    return _leggi_scadenze_aggregate(request)


@app.put("/api/scadenze/{item_id}")
@app.patch("/api/scadenze/{item_id}")
async def api_scadenze_aggiorna(item_id: int, request: Request):
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    return _aggiorna_record_dinamico(item_id, payload or {}, request)


@app.delete("/api/scadenze/{item_id}")
def api_scadenze_elimina(item_id: int, request: Request):
    return _elimina_record_nominativo(item_id, request)


@app.post("/api/rinnovi/saldo_credito")
async def api_rinnovi_saldo_credito(request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")

    data = payload or {}
    nominativo = str(data.get("nominativo") or "").strip()
    rinnovo_id = data.get("rinnovo_id")
    data_credito_saldo = str(data.get("DataCreditoSaldo") or data.get("data_credito_saldo") or "").strip()
    numero_credito_saldo = str(data.get("NumeroCreditoSaldo") or data.get("numero_credito_saldo") or "").strip()

    if not data_credito_saldo or not numero_credito_saldo:
        raise HTTPException(status_code=400, detail="DataCreditoSaldo e NumeroCreditoSaldo sono obbligatori")

    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            aggiornato = False
            for tab in ("calcoli", "rinnovi"):
                cur.execute("SELECT to_regclass(%s) AS tab", (f"public.{tab}",))
                tab_row = cur.fetchone()
                tab_exists = bool(
                    tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
                )
                if not tab_exists:
                    continue

                _assicura_colonne_rinnovi(cur, tab)

                if rinnovo_id not in (None, ""):
                    cur.execute(
                        f"""
                        UPDATE {tab}
                        SET data_credito_saldo = %s,
                            numero_credito_saldo = %s,
                            credito_dato = COALESCE(NULLIF(credito_richiesto, 0), credito_dato),
                            credito_resta = 0
                        WHERE id = %s
                        RETURNING id
                        """,
                        (data_credito_saldo, numero_credito_saldo, int(rinnovo_id)),
                    )
                    if cur.fetchone():
                        aggiornato = True
                        break

                if not aggiornato and nominativo:
                    cur.execute(
                        f"""
                        UPDATE {tab}
                        SET data_credito_saldo = %s,
                            numero_credito_saldo = %s,
                            credito_dato = COALESCE(NULLIF(credito_richiesto, 0), credito_dato),
                            credito_resta = 0
                        WHERE id = (
                            SELECT id FROM {tab}
                            WHERE LOWER(COALESCE(nominativo::text, '')) = LOWER(%s)
                            ORDER BY id DESC
                            LIMIT 1
                        )
                        RETURNING id
                        """,
                        (data_credito_saldo, numero_credito_saldo, nominativo),
                    )
                    if cur.fetchone():
                        aggiornato = True
                        break

        conn.commit()
        return {
            "ok": True,
            "aggiornato": aggiornato,
            "DataCreditoSaldo": data_credito_saldo,
            "NumeroCreditoSaldo": numero_credito_saldo,
        }
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore aggiornamento saldo credito: {e}")
    finally:
        conn.close()


@app.get("/api/rinnovi")
@app.get("/api/rinnovo")
def api_rinnovi_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    dati = _leggi_calcoli_fallback(tipo="Rinnovo", request=request)
    righe = dati.get("righe", [])
    if righe:
        return righe
    for tab in ("rinnovi", "rinnovo"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return rows
    return []


@app.post("/api/rinnovi")
@app.post("/api/rinnovo")
async def api_rinnovi_crea(request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")

    data = payload or {}
    nominativo = str(
        data.get("nominativo")
        or data.get("nome")
        or data.get("cliente")
        or ""
    ).strip()
    if not nominativo:
        raise HTTPException(status_code=400, detail="Nominativo obbligatorio")

    def _num(chiavi, default=0.0):
        for k in chiavi:
            if k in data and data.get(k) not in (None, ""):
                try:
                    return float(str(data.get(k)).replace(",", "."))
                except Exception:
                    pass
        return float(default)

    data_op = str(data.get("data") or "").strip()
    scadenza = str(data.get("scadenza") or "").strip()
    numeraz_trans_crediti = str(
        data.get("NumerazTransCrediti")
        or data.get("numeraz_trans_crediti")
        or data.get("numeraztranscrediti")
        or ""
    ).strip()
    credito_richiesto = _num(["CreditoRichiesto", "credito_richiesto", "creditorichiesto"], 0.0)
    credito_dato = _num(["CreditoDato", "credito_dato", "creditodato"], 0.0)
    credito_resta = _num(["CreditoResta", "credito_resta", "creditoresta"], credito_richiesto - credito_dato)
    importo = _num(["importo", "Importo"], 0.0)
    importo_acconto = _num(["ImportoAcconto", "importo_acconto", "importoacconto"], 0.0)
    importo_resta = _num(["ImportoResta", "importo_resta", "importoresta"], importo - importo_acconto)
    metodo = str(data.get("metodo_pagamento") or "").strip()
    note = str(data.get("note") or "").strip()

    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.calcoli') AS tab")
            tab_row = cur.fetchone()
            tab_exists = bool(
                tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
            )
            if not tab_exists:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS calcoli (
                        id SERIAL PRIMARY KEY,
                        nominativo TEXT NOT NULL,
                        tipo TEXT,
                        categoria TEXT,
                        data TEXT,
                        scadenza TEXT,
                        numeraz_trans_crediti TEXT,
                        credito_richiesto NUMERIC DEFAULT 0,
                        credito_dato NUMERIC DEFAULT 0,
                        credito_resta NUMERIC DEFAULT 0,
                        importo NUMERIC DEFAULT 0,
                        importo_acconto NUMERIC DEFAULT 0,
                        importo_resta NUMERIC DEFAULT 0,
                        data_credito_saldo TEXT,
                        numero_credito_saldo TEXT,
                        metodo_pagamento TEXT,
                        note TEXT
                    )
                    """
                )
            else:
                _assicura_colonne_rinnovi(cur, "calcoli")

            valori_mappati = {
                "nominativo": nominativo,
                "tipo": "Rinnovo",
                "categoria": "Rinnovo",
                "data": data_op,
                "scadenza": scadenza,
                "numeraz_trans_crediti": numeraz_trans_crediti,
                "credito_richiesto": credito_richiesto,
                "credito_dato": credito_dato,
                "credito_resta": credito_resta,
                "importo": importo,
                "importo_acconto": importo_acconto,
                "importo_resta": importo_resta,
                "metodo_pagamento": metodo,
                "note": note,
            }
            row = _inserisci_rinnovo_adattivo(cur, valori_mappati)
        conn.commit()
        return {
            "ok": True,
            "nominativo": nominativo,
            "tipo": "Rinnovo",
            "NumerazTransCrediti": numeraz_trans_crediti,
            "CreditoRichiesto": credito_richiesto,
            "CreditoDato": credito_dato,
            "CreditoResta": credito_resta,
            "ImportoAcconto": importo_acconto,
            "ImportoResta": importo_resta,
            **row,
        }
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore salvataggio rinnovo: {e}")
    finally:
        conn.close()


@app.put("/api/rinnovi/{item_id}")
@app.patch("/api/rinnovi/{item_id}")
@app.put("/api/rinnovo/{item_id}")
@app.patch("/api/rinnovo/{item_id}")
async def api_rinnovi_aggiorna(item_id: int, request: Request):
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    return _aggiorna_record_dinamico(item_id, payload or {}, request, ("calcoli", "rinnovi", "rinnovo"))


@app.delete("/api/rinnovi/{item_id}")
@app.delete("/api/rinnovo/{item_id}")
def api_rinnovi_elimina(item_id: int, request: Request):
    return _elimina_record_nominativo(item_id, request, ("calcoli", "rinnovi", "rinnovo"))


@app.get("/api/contatti")
@app.get("/api/nominativi")
def api_nominativi(request: Request = None):
    try:
        from db import db_conn
        _verifica_utente_se_disponibile(request)
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                for tab in ("nominativi", "contatti", "clienti", "anagrafica"):
                    cur.execute("SELECT to_regclass(%s) AS tab", (f"public.{tab}",))
                    tab_row = cur.fetchone()
                    tab_exists = bool(
                        tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
                    )
                    if not tab_exists:
                        continue
                    try:
                        cur.execute(f"SELECT * FROM {tab} ORDER BY id DESC")
                    except Exception:
                        conn.rollback()
                        cur.execute(f"SELECT * FROM {tab}")
                    rows = cur.fetchall() or []
                    if rows:
                        return [dict(r) for r in rows]
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception:
        pass
    return []


@app.post("/api/contatti")
@app.post("/api/nominativi")
async def api_nominativi_crea(request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    data = payload or {}
    nominativo = str(data.get("nominativo") or data.get("nome") or "").strip()
    if not nominativo:
        raise HTTPException(status_code=400, detail="Nominativo obbligatorio")
    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.nominativi') AS tab")
            tab_row = cur.fetchone()
            tab_exists = bool(
                tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
            )
            if not tab_exists:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS nominativi (
                        id SERIAL PRIMARY KEY,
                        nominativo TEXT NOT NULL,
                        cellulare TEXT,
                        whatsapp TEXT,
                        email TEXT,
                        user_id TEXT,
                        password TEXT,
                        tipo TEXT,
                        citta TEXT,
                        uso_vpn INTEGER DEFAULT 0,
                        quale_vpn TEXT,
                        apk_utilizzata TEXT,
                        buffett TEXT,
                        metodo_pagamento TEXT,
                        prezzo REAL DEFAULT 0,
                        cadenza TEXT,
                        tipo_linea TEXT,
                        server TEXT,
                        reseller TEXT,
                        procuratore TEXT,
                        dispositivo TEXT,
                        sistema_operativo TEXT,
                        operatore_it TEXT,
                        data_iscrizione TEXT,
                        data_fine TEXT,
                        stato TEXT,
                        note TEXT,
                        informazioni TEXT
                    )
                    """
                )
            else:
                _assicura_colonne_nominativi(cur, "nominativi")
            # Leggi colonne reali della tabella
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'nominativi'
                """
            )
            cols_rows = cur.fetchall() or []
            colonne_reali = {
                (r["column_name"] if isinstance(r, dict) else r[0]) for r in cols_rows
            }
            cellulare = str(data.get("cellulare") or data.get("telefono") or "").strip()
            whatsapp = str(data.get("whatsapp") or "").strip() or (f"https://wa.me/{cellulare}" if cellulare else "")
            email = str(data.get("email") or "").strip()
            user_id = str(data.get("user_id") or data.get("user") or "").strip()
            password = str(data.get("password") or "").strip()
            tipo = str(data.get("tipo") or data.get("genere") or "").strip()
            citta = str(data.get("citta") or data.get("città") or data.get("residenza") or "").strip()
            uso_vpn = int(data.get("uso_vpn") or 0)
            quale_vpn = str(data.get("quale_vpn") or "").strip()
            apk_utilizzata = str(data.get("apk_utilizzata") or data.get("applicazioni") or "").strip()
            buffett = str(data.get("buffett") or "").strip()
            metodo_pagamento = str(data.get("metodo_pagamento") or "").strip()
            prezzo = float(data.get("prezzo") or 0)
            cadenza = str(data.get("cadenza") or "").strip()
            tipo_linea = str(data.get("tipo_linea") or data.get("linea") or "Mista").strip()
            server = str(data.get("server") or "").strip()
            reseller = str(data.get("reseller") or "").strip()
            procuratore = str(data.get("procuratore") or "").strip()
            dispositivo = str(data.get("dispositivo") or "").strip()
            sistema_operativo = str(data.get("sistema_operativo") or "").strip()
            operatore_it = str(data.get("operatore_it") or "").strip()
            data_iscrizione = str(data.get("data_iscrizione") or data.get("data") or "").strip()
            data_fine = str(data.get("data_fine") or data.get("scadenza") or "").strip()
            stato = str(data.get("stato") or "").strip()
            note = str(data.get("note") or "").strip()
            informazioni = str(data.get("informazioni") or note).strip()
            # Costruisci INSERT dinamico solo con colonne esistenti
            mappa = {
                "nominativo": nominativo,
                "cellulare": cellulare,
                "whatsapp": whatsapp,
                "email": email,
                "user_id": user_id,
                "password": password,
                "tipo": tipo,
                "citta": citta,
                "uso_vpn": uso_vpn,
                "quale_vpn": quale_vpn,
                "apk_utilizzata": apk_utilizzata,
                "buffett": buffett,
                "metodo_pagamento": metodo_pagamento,
                "prezzo": prezzo,
                "cadenza": cadenza,
                "tipo_linea": tipo_linea,
                "server": server,
                "reseller": reseller,
                "procuratore": procuratore,
                "dispositivo": dispositivo,
                "sistema_operativo": sistema_operativo,
                "operatore_it": operatore_it,
                "data_iscrizione": data_iscrizione,
                "data_fine": data_fine,
                "stato": stato,
                "note": note,
                "informazioni": informazioni,
            }
            cols_insert = []
            vals_insert = []
            for col_name, val in mappa.items():
                if col_name in colonne_reali and val is not None and col_name != "id":
                    cols_insert.append(col_name)
                    vals_insert.append(val)
            if not cols_insert:
                raise HTTPException(status_code=500, detail="Nessuna colonna compatibile")
            placeholders = ", ".join(["%s"] * len(cols_insert))
            cols_sql = ", ".join(cols_insert)
            cur.execute(
                f"INSERT INTO nominativi ({cols_sql}) VALUES ({placeholders}) RETURNING *",
                vals_insert,
            )
            row = cur.fetchone()
        conn.commit()
        if isinstance(row, dict):
            return {"ok": True, **row}
        return {"ok": True, "nominativo": nominativo}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore salvataggio nominativo: {e}")
    finally:
        conn.close()

@app.put("/api/contatti/{item_id}")
@app.patch("/api/contatti/{item_id}")
@app.put("/api/nominativi/{item_id}")
@app.patch("/api/nominativi/{item_id}")
async def api_nominativi_aggiorna(item_id: int, request: Request):
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    return _aggiorna_record_dinamico(item_id, payload or {}, request)


@app.delete("/api/contatti/{item_id}")
@app.delete("/api/nominativi/{item_id}")
def api_nominativi_elimina(item_id: int, request: Request):
    return _elimina_record_nominativo(item_id, request)


@app.get("/api/metodi_pagamento")
def api_metodi_pagamento(request: Request = None):
    try:
        _verifica_utente_se_disponibile(request)
        rows = _leggi_tabella_semplice("metodi_pagamento", "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("modalita_pagamento",))
    except HTTPException:
        raise
    except Exception:
        pass
    return MODALITA_PAGAMENTO_DEFAULT


@app.get("/api/reseller")
@app.get("/api/resellers")
def api_reseller_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("reseller", "resellers"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("reseller",))
    return []


@app.post("/api/reseller")
@app.post("/api/resellers")
async def api_reseller_crea(request: Request):
    return await _crea_voce_tabella("reseller", request, ("nome", "reseller", "nominativo", "valore", "descrizione"))


@app.delete("/api/reseller/{item_id}")
@app.delete("/api/resellers/{item_id}")
def api_reseller_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("reseller", item_id, request)


@app.get("/api/procuratori")
@app.get("/api/procuratore")
def api_procuratori_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("procuratori", "procuratore"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("procuratore",))
    return []


@app.post("/api/procuratori")
@app.post("/api/procuratore")
async def api_procuratori_crea(request: Request):
    return await _crea_voce_tabella("procuratori", request, ("nome", "procuratore", "nominativo", "valore", "descrizione"))


@app.delete("/api/procuratori/{item_id}")
@app.delete("/api/procuratore/{item_id}")
def api_procuratori_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("procuratori", item_id, request)


@app.get("/api/operatori")
@app.get("/api/operatore")
@app.get("/api/operatori_it")
@app.get("/api/operatore_it")
def api_operatori_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("operatori_it", "operatori", "operatore_it", "operatore"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("operatore", "operatori_it"))
    return []


@app.post("/api/operatori")
@app.post("/api/operatore")
@app.post("/api/operatori_it")
@app.post("/api/operatore_it")
async def api_operatori_crea(request: Request):
    return await _crea_voce_tabella(
        "operatori_it", request, ("nome", "operatore", "operatori_it", "nominativo", "valore", "descrizione")
    )


@app.delete("/api/operatori/{item_id}")
@app.delete("/api/operatore/{item_id}")
@app.delete("/api/operatori_it/{item_id}")
@app.delete("/api/operatore_it/{item_id}")
def api_operatori_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("operatori_it", item_id, request)


@app.get("/api/server")
@app.get("/api/servers")
def api_server_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("server", "servers"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("server",))
    return []


@app.post("/api/server")
@app.post("/api/servers")
async def api_server_crea(request: Request):
    return await _crea_voce_tabella("server", request, ("nome", "server", "nominativo", "valore", "descrizione"))


@app.delete("/api/server/{item_id}")
@app.delete("/api/servers/{item_id}")
def api_server_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("server", item_id, request)


@app.get("/api/sistemi_operativi")
@app.get("/api/sistema_operativo")
@app.get("/api/so")
def api_sistemi_operativi_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("sistemi_operativi", "sistema_operativo", "so"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("sistema_operativo", "so"))
    return []


@app.post("/api/sistemi_operativi")
@app.post("/api/sistema_operativo")
@app.post("/api/so")
async def api_sistemi_operativi_crea(request: Request):
    return await _crea_voce_tabella(
        "sistemi_operativi", request, ("nome", "sistema_operativo", "so", "nominativo", "valore", "descrizione")
    )


@app.delete("/api/sistemi_operativi/{item_id}")
@app.delete("/api/sistema_operativo/{item_id}")
@app.delete("/api/so/{item_id}")
def api_sistemi_operativi_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("sistemi_operativi", item_id, request)


@app.get("/api/buffett")
@app.get("/api/buffet")
def api_buffett_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("buffett", "buffet"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("buffett", "buffet"))
    return []


@app.post("/api/buffett")
@app.post("/api/buffet")
async def api_buffett_crea(request: Request):
    return await _crea_voce_tabella(
        "buffett", request, ("nome", "buffett", "buffet", "nominativo", "valore", "descrizione")
    )


@app.delete("/api/buffett/{item_id}")
@app.delete("/api/buffet/{item_id}")
def api_buffett_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("buffett", item_id, request)


@app.get("/api/dispositivi")
@app.get("/api/dispositivo")
def api_dispositivi_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("dispositivi", "dispositivo"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("dispositivo",))
    return []


@app.post("/api/dispositivi")
@app.post("/api/dispositivo")
async def api_dispositivi_crea(request: Request):
    return await _crea_voce_tabella(
        "dispositivi", request, ("nome", "dispositivo", "nominativo", "valore", "descrizione")
    )


@app.delete("/api/dispositivi/{item_id}")
@app.delete("/api/dispositivo/{item_id}")
def api_dispositivi_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("dispositivi", item_id, request)


@app.get("/api/permessi")
@app.get("/api/permesso")
def api_permessi_lista(request: Request = None):
    _verifica_utente_se_disponibile(request)
    for tab in ("permessi", "permesso"):
        rows = _leggi_tabella_semplice(tab, "id")
        if rows:
            return _normalizza_voci_tabella(rows, ("permesso",))
    return []


@app.post("/api/permessi")
@app.post("/api/permesso")
async def api_permessi_crea(request: Request):
    return await _crea_voce_tabella(
        "permessi", request, ("nome", "permesso", "nominativo", "valore", "descrizione")
    )


@app.delete("/api/permessi/{item_id}")
@app.delete("/api/permesso/{item_id}")
def api_permessi_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("permessi", item_id, request)


@app.get("/api/tabelle/{table_name}")
@app.get("/api/{table_name}")
def api_tabella_generica_lista(table_name: str, request: Request = None):
    _verifica_utente_se_disponibile(request)
    rows = _leggi_tabella_semplice(table_name, "id")
    return _normalizza_voci_tabella(rows, (table_name,))


@app.post("/api/tabelle/{table_name}")
@app.post("/api/{table_name}")
async def api_tabella_generica_crea(table_name: str, request: Request):
    return await _crea_voce_tabella(table_name, request, ("nome", "nominativo", "valore", "descrizione"))


@app.delete("/api/tabelle/{table_name}/{item_id}")
@app.delete("/api/{table_name}/{item_id}")
def api_tabella_generica_elimina(table_name: str, item_id: int, request: Request):
    return _elimina_voce_tabella(table_name, item_id, request)


@app.get("/{page_name}.html")
def serve_any_html(page_name: str):
    percorso = _trova_file_html(page_name)
    if percorso:
        return FileResponse(percorso)
    raise HTTPException(status_code=404, detail=f"{page_name}.html non trovato")


@app.get("/{page_name}")
def serve_page_without_ext(page_name: str):
    if page_name.startswith("api/") or page_name in ("health", "docs", "redoc", "openapi.json"):
        raise HTTPException(status_code=404, detail="Not Found")
    percorso = _trova_file_html(page_name)
    if percorso:
        return FileResponse(percorso)
    raise HTTPException(status_code=404, detail=f"{page_name} non trovato")


if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")