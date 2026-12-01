import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
import psycopg2

BASE_DIR = Path(__file__).resolve().parent
router = APIRouter()


def _get_pg_conn():
    try:
        from db import db_conn
        return db_conn()
    except Exception:
        pass

    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        raise HTTPException(status_code=500, detail="DATABASE_URL non configurata.")
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    return psycopg2.connect(db_url)


def _val(row, key: str, idx: int = 0):
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get(key)
    return row[idx] if len(row) > idx else None


def _to_float(val, default: float = 0.0) -> float:
    if val is None or str(val).strip() == "":
        return float(default)
    pulito = str(val).replace("€", "").replace(" ", "").replace(",", ".").strip()
    try:
        num = float(pulito)
        return num if num == num else float(default)
    except Exception:
        return float(default)


def _tabella_esiste(cur, nome_tabella: str) -> bool:
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
        ) AS esiste;
        """,
        (nome_tabella,),
    )
    row = cur.fetchone()
    return bool(_val(row, "esiste", 0))


def _colonne_tabella(cur, nome_tabella: str) -> set:
    cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s;
        """,
        (nome_tabella,),
    )
    rows = cur.fetchall() or []
    return {str(_val(r, "column_name", 0)) for r in rows}


def _estrai_somma_riga_acquisto(row_dict: dict, cols: set) -> tuple[float, float]:
    """
    Estrae (crediti_acquistati_riga, pagamento_acquisto_riga) da una riga di tabella.
    """
    qta_keys = (
        "crediti_acquistati",
        "quantita_crediti",
        "qta_crediti",
        "num_crediti",
        "numero_crediti",
        "crediti",
        "quantita",
        "qta",
    )
    pag_keys = (
        "pagamenti_per_acquisti",
        "importo_pagato",
        "costo_acquisto",
        "costo_acquisti",
        "importo_acquisto",
        "totale_pagato",
        "prezzo_totale",
        "costo_totale",
        "importo",
        "totale",
        "prezzo",
        "costo",
    )
    unit_keys = (
        "costo_unitario",
        "prezzo_unitario",
        "costo_credito",
        "prezzo_credito",
        "tariffa_credito",
    )

    qta = 0.0
    for k in qta_keys:
        if k in cols and row_dict.get(k) not in (None, ""):
            qta = _to_float(row_dict.get(k), 0.0)
            break

    pag = 0.0
    for k in pag_keys:
        if k in cols and row_dict.get(k) not in (None, ""):
            pag = _to_float(row_dict.get(k), 0.0)
            break

    if pag == 0.0 and qta > 0.0:
        for uk in unit_keys:
            if uk in cols and row_dict.get(uk) not in (None, ""):
                unit_val = _to_float(row_dict.get(uk), 0.0)
                if unit_val > 0.0:
                    pag = qta * unit_val
                    break

    return qta, pag


