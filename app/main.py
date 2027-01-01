import re
import tempfile
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import baza, prenos, serije
from .jezik import JEZIKI, Prevajalec

TUKAJ = Path(__file__).parent
PRIVZETA_RAZVRSTITEV = "metacritic"
RAZVRSTITVE = {
    PRIVZETA_RAZVRSTITEV: None,  # Prva na seznamu; vrednost dobi spodaj kot drugi viri ocen.
    "igrano": ("Nazadnje igrano", "nazadnje_igrano(s.opomba) DESC, s.dodano DESC, s.id"),
    "cas": ("Čas igranja", "cas_igranja(s.opomba) DESC, s.iskanje"),
    "dodano": ("Zadnje dodano", "s.dodano DESC, s.id"),
    "naslov": ("Naslov", "s.iskanje, s.id"),
    "izid": ("Datum izida", "s.izid = '', s.izid DESC, s.iskanje"),
}
for _vir, _ime in prenos.VIRI.items():
    _ocena = f"(SELECT o.ocena FROM ocena o WHERE o.stvar_id = s.id AND o.vir = '{_vir}')"
    RAZVRSTITVE[_vir] = (f"Ocena {_ime}", f"{_ocena} IS NULL, {_ocena} DESC, s.iskanje")
# Od katere ocene naprej velja stopnja. Steam meri delež pozitivnih mnenj, zato so njegove meje drugačne.
STOPNJE = ("odlicno", "dobro", "mesano")
MEJE = {"steam": (95, 80, 40)}
OBICAJNE_MEJE = (90, 75, 50)
OD_RAZVIJALCA = "instr('; ' || s.razvijalec || ';', '; ' || ? || ';')"
OBLIKE = {"fizicno": "Fizično", "digitalno": "Digitalno"}


@asynccontextmanager
async def zivljenje(_):
    baza.pripravi()
    yield


app = FastAPI(title="Attic Support", lifespan=zivljenje, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=TUKAJ / "static"), name="static")


def prevajalec(request: Request) -> Prevajalec:
    return Prevajalec(request.cookies.get("jezik", ""))


predloge = Jinja2Templates(
    directory=TUKAJ / "templates",
    context_processors=[lambda request: {"t": prevajalec(request), "jeziki": JEZIKI}],
)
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


def razdeli(seznam: str) -> list[str]:
    return [x.strip() for x in seznam.split(";") if x.strip()]


def stopnja(vir: str, ocena: float | None) -> str:
    """Razred CSS, ki oceno obarva."""
    if ocena is None:
        return ""
    meje = MEJE.get(vir, OBICAJNE_MEJE)
    return next((ime for ime, meja in zip(STOPNJE, meje) if ocena >= meja), "slabo")


def dodaj_izvode(db, stvari, t: Prevajalec, vir: str = "metacritic") -> list[dict]:
    """Doda izvode in ocene. V seznamu se pokaže ocena izbranega vira, privzeto Metascore."""
    ocene = prenos.ocene(db)
    izvodi: dict[int, list] = {}
    for i in db.execute(
        "SELECT i.*, p.ime AS platforma FROM izvod i JOIN platforma p ON p.id = i.platforma_id"
        " ORDER BY p.vrstni_red, p.ime, i.oblika DESC, i.id"
    ):
        izvodi.setdefault(i["stvar_id"], []).append(i)
    izhod = []
    for s in stvari:
        s = dict(s)
        s["zanri"] = razdeli(s["zanri"])
        s["razvijalci"] = razdeli(s["razvijalec"])
        # Če besedila v izbranem jeziku ni, pokažemo drugega.
        s["opis_jezik"] = "en" if s["opis_en"] and (t.angleski or not s["opis"]) else "sl"
        s["opis"] = s["opis_en"] if s["opis_jezik"] == "en" else s["opis"]
        if t.angleski:
            s["naslov"] = s["naslov_en"] or s["naslov"]
        s["izvodi"] = [
            {
                "ime": i["platforma"] if s["vrsta_id"] == "figurica"
                else ", ".join(filter(None, (i["platforma"], i["trgovina"], t(OBLIKE[i["oblika"]]).lower()))),
                "platforma": i["platforma"],
                "trgovina": i["trgovina"],
                "oblika": "" if s["vrsta_id"] == "figurica" else i["oblika"],
                "opomba": i["opomba"],
                "dodano": i["dodano"],
            }
            for i in izvodi.get(s["id"], [])
        ]
        s["ocene"] = ocene.get(s["id"], {})
        for v, o in s["ocene"].items():
            o["stopnja"] = stopnja(v, o["ocena"])
        s["ocena"] = s["ocene"].get(vir, {}).get("ocena")
        s["stopnja"] = stopnja(vir, s["ocena"])
        sirina, visina = s["slika_sirina"], s["slika_visina"]
        trgovine: dict[str, dict] = {}
        for i in izvodi.get(s["id"], []):
            trgovine.setdefault(i["platforma"], {}).update({i["trgovina"]: None} if i["trgovina"] else {})
        s["platforme"] = [f"{p} · {', '.join(tr)}" if tr else p for p, tr in trgovine.items()]
        # Pokončne naslovnice zapolnijo okvir, drugih slik ne obrežemo.
        s["zapolni"] = bool(s["vrsta_id"] != "figurica" and sirina and 0.58 <= sirina / visina <= 0.8)
        izhod.append(s)
    return izhod


