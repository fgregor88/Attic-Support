"""Uvoz in izvoz zbirke. Izvoz je v isti obliki kot uvoz, zato ga lahko uvoziš nazaj."""

import csv
import hashlib
import io
import json
import posixpath
import re
import unicodedata
import zipfile
from datetime import datetime

from PIL import Image

from . import baza

NAJVEC_DATOTEK = 25_000
NAJVEC_SKUPAJ = 600 * 1024 * 1024
NAJVECJA_SLIKA = 20 * 1024 * 1024
KONCNICE = {"WEBP": "webp", "JPEG": "jpg", "PNG": "png"}
Image.MAX_IMAGE_PIXELS = 40_000_000

VIRI = {"metacritic": "Metacritic", "steam": "Steam", "opencritic": "OpenCritic", "igdb": "IGDB"}
POLJA = [
    "id", "tip", "naslov", "platforma", "trgovina", "skupina", "fizicno", "digitalno",
    *VIRI, "slika", "opomba", "dodano", "izid",
    "opis", "opis_en", "zanri", "naslov_en", "razvijalec",
]
BESEDILA = ["skupina", "opomba", "izid", "opis", "opis_en", "zanri", "naslov_en", "razvijalec"]
OPOMBA_DLC = "Digitalno je verjetno kupljen le DLC (ni potrjeno)."


def _je_datum_izida(vrednost: str) -> bool:
    if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}){0,2}", vrednost):
        return False
    try:
        datetime.fromisoformat(vrednost + "-01-01"[len(vrednost) - 4:])
    except ValueError:
        return False
    return True


class NapakaUvoza(Exception):
    """Besedilo in podatki sta ločena, da se napaka izpiše v izbranem jeziku."""

    def __init__(self, besedilo: str, **podatki):
        super().__init__(besedilo.format(**podatki))
        self.besedilo, self.podatki = besedilo, podatki

    def prevedi(self, t) -> str:
        return t(self.besedilo, **{
            k: v.prevedi(t) if isinstance(v, NapakaUvoza) else t(v) if k == "ime" else v
            for k, v in self.podatki.items()
        })


def normaliziraj(besedilo: str) -> str:
    """»Pokémon« najdeš tudi kot »pokemon«, ločila pa ne štejejo."""
    osnova = unicodedata.normalize("NFKD", besedilo.casefold())
    osnova = "".join(z for z in osnova if not unicodedata.combining(z))
    return " ".join(re.findall(r"\w+", osnova))


def _kljuc(z: dict) -> str:
    deli = [z["tip"], normaliziraj(z["naslov"]) or z["naslov"].casefold()]
    if z["tip"] == "figurica":  # Link je lahko amiibo iz več različnih serij.
        deli += [normaliziraj(z["platforma"]), normaliziraj(z["skupina"])]
    return "|".join(deli)


def _stare_ocene(surov: dict) -> dict:
    """Starejši paketi imajo eno samo oceno. Uvrstimo jo k pravemu viru."""
    ocena, opomba, povezava = surov.get("ocena"), surov.get("opomba_ocene") or "", surov.get("vir_ocene") or ""
    if ocena is None:
        return {}
    o = {"ocena": ocena, "povezava": povezava, "opomba": opomba, "dne": surov.get("ocena_dne") or ""}
    if surov.get("vrsta_ocene") == "metascore":
        return {"metacritic": o}
    if str(povezava).startswith("https://store.steampowered.com/"):
        stevilo = re.search(r"([\d.]+) ocen$", str(opomba))
        return {"steam": o | {"opomba": "", "stevilo": int(stevilo[1].replace(".", "")) if stevilo else None}}
    # Ocena enega samega medija ni povprečje, zato ostane samo v opombi.
    besedilo = f"{str(opomba).removeprefix('ocena ')}: {ocena:g}" if isinstance(ocena, (int, float)) else opomba
    return {"metacritic": o | {"ocena": None, "opomba": besedilo}}


def _preberi_ocene(surov: dict, napaka) -> dict[str, dict]:
    ocene = surov.get("ocene")
    stara = surov.get("ocena")
    if stara is not None and not _je_ocena(stara):
        raise napaka("ocena mora biti med 0 in 100.")
    ocene = _stare_ocene(surov) if ocene is None else ocene
    if not isinstance(ocene, dict) or not all(isinstance(o, dict) for o in ocene.values()):
        raise napaka("polje ocene mora biti objekt z viri.")
    izhod = {}
    for vir, o in ocene.items():
        if vir not in VIRI:
            raise napaka("neznan vir ocene »{vir}«.", vir=vir)
        if o.get("ocena") is not None and not _je_ocena(o["ocena"]):
            raise napaka("ocena mora biti med 0 in 100.")
        stevilo = o.get("stevilo")
        if stevilo is not None and (isinstance(stevilo, bool) or not isinstance(stevilo, int) or stevilo < 0):
            raise napaka("število ocen mora biti celo število.")
        besedila = {}
        for polje in ("povezava", "opomba", "dne"):
            if not isinstance(o.get(polje) or "", str):
                raise napaka("polje {polje} mora biti besedilo.", polje=polje)
            besedila[polje] = (o.get(polje) or "").strip()
        if besedila["povezava"] and not re.match(r"https?://", besedila["povezava"]):
            raise napaka("vir ocene mora biti spletni naslov.")
        izhod[vir] = {"ocena": o.get("ocena"), "stevilo": stevilo, **besedila}
    return izhod


