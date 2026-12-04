import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Agenda WebApp")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for _router_file in sorted((BASE_DIR / "routers").glob("*.py")) if (BASE_DIR / "routers").is_dir() else []:
    if _router_file.stem == "__init__":
        continue
    _mod = __import__(f"routers.{_router_file.stem}", fromlist=["router"])
    _r = getattr(_mod, "router", None)
    if _r is not None:
        app.include_router(_r)


def _trova_html(nome_file: str) -> Path | None:
    for cartella in (BASE_DIR, BASE_DIR / "routers", BASE_DIR / "static", BASE_DIR / "templates"):
        p = cartella / nome_file
        if p.is_file():
            return p
    return None


@app.get("/health")
def healthcheck():
    return {"ok": True, "status": "live"}


@app.get("/")
def index():
    for nome in ("index.html", "home.html", "amici.html"):
        p = _trova_html(nome)
        if p is not None:
            return FileResponse(p)
    return JSONResponse({"ok": True, "app": "Agenda WebApp"})


@app.get("/{pagina}.html")
def servi_html(pagina: str):
    p = _trova_html(f"{pagina}.html")
    if p is None:
        raise HTTPException(status_code=404, detail=f"{pagina}.html non trovato")
    return FileResponse(p)


if (BASE_DIR / "static").is_dir():
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), reload=False)