def meni(t: Prevajalec) -> dict:
    """Števci za levi meni, ki je na vseh straneh."""
    with baza.povezava() as db:
        vrste = db.execute(
            "SELECT v.*, (SELECT count(*) FROM stvar s WHERE s.vrsta_id = v.id) AS n"
            " FROM vrsta v ORDER BY v.vrstni_red"
        ).fetchall()
        platforme = db.execute(
            "SELECT p.ime, p.vrsta_id, count(DISTINCT i.stvar_id) AS n FROM platforma p"
            " JOIN izvod i ON i.platforma_id = p.id JOIN vrsta v ON v.id = p.vrsta_id"
            " GROUP BY p.id ORDER BY v.vrstni_red, p.vrstni_red, p.ime"
        ).fetchall()
        trgovine: dict[str, list] = {}
        for v in db.execute(
            "SELECT p.ime, i.trgovina, count(DISTINCT i.stvar_id) AS n FROM izvod i"
            " JOIN platforma p ON p.id = i.platforma_id WHERE i.trgovina != ''"
            " GROUP BY p.id, i.trgovina ORDER BY n DESC, i.trgovina"
        ):
            trgovine.setdefault(v["ime"], []).append((v["trgovina"], v["n"]))
        stevilo = Counter(
            z for v in db.execute("SELECT zanri FROM stvar WHERE zanri != ''") for z in razdeli(v["zanri"])
        )
        skupaj = prenos.stevci(db)
    pogosti = stevilo.most_common(5)
    ostali = sorted(stevilo.items() - set(pogosti), key=lambda z: prenos.normaliziraj(t(z[0])))
    return {"vrste": vrste, "platforme": platforme, "trgovine": trgovine, "pogosti": pogosti, "ostali": ostali, "skupaj": skupaj,
            "izbor": {}}


@app.get("/")
def zbirka(
    request: Request, q: str = "", vrsta: str = "", platforma: str = "",
    oblika: str = "", zanr: str = "", razvijalec: str = "", razvrsti: str = PRIVZETA_RAZVRSTITEV, pogled: str = "mreza",
):
    razvrsti = razvrsti if razvrsti in RAZVRSTITVE else PRIVZETA_RAZVRSTITEV
    vir = razvrsti if razvrsti in prenos.VIRI else "metacritic"
    pogled = pogled if pogled in ("mreza", "tabela") else "mreza"
    oblika = oblika if oblika in OBLIKE else ""
    t = prevajalec(request)
    vrstni_red = RAZVRSTITVE[razvrsti][1]
    if t.angleski:
        vrstni_red = vrstni_red.replace("s.iskanje", "coalesce(nullif(s.iskanje_en, ''), s.iskanje)")
    pogoji, vrednosti = ["1"], []
    for beseda in prenos.normaliziraj(q).split():
        pogoji.append("instr(s.iskanje || ' ' || s.iskanje_en, ?)")
        vrednosti.append(beseda)
    if vrsta:
        pogoji.append("s.vrsta_id = ?")
        vrednosti.append(vrsta)
    if zanr:
        pogoji.append("instr('; ' || s.zanri || ';', '; ' || ? || ';')")
        vrednosti.append(zanr)
    if razvijalec:
        pogoji.append(OD_RAZVIJALCA)
        vrednosti.append(razvijalec)
    izvod = []
    if platforma:  # »PC« ali »PC/Steam«
        ime, _, trgovina = platforma.partition("/")
        izvod.append("p.ime = ?")
        vrednosti.append(ime)
        if trgovina:
            izvod.append("i.trgovina = ?")
            vrednosti.append(trgovina)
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
            f"SELECT s.* FROM stvar s WHERE {' AND '.join(pogoji)} ORDER BY {vrstni_red}",
            vrednosti,
        ).fetchall(), t, vir)
    return predloge.TemplateResponse(request, "zbirka.html", {
        **meni(t), "stvari": stvari,
        "razvrstitve": {k: v[0] for k, v in RAZVRSTITVE.items()}, "oblike": OBLIKE,
        "viri": prenos.VIRI, "vir_ocene": prenos.VIRI[vir],
        "izbor": {"q": q, "vrsta": vrsta, "platforma": platforma, "oblika": oblika, "zanr": zanr,
                  "razvijalec": razvijalec, "razvrsti": razvrsti, "pogled": pogled},
        "filtrirano": bool(q.strip() or vrsta or platforma or oblika or zanr or razvijalec),
    })


