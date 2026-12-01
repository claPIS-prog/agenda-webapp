import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
import psycopg2

BASE_DIR = Path(__file__).resolve().parent
router = APIRouter()


def _get_pg_conn():
    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        raise HTTPException(status_code=500, detail="DATABASE_URL non configurata.")
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    return psycopg2.connect(db_url)


def _tabella_esiste(cur, nome_tabella: str) -> bool:
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
        );
        """,
        (nome_tabella,),
    )
    row = cur.fetchone()
    return bool(row and row[0])


def _colonne_tabella(cur, nome_tabella: str) -> set:
    cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s;
        """,
        (nome_tabella,),
    )
    return {r[0] for r in cur.fetchall()}


def _calcola_crediti_acquistati_e_pagamenti(cur) -> tuple[float, float]:
    """
    Restituisce (totale_crediti_acquistati, totale_pagamenti_per_acquisti)
    leggendo e sommando dai record dei crediti acquistati.
    """
    tabelle_candidate = [
        "acquisti_crediti",
        "crediti_acquistati",
        "movimenti_crediti",
        "crediti",
    ]

    for tab in tabelle_candidate:
        if not _tabella_esiste(cur, tab):
            continue
        cols = _colonne_tabella(cur, tab)

        col_qta = None
        for c in ("crediti_acquistati", "quantita_crediti", "qta_crediti", "crediti", "quantita", "qta"):
            if c in cols:
                col_qta = c
                break

        col_pagato = None
        for c in (
            "importo_pagato",
            "pagamenti_per_acquisti",
            "costo_acquisto",
            "importo_acquisto",
            "totale_pagato",
            "prezzo_totale",
            "importo",
            "totale",
            "prezzo",
        ):
            if c in cols:
                col_pagato = c
                break

        if not col_qta and not col_pagato:
            continue

        where_parts = []
        if "tipo" in cols:
            where_parts.append("(LOWER(COALESCE(tipo, '')) LIKE '%%acquist%%' OR LOWER(COALESCE(tipo, '')) LIKE '%%caric%%')")
        if "causale" in cols:
            where_parts.append("(LOWER(COALESCE(causale, '')) LIKE '%%acquist%%')")

        where_sql = ""
        if where_parts and tab in ("movimenti_crediti", "crediti"):
            where_sql = " WHERE " + " OR ".join(where_parts)

        expr_qta = f"COALESCE(SUM(COALESCE({col_qta}::numeric, 0)), 0)" if col_qta else "0"
        expr_pagato = f"COALESCE(SUM(COALESCE({col_pagato}::numeric, 0)), 0)" if col_pagato else "0"

        cur.execute(f"SELECT {expr_qta}, {expr_pagato} FROM {tab}{where_sql};")
        res = cur.fetchone()
        if res:
            qta_val = round(float(res[0] or 0.0), 2)
            pag_val = round(float(res[1] or 0.0), 2)
            if qta_val > 0 or pag_val > 0 or tab in ("acquisti_crediti", "crediti_acquistati"):
                return qta_val, pag_val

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
                crediti_acquistati, pagamenti_per_acquisti = _calcola_crediti_acquistati_e_pagamenti(cur)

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