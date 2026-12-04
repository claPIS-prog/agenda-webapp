import json
import os
import re
from datetime import date, datetime, timezone
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI()

# Router opzionali (commentati se i moduli non esistono)
# from evasione import router as evasione_router
# from resoconto import router as resoconto_router
# app.include_router(evasione_router)
# app.include_router(resoconto_router)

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
    "rinnovi_saldati": ["rinnovi_saldati.html", "lista_rinnovi.html", "lista_rinnovi_2.html"],
    "amici": ["amici_4.html", "amici.html"],
    "lista_amici": ["lista_amici_3.html", "lista_amici.html"],
    "scadenziario": ["scadenziario.html"],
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
    search_dirs = ["", "static", "templates", "html", "public", "routers"]
    for nome in nomi_candidati:
        for base_dir in search_dirs:
            percorso = os.path.join(base_dir, nome) if base_dir else nome
            if os.path.isfile(percorso):
                return percorso
    return None


def _verifica_utente_se_disponibile(request: Request = None):
    try:
        from db import get_current_user
        if request is not None:
            return get_current_user(request)
    except HTTPException:
        raise
    except Exception:
        pass
    return None


def _parse_permessi_dict(raw_perm) -> dict:
    if isinstance(raw_perm, dict):
        return {str(k): bool(v) for k, v in raw_perm.items()}
    if isinstance(raw_perm, str) and raw_perm.strip():
        try:
            parsed = json.loads(raw_perm)
            if isinstance(parsed, dict):
                return {str(k): bool(v) for k, v in parsed.items()}
        except Exception:
            pass
    return {}


def _parse_data_sicura(val):
    if not val:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    if not s or s == "-":
        return None
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            pass
    if "/" in s:
        parti = s[:10].split("/")
        if len(parti) == 3:
            try:
                return date(int(parti[2]), int(parti[1]), int(parti[0]))
            except ValueError:
                pass
    return None