def _je_ocena(o) -> bool:
    return not isinstance(o, bool) and isinstance(o, (int, float)) and 0 <= o <= 100


def _preberi_zapis(surov, st: int, vrste: set[str]) -> dict:
    def napaka(kaj, **podatki):
        ime = surov.get("naslov") if isinstance(surov, dict) else None
        return NapakaUvoza("Zapis {st} ({ime}): {kaj}", st=st, ime=str(ime or "brez naslova"),
                           kaj=NapakaUvoza(kaj, **podatki))

    if not isinstance(surov, dict):
        raise napaka("ni objekt.")
    z = {}
    for polje in ["tip", "naslov", "platforma", "trgovina", "slika", "dodano", *BESEDILA]:
        vrednost = surov.get(polje)
        if vrednost is not None and not isinstance(vrednost, str):
            raise napaka("polje {polje} mora biti besedilo.", polje=polje)
        z[polje] = (vrednost or "").strip()
    if z["tip"] not in vrste:
        raise napaka("neznana vrsta »{tip}«.", tip=z["tip"])
    if not z["naslov"] or not z["platforma"]:
        raise napaka("manjka naslov ali platforma.")
    for polje in ("fizicno", "digitalno"):
        z[polje] = surov.get(polje, False)
        if not isinstance(z[polje], bool):
            raise napaka("polje {polje} mora biti true ali false.", polje=polje)
    if not (z["fizicno"] or z["digitalno"]):
        raise napaka("ni ne fizično ne digitalno.")
    z["ocene"] = _preberi_ocene(surov, napaka)
    if z["dodano"]:
        try:
            datetime.fromisoformat(z["dodano"])
        except ValueError:
            raise napaka("datum dodajanja ni veljaven.") from None
    if z["izid"] and not _je_datum_izida(z["izid"]):
        raise napaka("datum izida mora biti LLLL-MM-DD, LLLL-MM ali LLLL.")
    if surov.get("verjetno_digitalni_dlc") is True and not z["opomba"]:
        z["opomba"] = OPOMBA_DLC
    return z


def _shrani_sliko(paket: zipfile.ZipFile, ime: str) -> tuple[str, int, int]:
    try:
        info = paket.getinfo(ime)
    except KeyError:
        raise NapakaUvoza("V paketu manjka slika {slika}.", slika=ime) from None
    if info.file_size > NAJVECJA_SLIKA:
        raise NapakaUvoza("Slika {slika} je prevelika.", slika=ime)
    vsebina = paket.read(info)
    try:
        with Image.open(io.BytesIO(vsebina), formats=list(KONCNICE)) as slika:
            koncnica = KONCNICE[slika.format]
            sirina, visina = slika.size
            slika.verify()
    except Exception:
        raise NapakaUvoza("{slika} ni veljavna slika WebP, JPEG ali PNG.", slika=ime) from None
    # Ime je izračunano iz vsebine, zato pot iz paketa nikoli ne pride na disk.
    cilj = f"{hashlib.sha256(vsebina).hexdigest()[:24]}.{koncnica}"
    pot = baza.SLIKE / cilj
    if not pot.exists():
        zacasna = pot.with_suffix(".tmp")
        zacasna.write_bytes(vsebina)
        zacasna.replace(pot)
    return cilj, sirina, visina


def _odpri_paket(datoteka) -> tuple[zipfile.ZipFile, str, list]:
    try:
        paket = zipfile.ZipFile(datoteka)
    except zipfile.BadZipFile:
        raise NapakaUvoza("To ni datoteka ZIP.") from None
    seznam = paket.infolist()
    if len(seznam) > NAJVEC_DATOTEK or sum(i.file_size for i in seznam) > NAJVEC_SKUPAJ:
        raise NapakaUvoza("Paket je prevelik.")
    zbirke = [i for i in seznam if posixpath.basename(i.filename) == "zbirka.json"]
    if len(zbirke) != 1:
        raise NapakaUvoza("V paketu mora biti natanko ena datoteka zbirka.json.")
    try:
        zapisi = json.loads(paket.read(zbirke[0]).decode("utf-8-sig"))
    except (ValueError, RuntimeError, zipfile.BadZipFile):
        raise NapakaUvoza("Datoteke zbirka.json ni mogoče prebrati.") from None
    if not isinstance(zapisi, list) or not zapisi:
        raise NapakaUvoza("Datoteka zbirka.json mora vsebovati neprazen seznam.")
    return paket, posixpath.dirname(zbirke[0].filename), zapisi


