import re
import tempfile
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import baza, prenos

TUKAJ = Path(__file__).parent
RAZVRSTITVE = {
    "dodano": ("Zadnje dodano", "s.dodano DESC, s.id"),
    "naslov": ("Naslov", "s.iskanje, s.id"),
    "izid": ("Datum izida", "s.izid = '', s.izid DESC, s.iskanje"),
    "ocena": ("Ocena", "s.ocena IS NULL, s.ocena DESC, s.iskanje"),
}
MESECI = ["januar", "februar", "marec", "april", "maj", "junij", "julij",
          "avgust", "september", "oktober", "november", "december"]
OBLIKE = {"fizicno": "Fizično", "digitalno": "Digitalno"}


@asynccontextmanager
async def zivljenje(_):
    baza.pripravi()
    yield


app = FastAPI(title="Attic Support", lifespan=zivljenje, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=TUKAJ / "static"), name="static")
predloge = Jinja2Templates(directory=TUKAJ / "templates")


def sklanjaj(n: int, ena: str, dve: str, tri: str, pet: str) -> str:
    oblika = {1: ena, 2: dve, 3: tri, 4: tri}.get(n % 100, pet)
    return f"{n} {oblika}"


def datum(vrednost: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}", vrednost):  # Dan ni znan.
        leto, mesec = vrednost.split("-")
        return f"{MESECI[int(mesec) - 1]} {leto}"
    try:
        d = datetime.fromisoformat(vrednost)
    except ValueError:
        return vrednost
    return f"{d.day}. {d.month}. {d.year}"


predloge.env.filters["datum"] = datum
predloge.env.filters["stevilo"] = lambda x: f"{x:g}".replace(".", ",")
predloge.env.globals["sklanjaj"] = sklanjaj
# Ob posodobitvi brskalnik zanesljivo naloži nove datoteke.
predloge.env.globals["razlicica"] = int(
    max(p.stat().st_mtime for p in (TUKAJ / "static").iterdir())
)


@app.middleware("http")
async def varnost(request: Request, naprej):
    # Tuja spletna stran ne sme prek tvojega brskalnika sprožiti uvoza.
    izvor = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and izvor is not None:
        if urlsplit(izvor).netloc != request.headers.get("host"):
            return PlainTextResponse("Zahteva prihaja z druge strani.", status_code=403)
    odgovor = await naprej(request)
    odgovor.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    odgovor.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/slike/") and odgovor.status_code == 200:
        odgovor.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return odgovor


def razdeli(zanri: str) -> list[str]:
    return [z.strip() for z in zanri.split(";") if z.strip()]


def dodaj_izvode(db, stvari) -> list[dict]:
    izvodi: dict[int, list] = {}
    for i in db.execute(
        "SELECT i.*, p.ime AS platforma FROM izvod i JOIN platforma p ON p.id = i.platforma_id"
        " ORDER BY p.vrstni_red, p.ime, i.oblika DESC"
    ):
        izvodi.setdefault(i["stvar_id"], []).append(i)
    izhod = []
    for s in stvari:
        s = dict(s)
        s["zanri"] = razdeli(s["zanri"])
        s["izvodi"] = [
            {
                "ime": i["platforma"] if s["vrsta_id"] == "figurica"
                else f"{i['platforma']}, {OBLIKE[i['oblika']].lower()}",
                "opomba": i["opomba"],
                "dodano": i["dodano"],
            }
            for i in izvodi.get(s["id"], [])
        ]
        sirina, visina = s["slika_sirina"], s["slika_visina"]
        # Pokončne naslovnice zapolnijo okvir, drugih slik ne obrežemo.
        s["zapolni"] = bool(s["vrsta_id"] != "figurica" and sirina and 0.58 <= sirina / visina <= 0.8)
        izhod.append(s)
    return izhod