def _risolvi_utente_e_scadenziario(
    request: Request = None,
    utente_param: str = "",
    telegram_id_param: str = "",
    tg_nome_param: str = "",
):
    tg_user = _verifica_utente_se_disponibile(request)
    tg_id = str(telegram_id_param or (tg_user.get("id") if isinstance(tg_user, dict) else "") or "").strip()
    nome_richiesto = str(
        utente_param
        or tg_nome_param
        or (tg_user.get("first_name") if isinstance(tg_user, dict) else "")
        or ""
    ).strip()

    amico_record = None
    permessi = {}
    stato_valido = True
    motivo_blocco = ""

    try:
        from db import db_conn
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.amici') AS tab")
                tab_r = cur.fetchone()
                if tab_r and (tab_r["tab"] if isinstance(tab_r, dict) else tab_r[0]):
                    if tg_id:
                        cur.execute(
                            "SELECT * FROM amici WHERE TRIM(COALESCE(telegram_id, '')) = %s LIMIT 1",
                            (tg_id,),
                        )
                        row_a = cur.fetchone()
                        if row_a:
                            amico_record = dict(row_a)
                    if not amico_record and nome_richiesto:
                        cur.execute(
                            "SELECT * FROM amici WHERE LOWER(TRIM(COALESCE(nome, ''))) = LOWER(%s) LIMIT 1",
                            (nome_richiesto,),
                        )
                        row_a = cur.fetchone()
                        if row_a:
                            amico_record = dict(row_a)
                    if not amico_record and not tg_id and not utente_param:
                        cur.execute("SELECT to_regclass('public.ingressi') AS tab_ing")
                        ing_r = cur.fetchone()
                        if ing_r and (ing_r["tab_ing"] if isinstance(ing_r, dict) else ing_r[0]):
                            cur.execute(
                                """
                                SELECT nominativo FROM ingressi
                                WHERE COALESCE(TRIM(nominativo), '') <> ''
                                ORDER BY id DESC LIMIT 1
                                """
                            )
                            ing_row = cur.fetchone()
                            if ing_row:
                                ultimo_nom = str(
                                    ing_row["nominativo"] if isinstance(ing_row, dict) else ing_row[0]
                                ).strip()
                                if ultimo_nom:
                                    cur.execute(
                                        "SELECT * FROM amici WHERE LOWER(TRIM(COALESCE(nome, ''))) = LOWER(%s) LIMIT 1",
                                        (ultimo_nom,),
                                    )
                                    row_a = cur.fetchone()
                                    if row_a:
                                        amico_record = dict(row_a)
                                    elif not nome_richiesto:
                                        nome_richiesto = ultimo_nom
        finally:
            conn.close()
    except Exception:
        pass

    if amico_record:
        nome_utente = str(amico_record.get("nome") or nome_richiesto or "").strip()
        tg_utente = str(amico_record.get("telegram_id") or tg_id or "").strip()
        permessi = _parse_permessi_dict(amico_record.get("permessi_json"))
        stato = str(amico_record.get("stato") or "Attivo").strip().lower()
        oggi = date.today()
        d_inizio = _parse_data_sicura(amico_record.get("data_inizio"))
        d_revoca = _parse_data_sicura(amico_record.get("data_revoca"))
        d_fine = _parse_data_sicura(amico_record.get("data_fine"))
        if stato != "attivo":
            stato_valido = False
            motivo_blocco = f"Utente {nome_utente or tg_utente} non attivo (stato: {amico_record.get('stato') or 'n/d'})."
        elif d_inizio and oggi < d_inizio:
            stato_valido = False
            motivo_blocco = f"Validità non ancora iniziata per {nome_utente or tg_utente}."
        elif d_revoca and oggi >= d_revoca:
            stato_valido = False
            motivo_blocco = f"Accesso revocato per {nome_utente or tg_utente}."
        elif d_fine and oggi > d_fine:
            stato_valido = False
            motivo_blocco = f"Validità scaduta per {nome_utente or tg_utente}."
    else:
        nome_utente = nome_richiesto
        tg_utente = tg_id

    def _ha_perm(chiavi, default=True):
        if not permessi:
            return default
        lower_map = {k.lower(): bool(v) for k, v in permessi.items()}
        for c in chiavi:
            if c in permessi:
                return bool(permessi[c])
            if c.lower() in lower_map:
                return lower_map[c.lower()]
        return default

    puo_vedere = _ha_perm(["Scadenziario", "scadenziario", "Scadenze", "scadenze"], True)
    if stato_valido and not puo_vedere:
        stato_valido = False
        motivo_blocco = "Permesso Scadenziario non abilitato per questo utente."

    scadenze_utente = []
    if stato_valido and (nome_utente or tg_utente):
        tutte = _leggi_scadenze_aggregate(request)
        n_key = nome_utente.strip().lower()
        for r in tutte:
            r_tg = str(r.get("telegram_id") or r.get("user_id") or "").strip()
            candidati = [
                r.get("nominativo"),
                r.get("nome"),
                r.get("cliente"),
                r.get("amico"),
                r.get("proprietario"),
                r.get("utente"),
                r.get("creato_da"),
                r.get("inserito_da"),
                r.get("reseller"),
            ]
            nomi_riga = {str(c or "").strip().lower() for c in candidati if str(c or "").strip()}
            match_tg = bool(tg_utente and r_tg and tg_utente == r_tg)
            match_nome = bool(n_key and n_key in nomi_riga)
            if match_tg or match_nome:
                scadenze_utente.append(r)

    return {
        "ok": True,
        "consentito": stato_valido,
        "messaggio": motivo_blocco,
        "utente": {
            "nome": nome_utente,
            "nominativo": nome_utente,
            "telegram_id": tg_utente,
        },
        "permessi": permessi,
        "scadenze": scadenze_utente,
        "righe": scadenze_utente,
    }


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


async def _crea_voce_tabella(table_name: str, request: Request, campi_chiave: tuple):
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


def _aggiorna_record_dinamico(item_id: int, data: dict, request: Request = None, tabelle_target: tuple = ("nominativi", "contatti", "clienti", "anagrafica", "scadenze", "calcoli", "rinnovi")):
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
                if tab in ("calcoli", "rinnovi", "rinnovo"):
                    _assicura_colonne_rinnovi(cur, tab)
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
                for k, v in (data or {}).items():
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


