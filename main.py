import json
import os
import re
from datetime import date, datetime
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
    "rinnovi_saldati": ["rinnovi_saldati.html", "lista_rinnovi.html", "lista_rinnovi_2.html"],
    "amici": ["amici_4.html", "amici.html"],
    "lista_amici": ["lista_amici_3.html", "lista_amici.html"],
    "personale": ["personale.html"],
    "scadenziario": ["scadenziario.html"],
    "rinnovopers": ["RinnovoPers.html", "rinnovopers.html"],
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
    nomi_candidati = HTML_ALIASES.get(safe_name.lower(), [f"{safe_name}.html", f"{safe_name.lower()}.html"])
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


def _estrai_payload_dati(raw_body) -> dict:
    try:
        from db import estrai_dati
        d = estrai_dati(raw_body)
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    if isinstance(raw_body, dict):
        if isinstance(raw_body.get("dati"), dict):
            return raw_body["dati"]
        return raw_body
    return {}


def _to_int_sicuro(val, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def _to_float_sicuro(val, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def _salva_rinnovo_db(d: dict) -> dict:
    try:
        from db import db_conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Modulo db non disponibile: {e}")

    nominativo = str(d.get("nominativo") or d.get("nome") or d.get("cliente") or "").strip()
    if not nominativo:
        raise HTTPException(status_code=400, detail="Nominativo obbligatorio")

    nominativo_id_raw = d.get("nominativo_id")
    nominativo_id = _to_int_sicuro(nominativo_id_raw, None) if nominativo_id_raw not in (None, "") else None

    tipo = str(d.get("tipo") or "rinnovo").strip()
    data_op = str(d.get("data_operazione") or d.get("data") or date.today().isoformat()).strip()
    mesi = _to_int_sicuro(d.get("mesi"), 12)
    scadenza = str(d.get("scadenza") or d.get("data_fine") or "").strip()

    acc = _to_float_sicuro(d.get("importo_acconto", d.get("acconto")), 0.0)
    sal_raw = d.get("importo_saldo", d.get("importo_resta", d.get("saldo")))
    imp_raw = d.get("importo")
    if imp_raw not in (None, ""):
        importo = _to_float_sicuro(imp_raw, 0.0)
    elif sal_raw not in (None, ""):
        importo = round(acc + _to_float_sicuro(sal_raw, 0.0), 2)
    else:
        importo = acc
    saldo = round(importo - acc, 2)

    mod_pag = str(
        d.get("metodo_pagamento")
        or d.get("modalita_pagamento")
        or d.get("pagamento")
        or ""
    ).strip()

    cred_id_raw = d.get("credito_id")
    credito_id = _to_int_sicuro(cred_id_raw, None) if cred_id_raw not in (None, "") else None
    numeraz_cred = str(
        d.get("numeraz_trans_crediti")
        or d.get("NumerazTransCrediti")
        or (f"#{credito_id}" if credito_id else "")
    ).strip()

    cred_rich = _to_int_sicuro(d.get("num_credito_rich", d.get("credito_richiesto")), 0)
    cred_dato = _to_int_sicuro(d.get("num_credito_dato", d.get("credito_dato")), 0)
    cred_saldo_raw = d.get("num_credito_dare", d.get("credito_resta", d.get("credito_saldo")))
    cred_saldo = _to_int_sicuro(cred_saldo_raw, cred_rich - cred_dato) if cred_saldo_raw not in (None, "") else (cred_rich - cred_dato)

    data_cred_rich = str(d.get("data_credito_rinnovo_rich") or "").strip()
    data_cred_dato = str(d.get("data_credito_rinnovo_dato") or "").strip()
    note = str(d.get("note") or d.get("informazioni") or "").strip()
    creato_il = datetime.now().isoformat()

    mappa_valori = {
        "nominativo_id": nominativo_id,
        "nominativo": nominativo,
        "nome": nominativo,
        "cliente": nominativo,
        "tipo": tipo,
        "data": data_op,
        "data_operazione": data_op,
        "mesi": mesi,
        "scadenza": scadenza,
        "data_fine": scadenza,
        "importo": importo,
        "importo_acconto": acc,
        "acconto": acc,
        "importo_saldo": saldo,
        "importo_resta": saldo,
        "saldo": saldo,
        "metodo_pagamento": mod_pag,
        "modalita_pagamento": mod_pag,
        "pagamento": mod_pag,
        "credito_id": credito_id,
        "numeraz_trans_crediti": numeraz_cred,
        "NumerazTransCrediti": numeraz_cred,
        "num_credito_rich": cred_rich,
        "credito_richiesto": cred_rich,
        "num_credito_dato": cred_dato,
        "credito_dato": cred_dato,
        "num_credito_dare": cred_saldo,
        "credito_resta": cred_saldo,
        "credito_saldo": cred_saldo,
        "data_credito_rinnovo_rich": data_cred_rich,
        "data_credito_rinnovo_dato": data_cred_dato,
        "note": note,
        "informazioni": note,
        "creato_il": creato_il,
    }

    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.rinnovi') AS tab")
            tab_row = cur.fetchone()
            tab_exists = bool(
                tab_row and (tab_row["tab"] if isinstance(tab_row, dict) else tab_row[0])
            )
            if not tab_exists:
                cur.execute(
                    """
                    CREATE TABLE rinnovi (
                        id SERIAL PRIMARY KEY,
                        nominativo_id INTEGER,
                        nominativo TEXT NOT NULL,
                        tipo TEXT,
                        data TEXT,
                        data_operazione TEXT,
                        mesi INTEGER DEFAULT 12,
                        scadenza TEXT,
                        importo NUMERIC(12,2) DEFAULT 0,
                        importo_acconto NUMERIC(12,2) DEFAULT 0,
                        importo_saldo NUMERIC(12,2) DEFAULT 0,
                        importo_resta NUMERIC(12,2) DEFAULT 0,
                        metodo_pagamento TEXT,
                        modalita_pagamento TEXT,
                        credito_id INTEGER,
                        numeraz_trans_crediti TEXT,
                        num_credito_rich INTEGER DEFAULT 0,
                        num_credito_dato INTEGER DEFAULT 0,
                        num_credito_dare INTEGER DEFAULT 0,
                        data_credito_rinnovo_rich TEXT,
                        data_credito_rinnovo_dato TEXT,
                        note TEXT,
                        creato_il TEXT
                    )
                    """
                )

            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'rinnovi' AND column_name <> 'id'
                """
            )
            cols_rows = cur.fetchall() or []
            colonne_db = [
                (r["column_name"] if isinstance(r, dict) else r[0]) for r in cols_rows
            ]

            cols_insert = []
            placeholders = []
            params = []
            for col in colonne_db:
                if col in mappa_valori:
                    cols_insert.append(col)
                    placeholders.append("%s")
                    params.append(mappa_valori[col])

            if not cols_insert:
                raise HTTPException(status_code=500, detail="Nessuna colonna compatibile nella tabella rinnovi")

            sql = (
                f"INSERT INTO rinnovi ({', '.join(cols_insert)}) "
                f"VALUES ({', '.join(placeholders)}) RETURNING id"
            )
            cur.execute(sql, params)
            row = cur.fetchone()
            record_id = row["id"] if isinstance(row, dict) else (row[0] if row else None)

            if scadenza and nominativo:
                try:
                    cur.execute("SELECT to_regclass('public.nominativi') AS tab_nom")
                    nom_row = cur.fetchone()
                    if nom_row and (nom_row["tab_nom"] if isinstance(nom_row, dict) else nom_row[0]):
                        if nominativo_id is not None:
                            cur.execute(
                                "UPDATE nominativi SET data_fine = %s WHERE id = %s",
                                (scadenza, nominativo_id),
                            )
                        else:
                            cur.execute(
                                "UPDATE nominativi SET data_fine = %s WHERE LOWER(TRIM(nominativo)) = LOWER(%s)",
                                (scadenza, nominativo),
                            )
                except Exception:
                    pass

        conn.commit()
        return {"ok": True, "id": record_id, "nominativo": nominativo, "importo": importo, "saldo": saldo}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Errore salvataggio rinnovo: {e}")
    finally:
        conn.close()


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


@app.post("/api/salva_rinnovo")
@app.post("/api/rinnovo")
@app.post("/api/rinnovi")
async def api_salva_rinnovo(request: Request):
    _verifica_utente_se_disponibile(request)
    try:
        raw_body = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON non valido: {e}")
    d = _estrai_payload_dati(raw_body)
    return _salva_rinnovo_db(d)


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


@app.get("/api/tabelle/{table_name}")
@app.get("/api/{table_name}")
def api_tabella_generica_lista(table_name: str, request: Request = None):
    _verifica_utente_se_disponibile(request)
    return _leggi_tabella_semplice(table_name, "id")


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