def uvozi(datoteka, zamenjaj: bool = False) -> dict:
    """Doda in dopolni stvari. Če je zamenjaj=True, odstrani vse, česar v paketu ni."""
    paket, mapa, surovi = _odpri_paket(datoteka)
    with paket:
        with baza.povezava() as db:
            vrste = {v["id"] for v in db.execute("SELECT id FROM vrsta")}
        stvari: dict[str, list[dict]] = {}
        for st, surov in enumerate(surovi, 1):
            z = _preberi_zapis(surov, st, vrste)
            stvari.setdefault(_kljuc(z), []).append(z)
        slike = {}
        for kljuc, zapisi in stvari.items():
            pot = next((z["slika"] for z in zapisi if z["slika"]), "")
            if pot:
                slike[kljuc] = _shrani_sliko(paket, posixpath.join(mapa, pot))
    baza.varnostna_kopija()
    zdaj = datetime.now().isoformat(timespec="seconds")
    novih = 0
    videni_izvodi = set()
    with baza.transakcija() as db:
        for kljuc, zapisi in stvari.items():
            prvi = zapisi[0]
            podatki = {p: next((z[p] for z in zapisi if z[p]), "") for p in BESEDILA}
            podatki = {p: v for p, v in podatki.items() if v}
            podatki |= {"naslov": prvi["naslov"], "iskanje": normaliziraj(prvi["naslov"])}
            if "naslov_en" in podatki:
                podatki["iskanje_en"] = normaliziraj(podatki["naslov_en"])
            if kljuc in slike:
                podatki |= zip(("slika", "slika_sirina", "slika_visina"), slike[kljuc])

            obstojeca = db.execute("SELECT id FROM stvar WHERE kljuc = ?", (kljuc,)).fetchone()
            if obstojeca:
                stvar_id = obstojeca["id"]
                polja = ", ".join(f"{p} = ?" for p in podatki)
                db.execute(f"UPDATE stvar SET {polja} WHERE id = ?", (*podatki.values(), stvar_id))
            else:
                novih += 1
                podatki |= {
                    "kljuc": kljuc,
                    "vrsta_id": prvi["tip"],
                    "dodano": min((z["dodano"] for z in zapisi if z["dodano"]), default=zdaj),
                }
                stvar_id = db.execute(
                    f"INSERT INTO stvar ({', '.join(podatki)}) VALUES ({', '.join('?' * len(podatki))})",
                    tuple(podatki.values()),
                ).lastrowid

            # Pri istem viru velja prvi zapis z oceno. Ocena in povezava gresta vedno skupaj.
            ocene = {}
            for z in zapisi:
                for vir, o in z["ocene"].items():
                    if vir not in ocene or (ocene[vir]["ocena"] is None and o["ocena"] is not None):
                        ocene[vir] = o
            for vir, o in ocene.items():
                db.execute(
                    "INSERT OR REPLACE INTO ocena (stvar_id, vir, ocena, stevilo, povezava, opomba, dne)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (stvar_id, vir, o["ocena"], o["stevilo"], o["povezava"], o["opomba"], o["dne"]),
                )

            for z in zapisi:
                db.execute(
                    "INSERT OR IGNORE INTO platforma (vrsta_id, ime) VALUES (?, ?)",
                    (z["tip"], z["platforma"]),
                )
                platforma_id = db.execute(
                    "SELECT id FROM platforma WHERE vrsta_id = ? AND ime = ?",
                    (z["tip"], z["platforma"]),
                ).fetchone()["id"]
                for oblika in ("fizicno", "digitalno"):
                    if z[oblika]:
                        videni_izvodi |= _shrani_izvod(
                            db, (stvar_id, platforma_id, oblika), z["trgovina"], z["dodano"] or zdaj)

        odstranjenih = 0
        if zamenjaj:
            for i in db.execute("SELECT id FROM izvod").fetchall():
                if i["id"] not in videni_izvodi:
                    db.execute("DELETE FROM izvod WHERE id = ?", (i["id"],))
            odstranjenih = db.execute(
                "DELETE FROM stvar WHERE id NOT IN (SELECT stvar_id FROM izvod)"
            ).rowcount
        skupaj = stevci(db)
    return {
        "zapisov": len(surovi),
        "stvari_v_paketu": len(stvari),
        "izvodov_v_paketu": len(videni_izvodi),
        "novih": novih,
        "odstranjenih": odstranjenih,
        "skupaj": skupaj,
    }


