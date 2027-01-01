"""SQLite: shema in povezava. Stvar je naslov, izvod je primerek na platformi."""

import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

PODATKI = Path(os.environ.get("PODATKI", "podatki"))
BAZA = PODATKI / "zbirka.db"
SLIKE = PODATKI / "slike"
KOPIJE = PODATKI / "varnostne-kopije"
STEVILO_KOPIJ = 10

# Vsak element je ena nadgradnja sheme. Obstoječih ne spreminjaj, dodaj novega.
NADGRADNJE = [
    """
    CREATE TABLE vrsta (
        id TEXT PRIMARY KEY,
        ime TEXT NOT NULL,
        ime_mnozina TEXT NOT NULL,
        vrstni_red INTEGER NOT NULL
    );
    INSERT INTO vrsta VALUES ('igra', 'Igra', 'Igre', 1), ('figurica', 'Figurica', 'Figurice', 2);

    CREATE TABLE platforma (
        id INTEGER PRIMARY KEY,
        vrsta_id TEXT NOT NULL REFERENCES vrsta(id),
        ime TEXT NOT NULL,
        vrstni_red INTEGER NOT NULL DEFAULT 1000,
        UNIQUE (vrsta_id, ime)
    );
    INSERT INTO platforma (vrsta_id, ime, vrstni_red) VALUES
        ('igra', 'Switch 2', 1), ('igra', 'Switch', 2), ('igra', 'Wii U', 3),
        ('igra', '3DS', 4), ('igra', 'DS', 5), ('igra', 'PC', 6),
        ('igra', 'PS5', 7), ('igra', 'PS4', 8), ('igra', 'Xbox', 9),
        ('figurica', 'amiibo', 1), ('figurica', 'TOTAKU', 2);

    CREATE TABLE stvar (
        id INTEGER PRIMARY KEY,
        kljuc TEXT NOT NULL UNIQUE,
        vrsta_id TEXT NOT NULL REFERENCES vrsta(id),
        naslov TEXT NOT NULL,
        iskanje TEXT NOT NULL,
        skupina TEXT NOT NULL DEFAULT '',
        slika TEXT NOT NULL DEFAULT '',
        slika_sirina INTEGER,
        slika_visina INTEGER,
        ocena REAL,
        vrsta_ocene TEXT NOT NULL DEFAULT '',
        opomba_ocene TEXT NOT NULL DEFAULT '',
        vir_ocene TEXT NOT NULL DEFAULT '',
        ocena_dne TEXT NOT NULL DEFAULT '',
        opomba TEXT NOT NULL DEFAULT '',
        dodatno TEXT NOT NULL DEFAULT '{}',
        dodano TEXT NOT NULL
    );

    CREATE TABLE izvod (
        id INTEGER PRIMARY KEY,
        stvar_id INTEGER NOT NULL REFERENCES stvar(id) ON DELETE CASCADE,
        platforma_id INTEGER NOT NULL REFERENCES platforma(id),
        oblika TEXT NOT NULL CHECK (oblika IN ('fizicno', 'digitalno')),
        opomba TEXT NOT NULL DEFAULT '',
        dodano TEXT NOT NULL,
        UNIQUE (stvar_id, platforma_id, oblika)
    );
    CREATE INDEX izvod_platforma ON izvod (platforma_id, oblika);
    """,
    # Datum izida: LLLL-MM-DD, lahko tudi samo LLLL-MM ali LLLL.
    "ALTER TABLE stvar ADD COLUMN izid TEXT NOT NULL DEFAULT '';",
    # Opis, žanri in angleški naslov. Žanri so ločeni s podpičjem: »Akcija; Igranje vlog (RPG)«.
    """
    ALTER TABLE stvar ADD COLUMN opis TEXT NOT NULL DEFAULT '';
    ALTER TABLE stvar ADD COLUMN zanri TEXT NOT NULL DEFAULT '';
    ALTER TABLE stvar ADD COLUMN opis_en TEXT NOT NULL DEFAULT '';
    ALTER TABLE stvar ADD COLUMN naslov_en TEXT NOT NULL DEFAULT '';
    ALTER TABLE stvar ADD COLUMN iskanje_en TEXT NOT NULL DEFAULT '';
    """,
    # Vsak vir ima svojo oceno in povezavo. Povezava ostane tudi, če vir ocene (še) nima.
    """
    CREATE TABLE ocena (
        stvar_id INTEGER NOT NULL REFERENCES stvar(id) ON DELETE CASCADE,
        vir TEXT NOT NULL,
        ocena REAL,
        stevilo INTEGER,
        povezava TEXT NOT NULL DEFAULT '',
        opomba TEXT NOT NULL DEFAULT '',
        dne TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (stvar_id, vir)
    );
    INSERT INTO ocena (stvar_id, vir, ocena, povezava, opomba, dne)
        SELECT id, 'metacritic', ocena, vir_ocene, opomba_ocene, ocena_dne FROM stvar
        WHERE ocena IS NOT NULL AND vrsta_ocene = 'metascore';
    INSERT INTO ocena (stvar_id, vir, ocena, stevilo, povezava, dne)
        SELECT id, 'steam', ocena,
               nullif(CAST(replace(replace(opomba_ocene, 'delež pozitivnih ocen na Steamu, ', ''), '.', '') AS INTEGER), 0),
               vir_ocene, ocena_dne FROM stvar
        WHERE ocena IS NOT NULL AND vrsta_ocene != 'metascore' AND vir_ocene LIKE 'https://store.steampowered.com/%';
    INSERT INTO ocena (stvar_id, vir, povezava, opomba, dne)
        SELECT id, 'metacritic', vir_ocene,
               CASE WHEN opomba_ocene LIKE 'ocena %' THEN substr(opomba_ocene, 7) ELSE opomba_ocene END
               || ': ' || printf('%g', ocena), ocena_dne FROM stvar
        WHERE ocena IS NOT NULL AND vrsta_ocene != 'metascore' AND vir_ocene NOT LIKE 'https://store.steampowered.com/%';
    ALTER TABLE stvar DROP COLUMN ocena;
    ALTER TABLE stvar DROP COLUMN vrsta_ocene;
    ALTER TABLE stvar DROP COLUMN opomba_ocene;
    ALTER TABLE stvar DROP COLUMN vir_ocene;
    ALTER TABLE stvar DROP COLUMN ocena_dne;
    """,
    # Razvijalci so ločeni s podpičjem, tako kot žanri.
    "ALTER TABLE stvar ADD COLUMN razvijalec TEXT NOT NULL DEFAULT '';",
    # Trgovina (Steam, GOG, Battle.net) je del izvoda: ista igra je lahko na PC-ju v več trgovinah.
    # Opombe »PC: GOG« so bile začasna rešitev iz prvega paketa z GOG-a.
    """
    CREATE TABLE izvod_novi (
        id INTEGER PRIMARY KEY,
        stvar_id INTEGER NOT NULL REFERENCES stvar(id) ON DELETE CASCADE,
        platforma_id INTEGER NOT NULL REFERENCES platforma(id),
        oblika TEXT NOT NULL CHECK (oblika IN ('fizicno', 'digitalno')),
        trgovina TEXT NOT NULL DEFAULT '',
        opomba TEXT NOT NULL DEFAULT '',
        dodano TEXT NOT NULL,
        UNIQUE (stvar_id, platforma_id, oblika, trgovina)
    );
    INSERT INTO izvod_novi (id, stvar_id, platforma_id, oblika, opomba, dodano)
        SELECT id, stvar_id, platforma_id, oblika, opomba, dodano FROM izvod;
    DROP TABLE izvod;
    ALTER TABLE izvod_novi RENAME TO izvod;
    CREATE INDEX izvod_platforma ON izvod (platforma_id, oblika);
    UPDATE stvar SET opomba = trim(replace(replace(opomba, 'PC: Steam, GOG', ''), 'PC: GOG', ''), char(10))
        WHERE opomba LIKE '%PC: GOG' OR opomba LIKE '%PC: Steam, GOG';
    """,
]


