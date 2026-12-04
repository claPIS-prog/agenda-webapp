import os
import re
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import amici

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Agenda WebApp")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registra tutte le rotte di amici.py (/api/amici, /amici.html, /lista_amici.html, ecc.)
app.include_router(amici.router)

# Carica eventuali router aggiuntivi presenti nel repository senza bloccare l'avvio se assenti
for _modulo_nome in ("evasione", "contabilita", "rinnovi", "sicurezza", "resoconto", "personale"):
    try:
        _mod = __import__(_modulo_nome)
        _sub_router = getattr(_mod, "router", None)
        if _sub_router is not None:
            app.include_router(_sub_router)
    except Exception:
        pass

HTML_ALIASES = {
    "contabilita_dettaglio": ["contabilita_dettagli1.html", "contabilita_dettaglio.html"],
    "contabilita_dettagli": ["contabilita_dettagli1.html", "contabilita_dettaglio.html"],
    "tabella": ["tabelle.html", "tabella.html"],
    "tabelle": ["tabelle.html", "tabella.html"],
    "rinnovi_saldati": ["rinnovi_saldati.html", "lista_rinnovi.html", "lista_rinnovi_2.html"],
    "amici": ["amici.html", "amici_4.html"],
    "lista_amici": ["lista_amici.html", "lista_amici_3.html"],
    "personale": ["personale.html"],
    "scadenziario": ["scadenziario.html"],
    "rinnovopers": ["Rinnovopers.html", "rinnovopers.html"],
}


def _nome_tabella_sicuro(nome: str) -> str:
    pulito = re.sub(r"[^a-zA-Z0-9_]", "", (nome or "").strip().lower())
    return pulito


def _risolvi_file_html(nome_pagina: str) -> Path | None:
    chiave = (nome_pagina or "").strip()
    if chiave.endswith(".html"):
        chiave_base = chiave[:-5]
    else:
        chiave_base = chiave

    candidati = []
    if chiave:
        candidati.append(chiave if chiave.endswith(".html") else f"{chiave}.html")
    if chiave_base.lower() in HTML_ALIASES:
        candidati.extend(HTML_ALIASES[chiave_base.lower()])

    for nome_file in candidati:
        for cartella in (BASE_DIR, BASE_DIR / "static", BASE_DIR / "templates"):
            percorso = cartella / nome_file
            if percorso.is_file():
                return percorso
    return None


@app.get("/health")
def healthcheck():
    return {"ok": True, "status": "live"}


@app.get("/")
def index():
    for default_page in ("index.html", "home.html", "amici.html", "amici_4.html"):
        p = _risolvi_file_html(default_page)
        if p is not None:
            return FileResponse(p)
    return JSONResponse({"ok": True, "app": "Agenda WebApp"})


@app.get("/{pagina}.html")
def servi_pagina_html(pagina: str):
    percorso = _risolvi_file_html(f"{pagina}.html")
    if percorso is None:
        raise HTTPException(status_code=404, detail=f"Pagina {pagina}.html non trovata.")
    return FileResponse(percorso)


if (BASE_DIR / "static").is_dir():
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)