@app.get("/stvar/{stvar_id}")
def stvar(request: Request, stvar_id: int):
    t = prevajalec(request)
    with baza.povezava() as db:
        vrstica = db.execute(
            "SELECT s.*, v.ime AS vrsta FROM stvar s JOIN vrsta v ON v.id = s.vrsta_id WHERE s.id = ?",
            (stvar_id,),
        ).fetchone()
        if not vrstica:
            raise HTTPException(404)
        s = dodaj_izvode(db, [vrstica], t)[0]
        serija, idji = "", []
        if s["vrsta_id"] == "igra":
            serija, idji = serije.poisci(stvar_id, db.execute(
                "SELECT id, naslov FROM stvar WHERE vrsta_id = 'igra'").fetchall())
        sorodne = dodaj_izvode(db, db.execute(
            f"SELECT * FROM stvar WHERE id IN ({','.join('?' * len(idji))}) ORDER BY izid DESC, iskanje", idji,
        ).fetchall(), t)
        # Vse igre razvijalca, tudi tiste, ki so že v seriji.
        studii = []
        for ime in s["razvijalci"]:
            igre = db.execute(
                f"SELECT s.* FROM stvar s WHERE {OD_RAZVIJALCA} AND s.id != ? ORDER BY s.izid DESC, s.iskanje",
                (ime, stvar_id),
            ).fetchall()
            if igre:
                studii.append((ime, dodaj_izvode(db, igre, t)))
    return predloge.TemplateResponse(request, "stvar.html", {
        **meni(t), "s": s, "oblike": OBLIKE, "viri": prenos.VIRI, "igrano": t.igrano(s["opomba"]), "serija": serija, "sorodne": sorodne,
        "studii": studii,
    })


@app.get("/slike/{ime}")
def slika(ime: str):
    pot = baza.SLIKE / ime
    if not re.fullmatch(r"[0-9a-f]{24}\.(webp|jpg|png)", ime) or not pot.is_file():
        raise HTTPException(404)
    return FileResponse(pot)


def stran_nastavitev(request: Request, status_code: int = 200, **podatki):
    kopije = sorted((p.stem.removeprefix("zbirka-")[:8] for p in baza.KOPIJE.glob("zbirka-*.db")), reverse=True)
    t = prevajalec(request)
    with baza.povezava() as db:  # Za predogled velikosti zadošča ena vrsta naslovnic z oceno.
        predogled = dodaj_izvode(db, db.execute(
            "SELECT s.* FROM stvar s JOIN ocena o ON o.stvar_id = s.id AND o.vir = 'metacritic'"
            f" WHERE s.slika != '' AND o.ocena IS NOT NULL ORDER BY {RAZVRSTITVE['igrano'][1]} LIMIT 40"
        ).fetchall(), t)
    return predloge.TemplateResponse(request, "nastavitve.html", {
        **meni(t),
        "zadnja_kopija": date.fromisoformat(kopije[0]).isoformat() if kopije else "",
        "predogled": predogled, "kopij": len(kopije), "najvec_kopij": baza.STEVILO_KOPIJ, **podatki,
    }, status_code=status_code)


@app.get("/nastavitve")
def nastavitve(request: Request):
    return stran_nastavitev(request)


@app.post("/jezik")
def jezik(jezik: str = Form()):
    odgovor = RedirectResponse("/nastavitve", status_code=303)
    if jezik in JEZIKI:
        odgovor.set_cookie("jezik", jezik, max_age=400 * 24 * 3600, samesite="lax", httponly=True)
    return odgovor


@app.get("/uvoz")
def stara_stran_uvoza():
    return RedirectResponse("/nastavitve")


@app.post("/uvoz")
def uvoz(request: Request, paket: UploadFile = File(), nacin: str = Form("dopolni")):
    try:
        izid = prenos.uvozi(paket.file, zamenjaj=nacin == "zamenjaj")
    except prenos.NapakaUvoza as e:
        return stran_nastavitev(request, 422, napaka=e.prevedi(prevajalec(request)))
    return stran_nastavitev(request, izid=izid)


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
    return predloge.TemplateResponse(request, "404.html", meni(prevajalec(request)), status_code=404)