def nazadnje_igrano(opomba: str) -> str:
    """Zadnji datum iz vrstic »Steam: 12,5 h igranja, nazadnje 28. 10. 2015 (…)« ali »Nintendo: …« kot LLLL-MM-DD."""
    datumi = re.findall(r"^(?:Steam|Nintendo)(?: \([^)]+\))?: .*\bnazadnje (\d{1,2})\. (\d{1,2})\. (\d{4})", opomba, re.M)
    return max((f"{leto}-{int(mesec):02}-{int(dan):02}" for dan, mesec, leto in datumi), default="")


def cas_igranja(opomba: str) -> float:
    """Minute z vseh platform skupaj. »Kratek čas« šteje toliko, da je pred igrami brez podatka."""
    vrstice = re.findall(
        r"^(?:Steam|Nintendo)(?: \([^)]+\))?: (?:kratek čas|(?:vsaj )?([\d.,]+) (h|min)) igranja", opomba, re.M)
    return sum(
        float(cas.replace(".", "").replace(",", ".")) * (60 if enota == "h" else 1) if cas else 0.01
        for cas, enota in vrstice
    )


def _odpri() -> sqlite3.Connection:
    # Privzeti dnevnik (ne WAL): baza je ena sama datoteka, primerna za kopiranje.
    db = sqlite3.connect(BAZA, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.create_function("nazadnje_igrano", 1, nazadnje_igrano, deterministic=True)
    db.create_function("cas_igranja", 1, cas_igranja, deterministic=True)
    return db


@contextmanager
def povezava():
    db = _odpri()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transakcija():
    """Vse ali nič: ob napaki ostane baza takšna, kot je bila."""
    with povezava() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.rollback()
            raise
        db.commit()


def pripravi() -> None:
    for mapa in (PODATKI, SLIKE, KOPIJE):
        mapa.mkdir(parents=True, exist_ok=True)
    with povezava() as db:
        razlicica = db.execute("PRAGMA user_version").fetchone()[0]
        if razlicica > len(NADGRADNJE):
            raise RuntimeError("Baza je iz novejše različice aplikacije. Posodobi aplikacijo.")
        if 0 < razlicica < len(NADGRADNJE):
            varnostna_kopija()
        for st, sql in enumerate(NADGRADNJE[razlicica:], razlicica + 1):
            db.executescript(f"BEGIN; {sql} PRAGMA user_version = {st}; COMMIT;")


def varnostna_kopija() -> Path:
    pot = KOPIJE / f"zbirka-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    cilj = sqlite3.connect(pot)
    try:
        with povezava() as db:
            db.backup(cilj)
    finally:
        cilj.close()
    for stara in sorted(KOPIJE.glob("zbirka-*.db"))[:-STEVILO_KOPIJ]:
        stara.unlink()
    return pot