@app.get("/")
def zbirka(
    request: Request, q: str = "", vrsta: str = "", platforma: str = "",
    oblika: str = "", zanr: str = "", razvrsti: str = "dodano", pogled: str = "mreza",
):
    razvrsti = razvrsti if razvrsti in RAZVRSTITVE else "dodano"
    pogled = pogled if pogled in ("mreza", "tabela") else "mreza"
    oblika = oblika if oblika in OBLIKE else ""
    pogoji, vrednosti = ["1"], []
    for beseda in prenos.normaliziraj(q).split():
        pogoji.append("instr(s.iskanje, ?)")
        vrednosti.append(beseda)
    if vrsta:
        pogoji.append("s.vrsta_id = ?")
        vrednosti.append(vrsta)
    if zanr:
        pogoji.append("instr('; ' || s.zanri || ';', '; ' || ? || ';')")
        vrednosti.append(zanr)
    izvod = []
    if platforma:
        izvod.append("p.ime = ?")
        vrednosti.append(platforma)
    if oblika:
        izvod.append("i.oblika = ?")
        vrednosti.append(oblika)
    if izvod:  # Platforma in oblika morata veljati za isti izvod.
        pogoji.append(
            "EXISTS (SELECT 1 FROM izvod i JOIN platforma p ON p.id = i.platforma_id"
            f" WHERE i.stvar_id = s.id AND {' AND '.join(izvod)})"
        )
    with baza.povezava() as db:
        stvari = dodaj_izvode(db, db.execute(
            f"SELECT s.* FROM stvar s WHERE {' AND '.join(pogoji)} ORDER BY {RAZVRSTITVE[razvrsti][1]}",
            vrednosti,
        ).fetchall())
        vrste = db.execute(
            "SELECT v.*, (SELECT count(*) FROM stvar s WHERE s.vrsta_id = v.id) AS n"
            " FROM vrsta v ORDER BY v.vrstni_red"
        ).fetchall()
        platforme = db.execute(
            "SELECT p.ime, p.vrsta_id, count(DISTINCT i.stvar_id) AS n FROM platforma p"
            " JOIN izvod i ON i.platforma_id = p.id JOIN vrsta v ON v.id = p.vrsta_id"
            " GROUP BY p.id ORDER BY v.vrstni_red, p.vrstni_red, p.ime"
        ).fetchall()
        zanri = Counter(
            z for v in db.execute("SELECT zanri FROM stvar WHERE zanri != ''") for z in razdeli(v["zanri"])
        )
        skupaj = prenos.stevci(db)
    return predloge.TemplateResponse(request, "zbirka.html", {
        "stvari": stvari, "vrste": vrste, "platforme": platforme, "zanri": sorted(zanri.items(), key=lambda z: prenos.normaliziraj(z[0])), "skupaj": skupaj,
        "razvrstitve": {k: v[0] for k, v in RAZVRSTITVE.items()}, "oblike": OBLIKE,
        "izbor": {"q": q, "vrsta": vrsta, "platforma": platforma, "oblika": oblika, "zanr": zanr,
                  "razvrsti": razvrsti, "pogled": pogled},
        "filtrirano": bool(q.strip() or vrsta or platforma or oblika or zanr),
    })


@app.get("/stvar/{stvar_id}")
def stvar(request: Request, stvar_id: int):
    with baza.povezava() as db:
        vrstica = db.execute(
            "SELECT s.*, v.ime AS vrsta FROM stvar s JOIN vrsta v ON v.id = s.vrsta_id WHERE s.id = ?",
            (stvar_id,),
        ).fetchone()
        if not vrstica:
            raise HTTPException(404)
        s = dodaj_izvode(db, [vrstica])[0]
    return predloge.TemplateResponse(request, "stvar.html", {"s": s})


@app.get("/slike/{ime}")
def slika(ime: str):
    pot = baza.SLIKE / ime
    if not re.fullmatch(r"[0-9a-f]{24}\.(webp|jpg|png)", ime) or not pot.is_file():
        raise HTTPException(404)
    return FileResponse(pot)


@app.get("/nastavitve")
def nastavitve(request: Request):
    kopije = sorted((p.stem.removeprefix("zbirka-")[:8] for p in baza.KOPIJE.glob("zbirka-*.db")), reverse=True)
    return predloge.TemplateResponse(request, "nastavitve.html", {
        "kopije": [f"{k[:4]}-{k[4:6]}-{k[6:]}" for k in kopije],
    })


@app.get("/uvoz")
def uvoz_stran(request: Request):
    return predloge.TemplateResponse(request, "uvoz.html", {})


@app.post("/uvoz")
def uvoz(request: Request, paket: UploadFile = File(), nacin: str = Form("dopolni")):
    try:
        izid = prenos.uvozi(paket.file, zamenjaj=nacin == "zamenjaj")
    except prenos.NapakaUvoza as e:
        return predloge.TemplateResponse(request, "uvoz.html", {"napaka": str(e)}, status_code=422)
    return predloge.TemplateResponse(request, "uvoz.html", {"izid": izid})


@app.get("/izvoz.{oblika}")
def izvoz(oblika: str):
    vrste = {"zip": "application/zip", "json": "application/json", "csv": "text/csv; charset=utf-8"}
    if oblika not in vrste:
        raise HTTPException(404)
    datoteka = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)
    prenos.izvozi(oblika, datoteka)
    datoteka.seek(0)

    def beri():
        with datoteka:
            while kos := datoteka.read(256 * 1024):
                yield kos

    ime = f"zbirka-{date.today().isoformat()}.{oblika}"
    return StreamingResponse(beri(), media_type=vrste[oblika],
                             headers={"Content-Disposition": f'attachment; filename="{ime}"'})


@app.get("/zdravje")
def zdravje():
    with baza.povezava() as db:
        db.execute("SELECT 1 FROM stvar LIMIT 1")
    return {"ok": True}


@app.exception_handler(404)
def ni_najdeno(request: Request, _):
    return predloge.TemplateResponse(request, "404.html", {}, status_code=404)