def _elimina_record_nominativo(item_id: int, request: Request = None, tabelle_target: tuple = ("nominativi", "contatti", "clienti", "anagrafica", "scadenze", "calcoli", "rinnovi")):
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
        ("saldo_crediti", "NUMERIC DEFAULT 0"),
        ("data_credito_rinnovo_rich", "TEXT"),
        ("data_credito_rinnovo_dato", "TEXT"),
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
        "credito_richiesto": ["credito_richiesto", "creditorichiesto", "num_credito_rich"],
        "credito_dato": ["credito_dato", "creditodato", "num_credito_dato"],
        "credito_resta": ["credito_resta", "creditoresta", "num_credito_dare"],
        "saldo_crediti": ["saldo_crediti", "num_credito_saldo"],
        "data_credito_rinnovo_rich": ["data_credito_rinnovo_rich", "data_cred_richiesto", "data_cred_rich"],
        "data_credito_rinnovo_dato": ["data_credito_rinnovo_dato", "data_cred_dato"],
        "importo": ["importo"],
        "importo_acconto": ["importo_acconto", "importoacconto"],
        "importo_resta": ["importo_resta", "importoresta", "importo_saldo"],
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

try:
    from routers.amici import router as amici_router
    app.include_router(amici_router)
except Exception as e:
    print(f"Avviso import routers.amici: {e}")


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


@app.get("/api/scadenziario")
def api_scadenziario_utente(
    utente: str = "",
    nominativo: str = "",
    nome: str = "",
    telegram_id: str = "",
    user_id: str = "",
    tg_nome: str = "",
    request: Request = None,
):
    nome_f = utente or nominativo or nome or ""
    tg_f = telegram_id or user_id or ""
    return _risolvi_utente_e_scadenziario(
        request=request,
        utente_param=nome_f,
        telegram_id_param=tg_f,
        tg_nome_param=tg_nome,
    )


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


def _to_float_sicuro(val, default=0.0):
    if val is None or str(val).strip() == "":
        return float(default)
    try:
        return float(str(val).replace(",", ".").strip())
    except Exception:
        return float(default)


