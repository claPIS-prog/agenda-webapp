import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent

try:
    import bot as telegram_bot
except Exception as e:
    telegram_bot = None
    print(f"Avviso import bot: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    bot_app = None
    if telegram_bot is not None and hasattr(telegram_bot, "get_application"):
        try:
            bot_app = telegram_bot.get_application()
            if bot_app is not None:
                await bot_app.initialize()
                await bot_app.start()
        except Exception as e:
            print(f"Avviso avvio bot Telegram in lifespan: {e}")
            bot_app = None
    try:
        yield
    finally:
        if bot_app is not None:
            try:
                await bot_app.stop()
            except Exception as e:
                print(f"Avviso stop bot Telegram: {e}")
            try:
                await bot_app.shutdown()
            except Exception as e:
                print(f"Avviso shutdown bot Telegram: {e}")


app = FastAPI(title="Agenda WebApp", lifespan=lifespan)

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

if telegram_bot is not None and hasattr(telegram_bot, "router"):
    app.include_router(telegram_bot.router)


def _trova_html(nome_file: str) -> Path | None:
    for cartella in (BASE_DIR, BASE_DIR / "routers", BASE_DIR / "static", BASE_DIR / "templates"):
        p = cartella / nome_file
        if p.is_file():
            return p
    return None


@app.api_route("/health", methods=["GET", "HEAD"])
def healthcheck():
    return {"ok": True, "status": "live"}


@app.api_route("/", methods=["GET", "HEAD"])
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