def _calcola_crediti_acquistati_e_pagamenti(
    cur,
    reseller_da: str = "",
    reseller_a: str = "",
) -> tuple[float, float]:
    """
    Restituisce (totale_crediti_acquistati, totale_pagamenti_per_acquisti)
    leggendo e sommando dai record dei crediti acquistati nel periodo.
    """
    tabelle_candidate = [
        "acquisti_crediti",
        "crediti_acquistati",
        "acquisti",
        "carichi_crediti",
        "movimenti_crediti",
        "crediti",
    ]

    for tab in tabelle_candidate:
        if not _tabella_esiste(cur, tab):
            continue
        cols = _colonne_tabella(cur, tab)

        col_qta = next(
            (
                c
                for c in (
                    "crediti_acquistati",
                    "quantita_crediti",
                    "qta_crediti",
                    "num_crediti",
                    "numero_crediti",
                    "crediti",
                    "quantita",
                    "qta",
                )
                if c in cols
            ),
            None,
        )
        col_pag = next(
            (
                c
                for c in (
                    "pagamenti_per_acquisti",
                    "importo_pagato",
                    "costo_acquisto",
                    "costo_acquisti",
                    "importo_acquisto",
                    "totale_pagato",
                    "prezzo_totale",
                    "costo_totale",
                    "importo",
                    "totale",
                    "prezzo",
                    "costo",
                )
                if c in cols
            ),
            None,
        )

        if not col_qta and not col_pag:
            continue

        where_clauses = []
        params = []

        if tab in ("movimenti_crediti", "crediti"):
            conds_tipo = []
            for filtro_col in ("tipo", "causale", "operazione", "categoria", "descrizione"):
                if filtro_col in cols:
                    conds_tipo.append(
                        f"(LOWER(COALESCE({filtro_col}::text, '')) LIKE '%%acquist%%' "
                        f"OR LOWER(COALESCE({filtro_col}::text, '')) LIKE '%%caric%%')"
                    )
            if conds_tipo:
                where_clauses.append("(" + " OR ".join(conds_tipo) + ")")

        col_res = next((c for c in ("reseller", "fornitore", "provider") if c in cols), None)
        if col_res and reseller_da.strip():
            where_clauses.append(f"LOWER(COALESCE({col_res}::text, '')) >= LOWER(%s)")
            params.append(reseller_da.strip())
        if col_res and reseller_a.strip():
            where_clauses.append(f"LOWER(COALESCE({col_res}::text, '')) <= LOWER(%s)")
            params.append(reseller_a.strip())

        where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        cur.execute(f"SELECT * FROM {tab}{where_sql};", params)
        rows = cur.fetchall() or []

        tot_qta = 0.0
        tot_pag = 0.0
        for r in rows:
            rd = dict(r) if isinstance(r, dict) else {}
            if not isinstance(r, dict):
                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = %s
                    ORDER BY ordinal_position;
                    """,
                    (tab,),
                )
                col_names = [str(_val(c_row, "column_name", 0)) for c_row in (cur.fetchall() or [])]
                rd = {col_names[i]: r[i] for i in range(min(len(col_names), len(r)))}

            q_r, p_r = _estrai_somma_riga_acquisto(rd, cols)
            tot_qta += q_r
            tot_pag += p_r

        tot_qta = round(tot_qta, 2)
        tot_pag = round(tot_pag, 2)

        if tot_qta > 0.0 or tot_pag > 0.0 or tab in ("acquisti_crediti", "crediti_acquistati", "acquisti"):
            return tot_qta, tot_pag

    return 0.0, 0.0


@router.get("/resoconto.html")
def pagina_resoconto():
    percorso = BASE_DIR / "resoconto.html"
    if not percorso.exists():
        raise HTTPException(status_code=404, detail="resoconto.html non trovato.")
    return FileResponse(percorso)


@router.get("/api/resoconto")
def ottieni_resoconto(
    nominativo_da: Optional[str] = Query(default=""),
    nominativo_a: Optional[str] = Query(default=""),
    reseller_da: Optional[str] = Query(default=""),
    reseller_a: Optional[str] = Query(default=""),
):
    conn = None
    try:
        conn = _get_pg_conn()
        with conn:
            with conn.cursor() as cur:
                crediti_acquistati, pagamenti_per_acquisti = _calcola_crediti_acquistati_e_pagamenti(
                    cur,
                    reseller_da=reseller_da or "",
                    reseller_a=reseller_a or "",
                )

        return {
            "ok": True,
            "filtri": {
                "nominativo_da": nominativo_da or "",
                "nominativo_a": nominativo_a or "",
                "reseller_da": reseller_da or "",
                "reseller_a": reseller_a or "",
            },
            "crediti_acquistati": crediti_acquistati,
            "pagamenti_per_acquisti": pagamenti_per_acquisti,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Errore calcolo resoconto: {exc}",
        ) from exc
    finally:
        if conn is not None:
            conn.close()