@app.post("/api/rinnovi/saldo_credito")
@app.post("/api/saldo_rinnovi")
@app.post("/api/rinnovi_saldati")
async def api_rinnovi_saldo_credito(request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    data = payload or {}
    nominativo = str(data.get("nominativo") or "").strip()
    rinnovo_id = data.get("rinnovo_id")
    data_credito_saldo = str(
        data.get("DataSaldo")
        or data.get("DataCreditoSaldo")
        or data.get("data_credito_saldo")
        or data.get("data_saldo")
        or ""
    ).strip()
    saldo_crediti_val = _to_float_sicuro(
        data.get("SaldoCrediti")
        if data.get("SaldoCrediti") not in (None, "")
        else data.get("saldo_crediti"),
        0.0,
    )
    saldo_importo_val = _to_float_sicuro(
        data.get("SaldoImporto")
        if data.get("SaldoImporto") not in (None, "")
        else data.get("saldo_importo"),
        0.0,
    )
    numero_credito_saldo = str(
        data.get("NumeroCreditoSaldo")
        or data.get("numero_credito_saldo")
        or (str(int(saldo_crediti_val)) if saldo_crediti_val.is_integer() else str(saldo_crediti_val))
        or ""
    ).strip()
    note_val = data.get("note")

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

                riga_corrente = None
                if rinnovo_id not in (None, ""):
                    cur.execute(f"SELECT * FROM {tab} WHERE id = %s LIMIT 1", (int(rinnovo_id),))
                    riga_corrente = cur.fetchone()
                if not riga_corrente and nominativo:
                    cur.execute(
                        f"""
                        SELECT * FROM {tab}
                        WHERE LOWER(COALESCE(nominativo::text, '')) = LOWER(%s)
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (nominativo,),
                    )
                    riga_corrente = cur.fetchone()
                if not riga_corrente:
                    continue

                d_curr = dict(riga_corrente) if isinstance(riga_corrente, dict) else {}
                target_id = d_curr.get("id")
                rich_curr = _to_float_sicuro(d_curr.get("credito_richiesto"), 0.0)
                dato_curr = _to_float_sicuro(d_curr.get("credito_dato"), 0.0)
                nuovo_dato = dato_curr + saldo_crediti_val
                nuovo_resta = max(0.0, rich_curr - nuovo_dato)

                acc_curr = _to_float_sicuro(d_curr.get("importo_acconto"), 0.0)
                imp_curr = _to_float_sicuro(d_curr.get("importo"), 0.0)
                nuovo_acc = acc_curr + saldo_importo_val
                nuovo_imp = max(imp_curr, nuovo_acc)
                nuovo_imp_resta = max(0.0, nuovo_imp - nuovo_acc)

                if note_val is not None:
                    cur.execute(
                        f"""
                        UPDATE {tab}
                        SET data_credito_saldo = %s,
                            numero_credito_saldo = %s,
                            saldo_crediti = %s,
                            credito_dato = %s,
                            credito_resta = %s,
                            importo = %s,
                            importo_acconto = %s,
                            importo_resta = %s,
                            note = %s
                        WHERE id = %s
                        RETURNING id
                        """,
                        (
                            data_credito_saldo,
                            numero_credito_saldo,
                            saldo_crediti_val,
                            nuovo_dato,
                            nuovo_resta,
                            nuovo_imp,
                            nuovo_acc,
                            nuovo_imp_resta,
                            note_val,
                            int(target_id),
                        ),
                    )
                else:
                    cur.execute(
                        f"""
                        UPDATE {tab}
                        SET data_credito_saldo = %s,
                            numero_credito_saldo = %s,
                            saldo_crediti = %s,
                            credito_dato = %s,
                            credito_resta = %s,
                            importo = %s,
                            importo_acconto = %s,
                            importo_resta = %s
                        WHERE id = %s
                        RETURNING id
                        """,
                        (
                            data_credito_saldo,
                            numero_credito_saldo,
                            saldo_crediti_val,
                            nuovo_dato,
                            nuovo_resta,
                            nuovo_imp,
                            nuovo_acc,
                            nuovo_imp_resta,
                            int(target_id),
                        ),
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
    dati = _leggi_calcoli_fallback(tipo="", request=request)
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

    tipo_raw = str(
        data.get("tipo")
        or data.get("Tipo")
        or data.get("categoria")
        or ""
    ).strip()
    if not tipo_raw:
        tipo_raw = "Rinnovo"
    tipo = tipo_raw.capitalize()
    if tipo.lower() == "rinnovo":
        tipo = "Rinnovo"
    elif tipo.lower() == "nuovo":
        tipo = "Nuovo"
    elif tipo.lower() == "omaggio":
        tipo = "Omaggio"

    def _num(chiavi, default=0.0):
        for k in chiavi:
            if k in data and data.get(k) not in (None, ""):
                try:
                    return float(str(data.get(k)).replace(",", "."))
                except Exception:
                    pass
        return float(default)

    data_op = str(data.get("data") or data.get("data_operazione") or "").strip()
    scadenza = str(data.get("scadenza") or "").strip()
    numeraz_trans_crediti = str(
        data.get("NumerazTransCrediti")
        or data.get("numeraz_trans_crediti")
        or data.get("numeraztranscrediti")
        or ""
    ).strip()
    credito_richiesto = _num(
        ["CreditoRichiesto", "credito_richiesto", "num_credito_rich", "creditorichiesto"],
        0.0,
    )
    credito_dato = _num(
        ["CreditoDato", "credito_dato", "num_credito_dato", "creditodato"],
        0.0,
    )
    credito_resta = _num(
        ["CreditoResta", "credito_resta", "num_credito_dare", "creditoresta"],
        credito_richiesto - credito_dato,
    )
    data_credito_rinnovo_rich = str(
        data.get("data_credito_rinnovo_rich")
        or data.get("data_cred_richiesto")
        or data.get("data_cred_rich")
        or ""
    ).strip()
    data_credito_rinnovo_dato = str(
        data.get("data_credito_rinnovo_dato")
        or data.get("data_cred_dato")
        or ""
    ).strip()
    importo_acconto = _num(["ImportoAcconto", "importo_acconto", "importoacconto"], 0.0)
    importo = _num(["importo", "Importo"], importo_acconto)
    importo_resta = _num(
        ["ImportoResta", "importo_resta", "importo_saldo", "importoresta"],
        importo - importo_acconto,
    )
    metodo = str(
        data.get("metodo_pagamento")
        or data.get("pagamento")
        or data.get("modalita_pagamento")
        or ""
    ).strip()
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
                        saldo_crediti NUMERIC DEFAULT 0,
                        data_credito_rinnovo_rich TEXT,
                        data_credito_rinnovo_dato TEXT,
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
                "tipo": tipo,
                "categoria": tipo,
                "data": data_op,
                "scadenza": scadenza,
                "numeraz_trans_crediti": numeraz_trans_crediti,
                "credito_richiesto": credito_richiesto,
                "credito_dato": credito_dato,
                "credito_resta": credito_resta,
                "data_credito_rinnovo_rich": data_credito_rinnovo_rich,
                "data_credito_rinnovo_dato": data_credito_rinnovo_dato,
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
            "tipo": tipo,
            "NumerazTransCrediti": numeraz_trans_crediti,
            "CreditoRichiesto": credito_richiesto,
            "CreditoDato": credito_dato,
            "CreditoResta": credito_resta,
            "data_credito_rinnovo_rich": data_credito_rinnovo_rich,
            "data_credito_rinnovo_dato": data_credito_rinnovo_dato,
            "importo": importo,
            "ImportoAcconto": importo_acconto,
            "ImportoResta": importo_resta,
            "metodo_pagamento": metodo,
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
    data = payload or {}
    if isinstance(data.get("dati"), dict):
        data = data.get("dati")
    if data.get("tipo"):
        tipo_raw = str(data.get("tipo")).strip()
        tl = tipo_raw.lower()
        if tl == "rinnovo":
            data["tipo"] = "Rinnovo"
        elif tl == "nuovo":
            data["tipo"] = "Nuovo"
        elif tl == "omaggio":
            data["tipo"] = "Omaggio"
        if not data.get("categoria"):
            data["categoria"] = data["tipo"]
    return _aggiorna_record_dinamico(item_id, data, request, ("calcoli", "rinnovi", "rinnovo"))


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
                        telefono TEXT,
                        email TEXT,
                        data TEXT,
                        stato TEXT,
                        note TEXT
                    )
                    """
                )
            telefono = str(data.get("telefono") or "").strip()
            email = str(data.get("email") or "").strip()
            data_op = str(data.get("data") or "").strip()
            stato = str(data.get("stato") or "").strip()
            note = str(data.get("note") or "").strip()
            try:
                cur.execute(
                    """
                    INSERT INTO nominativi (nominativo, telefono, email, data, stato, note)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id, nominativo, telefono, email, data, stato, note
                    """,
                    (nominativo, telefono, email, data_op, stato, note),
                )
            except Exception:
                conn.rollback()
                cur.execute(
                    "INSERT INTO nominativi (nominativo) VALUES (%s) RETURNING id, nominativo",
                    (nominativo,),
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
    data = payload or {}
    if isinstance(data.get("dati"), dict):
        data = data.get("dati")
    return _aggiorna_record_dinamico(item_id, data, request)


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
            return rows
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
            return rows
    return []


@app.post("/api/reseller")
@app.post("/api/resellers")
async def api_reseller_crea(request: Request):
    return await _crea_voce_tabella("reseller", request, ("nome", "reseller", "valore", "descrizione"))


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
            return rows
    return []


@app.post("/api/procuratori")
@app.post("/api/procuratore")
async def api_procuratori_crea(request: Request):
    return await _crea_voce_tabella("procuratori", request, ("nome", "procuratore", "valore", "descrizione"))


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
            return rows
    return []


@app.post("/api/operatori")
@app.post("/api/operatore")
@app.post("/api/operatori_it")
@app.post("/api/operatore_it")
async def api_operatori_crea(request: Request):
    return await _crea_voce_tabella("operatori_it", request, ("nome", "operatore", "operatori_it", "valore", "descrizione"))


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
            return rows
    return []


@app.post("/api/server")
@app.post("/api/servers")
async def api_server_crea(request: Request):
    return await _crea_voce_tabella("server", request, ("nome", "server", "valore", "descrizione"))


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
            return rows
    return []


@app.post("/api/sistemi_operativi")
@app.post("/api/sistema_operativo")
@app.post("/api/so")
async def api_sistemi_operativi_crea(request: Request):
    return await _crea_voce_tabella("sistemi_operativi", request, ("nome", "sistema_operativo", "so", "valore", "descrizione"))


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
            return rows
    return []


@app.post("/api/buffett")
@app.post("/api/buffet")
async def api_buffett_crea(request: Request):
    return await _crea_voce_tabella("buffett", request, ("nome", "buffett", "buffet", "valore", "descrizione"))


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
            return rows
    return []


@app.post("/api/dispositivi")
@app.post("/api/dispositivo")
async def api_dispositivi_crea(request: Request):
    return await _crea_voce_tabella("dispositivi", request, ("nome", "dispositivo", "valore", "descrizione"))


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
            return rows
    return []


@app.post("/api/permessi")
@app.post("/api/permesso")
async def api_permessi_crea(request: Request):
    return await _crea_voce_tabella("permessi", request, ("nome", "permesso", "valore", "descrizione"))


@app.delete("/api/permessi/{item_id}")
@app.delete("/api/permesso/{item_id}")
def api_permessi_elimina(item_id: int, request: Request):
    return _elimina_voce_tabella("permessi", item_id, request)


@app.get("/api/tabelle/{table_name}")
@app.get("/api/{table_name}")
def api_tabella_generica_lista(table_name: str, request: Request = None):
    _verifica_utente_se_disponibile(request)
    return _leggi_tabella_semplice(table_name, "id")


@app.post("/api/tabelle/{table_name}")
@app.post("/api/{table_name}")
async def api_tabella_generica_crea(table_name: str, request: Request):
    return await _crea_voce_tabella(table_name, request, ("nome", "valore", "descrizione"))


@app.delete("/api/tabelle/{table_name}/{item_id}")
@app.delete("/api/{table_name}/{item_id}")
def api_tabella_generica_elimina(table_name: str, item_id: int, request: Request):
    return _elimina_voce_tabella(table_name, item_id, request)


# ==================== INGRESSI (Registro Accessi) ====================

def _ensure_ingressi_schema(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ingressi (
            id SERIAL PRIMARY KEY,
            nominativo TEXT DEFAULT '',
            data_ingresso TEXT DEFAULT '',
            ora_entrata TEXT DEFAULT '',
            data_uscita TEXT DEFAULT '',
            ora_uscita TEXT DEFAULT '',
            tempo INTEGER DEFAULT 0,
            form_visualizzato TEXT DEFAULT '',
            posizione TEXT DEFAULT '',
            note TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    for col, tipo in [
        ("nominativo", "TEXT DEFAULT ''"),
        ("data_ingresso", "TEXT DEFAULT ''"),
        ("ora_entrata", "TEXT DEFAULT ''"),
        ("data_uscita", "TEXT DEFAULT ''"),
        ("ora_uscita", "TEXT DEFAULT ''"),
        ("tempo", "INTEGER DEFAULT 0"),
        ("form_visualizzato", "TEXT DEFAULT ''"),
        ("posizione", "TEXT DEFAULT ''"),
        ("note", "TEXT DEFAULT ''"),
    ]:
        try:
            cur.execute(f"ALTER TABLE ingressi ADD COLUMN IF NOT EXISTS {col} {tipo};")
        except Exception:
            pass


def _formatta_ingresso(r) -> dict:
    if isinstance(r, dict):
        d = dict(r)
    else:
        d = {
            "id": r[0] if len(r) > 0 else None,
            "nominativo": r[1] if len(r) > 1 else "",
            "data_ingresso": r[2] if len(r) > 2 else "",
            "ora_entrata": r[3] if len(r) > 3 else "",
            "data_uscita": r[4] if len(r) > 4 else "",
            "ora_uscita": r[5] if len(r) > 5 else "",
            "tempo": r[6] if len(r) > 6 else 0,
            "form_visualizzato": r[7] if len(r) > 7 else "",
            "posizione": r[8] if len(r) > 8 else "",
            "note": r[9] if len(r) > 9 else "",
        }
    return {
        "id": d.get("id"),
        "nominativo": d.get("nominativo") or "",
        "data_ingresso": d.get("data_ingresso") or "",
        "ora_entrata": d.get("ora_entrata") or "",
        "data_uscita": d.get("data_uscita") or "",
        "ora_uscita": d.get("ora_uscita") or "",
        "tempo": int(d.get("tempo") or 0),
        "form_visualizzato": d.get("form_visualizzato") or "",
        "posizione": d.get("posizione") or "",
        "note": d.get("note") or "",
        "created_at": str(d.get("created_at") or ""),
    }


@app.get("/api/ingressi")
def api_ingressi_lista(nominativo: str = "", request: Request = None):
    _verifica_utente_se_disponibile(request)
    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_ingressi_schema(cur)
            if nominativo.strip():
                cur.execute(
                    """SELECT * FROM ingressi
                       WHERE LOWER(COALESCE(nominativo,'')) = LOWER(%s)
                       ORDER BY id DESC""",
                    (nominativo.strip(),)
                )
            else:
                cur.execute("SELECT * FROM ingressi ORDER BY id DESC")
            rows = cur.fetchall() or []
        conn.commit()
        return [_formatta_ingresso(r) for r in rows]
    except Exception as e:
        if conn:
            try: conn.rollback()
            except: pass
        raise HTTPException(status_code=500, detail=f"Errore lettura ingressi: {e}")
    finally:
        if conn:
            try: conn.close()
            except: pass


@app.get("/api/ingressi/dettaglio")
def api_ingressi_dettaglio(nominativo: str = "", request: Request = None):
    return api_ingressi_lista(nominativo=nominativo, request=request)


@app.put("/api/ingressi")
@app.post("/api/ingressi")
async def api_ingressi_salva(request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        payload = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    dati = payload.get("dati") if isinstance(payload.get("dati"), dict) else payload

    nominativo = str(dati.get("nominativo") or "").strip()
    if not nominativo:
        raise HTTPException(status_code=400, detail="Nominativo obbligatorio")

    data_ingresso = str(dati.get("data_ingresso") or "").strip()
    ora_entrata = str(dati.get("ora_entrata") or "").strip()
    data_uscita = str(dati.get("data_uscita") or "").strip()
    ora_uscita = str(dati.get("ora_uscita") or "").strip()
    tempo = int(dati.get("tempo") or 0)
    form_vis = str(dati.get("form_visualizzato") or "").strip()
    posizione = str(dati.get("posizione") or "").strip()
    note = str(dati.get("note") or "").strip()

    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_ingressi_schema(cur)
            cur.execute("""
                INSERT INTO ingressi (
                    nominativo, data_ingresso, ora_entrata,
                    data_uscita, ora_uscita, tempo,
                    form_visualizzato, posizione, note
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *;
            """, (
                nominativo, data_ingresso, ora_entrata,
                data_uscita, ora_uscita, tempo,
                form_vis, posizione, note
            ))
            row = cur.fetchone()
        conn.commit()
        return {"ok": True, "record": _formatta_ingresso(row) if row else {}}
    except Exception as e:
        if conn:
            try: conn.rollback()
            except: pass
        raise HTTPException(status_code=500, detail=f"Errore salvataggio ingresso: {e}")
    finally:
        if conn:
            try: conn.close()
            except: pass


@app.delete("/api/ingressi/{item_id}")
def api_ingressi_elimina(item_id: int, request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database non disponibile: {e}")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            _ensure_ingressi_schema(cur)
            cur.execute("DELETE FROM ingressi WHERE id = %s RETURNING id;", (int(item_id),))
            deleted = cur.fetchone()
            if not deleted:
                raise HTTPException(status_code=404, detail="Ingresso non trovato")
        conn.commit()
        return {"ok": True, "id": item_id}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            try: conn.rollback()
            except: pass
        raise HTTPException(status_code=500, detail=f"Errore eliminazione ingresso: {e}")
    finally:
        if conn:
            try: conn.close()
            except: pass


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
```[cite: 19]

### Come collegare l'apertura dal bot / menu per l'utente corrente
* Quando apri `scadenziario.html` da Telegram WebApp, passa l'utente o il `telegram_id` nell'URL (es. `[https://agenda-webapp.onrender.com/scadenziario.html?utente=Claudio%20Sormano](https://agenda-webapp.onrender.com/scadenziario.html?utente=Claudio%20Sormano)`) oppure lascia che lo risolva tramite `initData` / record in `amici` e ultimo record in `ingressi`[cite: 17, 18, 19].
* Verifica aprendo `/scadenziario.html` con l'utente **Claudio Sormano**: nel badge in alto compare `Utente: Claudio Sormano`, vengono mostrate solo le sue scadenze e sulle schede restano unicamente **Note / Dettaglio** e **Richiesta**[cite: 15, 19].