def _shrani_izvod(db, izvod: tuple, trgovina: str, dodano: str) -> set[int]:
    """Doda izvod, če ga še ni, in vrne id-je izvodov, na katere se zapis nanaša.

    Zapis brez trgovine (starejši paket) pomeni katerikoli obstoječi izvod, da ne nastane dvojnik.
    Zapis s trgovino jo najprej pripiše izvodu, ki je še nima.
    """
    obstojeci = {i["trgovina"]: i["id"] for i in db.execute(
        "SELECT id, trgovina FROM izvod WHERE stvar_id = ? AND platforma_id = ? AND oblika = ?", izvod)}
    if trgovina in obstojeci:
        return {obstojeci[trgovina]}
    if obstojeci and not trgovina:
        return set(obstojeci.values())
    if "" in obstojeci:
        db.execute("UPDATE izvod SET trgovina = ? WHERE id = ?", (trgovina, obstojeci[""]))
        return {obstojeci[""]}
    return {db.execute(
        "INSERT INTO izvod (stvar_id, platforma_id, oblika, trgovina, dodano) VALUES (?, ?, ?, ?, ?)",
        (*izvod, trgovina, dodano),
    ).lastrowid}


def stevci(db) -> dict:
    return {
        "stvari": db.execute("SELECT count(*) FROM stvar").fetchone()[0],
        "izvodi": db.execute("SELECT count(*) FROM izvod").fetchone()[0],
        "vrste": {
            v["id"]: v["n"]
            for v in db.execute("SELECT vrsta_id AS id, count(*) AS n FROM stvar GROUP BY vrsta_id")
        },
    }


def ocene(db) -> dict[int, dict[str, dict]]:
    """Ocene po stvareh, viri vedno v istem vrstnem redu."""
    izhod: dict[int, dict] = {}
    for v in sorted(db.execute("SELECT * FROM ocena").fetchall(), key=lambda v: list(VIRI).index(v["vir"])):
        o = dict(v)
        if o["ocena"] is not None and o["ocena"] == int(o["ocena"]):
            o["ocena"] = int(o["ocena"])
        izhod.setdefault(o.pop("stvar_id"), {})[o.pop("vir")] = o
    return izhod


def _zapisi(db) -> list[dict]:
    vrstice = db.execute(
        """
        SELECT s.vrsta_id AS tip, s.naslov, p.ime AS platforma, i.trgovina, s.skupina,
               max(i.oblika = 'fizicno') AS fizicno, max(i.oblika = 'digitalno') AS digitalno,
               s.id AS stvar_id, s.slika, s.opomba, min(i.dodano) AS dodano, s.izid,
               s.opis, s.opis_en, s.zanri, s.naslov_en, s.razvijalec
        FROM stvar s JOIN izvod i ON i.stvar_id = s.id JOIN platforma p ON p.id = i.platforma_id
        GROUP BY s.id, p.id, i.trgovina ORDER BY s.id, p.vrstni_red, min(i.id)
        """
    )
    vse_ocene = ocene(db)
    zapisi = []
    for st, v in enumerate(vrstice):
        z = {"id": st, **dict(v)}
        z["fizicno"], z["digitalno"] = bool(z["fizicno"]), bool(z["digitalno"])
        z["slika"] = f"slike/{z['slika']}" if z["slika"] else ""
        z["ocene"] = vse_ocene.get(z.pop("stvar_id"), {})
        zapisi.append(z)
    return zapisi


def _v_json(zapisi) -> str:
    return json.dumps(zapisi, ensure_ascii=False, indent=1)


def _v_csv(zapisi) -> str:
    izhod = io.StringIO()
    pisec = csv.DictWriter(izhod, POLJA, extrasaction="ignore", delimiter=";", lineterminator="\r\n")
    pisec.writeheader()
    for z in zapisi:
        pisec.writerow(z | {vir: o["ocena"] for vir, o in z["ocene"].items()})
    return "\ufeff" + izhod.getvalue()  # BOM, da Excel pravilno prikaže šumnike.


def izvozi(oblika: str, cilj) -> None:
    with baza.povezava() as db:
        zapisi = _zapisi(db)
    if oblika == "json":
        cilj.write(_v_json(zapisi).encode())
    elif oblika == "csv":
        cilj.write(_v_csv(zapisi).encode())
    else:
        with zipfile.ZipFile(cilj, "w", zipfile.ZIP_DEFLATED) as paket:
            paket.writestr("zbirka/zbirka.json", _v_json(zapisi))
            paket.writestr("zbirka/zbirka.csv", _v_csv(zapisi))
            for slika in sorted({z["slika"] for z in zapisi if z["slika"]}):
                pot = baza.PODATKI / slika
                if pot.is_file():
                    paket.write(pot, f"zbirka/{slika}", zipfile.ZIP_STORED)
