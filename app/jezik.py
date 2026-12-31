"""Slovenščina je izvirnik, angleščina je slovar. Besedilo brez prevoda ostane slovensko."""

import re
from datetime import datetime

from .baza import nazadnje_igrano

JEZIKI = {"sl": "Slovenščina", "en": "English"}
MESECI = {
    "sl": ["januar", "februar", "marec", "april", "maj", "junij", "julij",
           "avgust", "september", "oktober", "november", "december"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}
KOLICINE = {
    "stvar": {"sl": ("stvar", "stvari", "stvari", "stvari"), "en": ("item", "items")},
    "izvod": {"sl": ("izvod", "izvoda", "izvodi", "izvodov"), "en": ("copy", "copies")},
    "zapis": {"sl": ("zapis", "zapisa", "zapisi", "zapisov"), "en": ("record", "records")},
    "ocena": {"sl": ("ocena", "oceni", "ocene", "ocen"), "en": ("rating", "ratings")},
}
ZANRI = {
    "Akcija": "Action", "Dirkanje": "Racing", "Glasba in ritem": "Music and rhythm",
    "Grozljivke": "Horror", "Igranje vlog (RPG)": "Role-playing (RPG)",
    "Karte in namizne": "Card and board", "Metroidvania": "Metroidvania",
    "Ploščadne": "Platformers", "Pretepačine": "Fighting", "Preživetje": "Survival",
    "Pustolovščina": "Adventure", "Roguelike": "Roguelike", "Simulacije": "Simulation",
    "Šport": "Sports", "Strategija": "Strategy", "Streljačine": "Shooters", "Uganke": "Puzzle",
}
ANGLESKO = ZANRI | {
    # Meni in seznam
    "eno podstrešje": "one attic",
    "Nazaj na podstrešje": "Back to the attic",
    "Orodja": "Tools",
    "Nastavitve": "Settings",
    "Zbirka": "Collection",
    "Išči po naslovu": "Search by title",
    "Iskanje po naslovu": "Search by title",
    "Pogled": "View", "Mreža": "Grid", "Tabela": "Table",
    "Filtri": "Filters", "Vsi žanri": "All genres", "Nazadnje igrano": "Last played", "Čas igranja": "Play time",
    "Vrsta": "Type", "Platforma": "Platform", "Žanr": "Genre", "Oblika": "Format", "Razvrsti": "Sort by",
    "Vse": "All", "Vsi": "All",
    "Igra": "Game", "Igre": "Games", "Figurica": "Figure", "Figurice": "Figures",
    "Fizično": "Physical", "Digitalno": "Digital",
    "Zadnje dodano": "Recently added", "Naslov": "Title", "Datum izida": "Release date", "Ocena": "Score",
    "Ocena Metacritic": "Metacritic score", "Ocena Steam": "Steam score",
    "Ocena OpenCritic": "OpenCritic score", "Ocena IGDB": "IGDB score",
    "Prikaži": "Show",
    "Podstrešje je še prazno.": "The attic is still empty.",
    "Za začetek": "To get started,", "uvozi zbirko": "import a collection",
    "Tega na podstrešju ni.": "That's not in the attic.",
    "Počisti filtre": "Clear filters",
    "Prikazanih {n} od {vseh}.": "Showing {n} of {vseh}.",
    "Vse s podstrešja": "Everything in the attic",
    "Tabela zbirke": "Collection table",
    "Slika": "Image", "Izvodi": "Copies", "Izvod": "Copy", "Žanr ali serija": "Genre or series",
    # Stran stvari
    "Brez slike": "No image", "Žanri": "Genres", "Ocene": "Scores", "Brez ocene": "No score",
    "Opomba": "Note", "na podstrešju": "in the attic", "Še iz serije {ime}": "More from {ime}",
    "Razvijalec": "Developer", "Še od razvijalca {ime}": "More from {ime}",
    "Igrano na Steamu": "Played on Steam", "Igrano na Nintendu": "Played on Nintendo", "vsaj": "at least", "kratek čas": "a little while", "stanje {datum}": "as of {datum}",
    # Nastavitve
    "Jezik": "Language", "Velja za to napravo.": "Applies to this device.",
    "Videz": "Appearance", "Kot naprava": "Same as device", "Svetel": "Light", "Temen": "Dark",
    "Naslovnice": "Covers", "Velikost naslovnic": "Cover size", "{n} v vrsti": "{n} per row",
    "Velikost značke z oceno": "Score badge size", "Ponastavi velikosti": "Reset sizes",
    "Uvoz": "Import", "Paket ZIP": "ZIP package",
    "Paket ZIP z datoteko zbirka.json in slikami.": "A ZIP package with zbirka.json and images.",
    "Kaj naj se zgodi s stvarmi, ki so že na podstrešju?": "What should happen to things already in the attic?",
    "Dopolni: dodaj novo in posodobi, kar je v paketu": "Merge: add new things and update what is in the package",
    "Zamenjaj: odstrani tudi vse, česar v paketu ni": "Replace: also remove everything not in the package",
    "Spravi na podstrešje": "Put it in the attic",
    "Izvoz": "Export", "ZIP lahko kasneje uvoziš nazaj.": "You can import the ZIP back later.",
    "Vse s slikami (ZIP)": "Everything with images (ZIP)",
    "Samo podatki (CSV)": "Data only (CSV)", "Samo podatki (JSON)": "Data only (JSON)",
    "Varnostne kopije": "Backups",
    "Shranijo se same, pred vsakim uvozom in nadgradnjo.": "Saved automatically before every import and upgrade.",
    "Zadnja: {datum}. Shranjenih: {n}, največ {najvec}.": "Latest: {datum}. Stored: {n}, up to {najvec}.",
    "Ni še nobene.": "None yet.",
    "Uvoženo in pospravljeno na podstrešje.": "Imported and stowed in the attic.",
    "V paketu: {zapisi}, {stvari}, {izvodi}.": "In the package: {zapisi}, {stvari}, {izvodi}.",
    "Na novo dodanih: {n}.": "Newly added: {n}.",
    "Odstranjenih: {n}.": "Removed: {n}.",
    "V zbirki je zdaj: {stvari} (igre: {igre}, figurice: {figurice}), {izvodi}.":
        "Now in the collection: {stvari} (games: {igre}, figures: {figurice}), {izvodi}.",
    "Poglej zbirko": "View the collection",
    # Ni najdeno
    "Ni najdeno": "Not found",
    "Te strani ni niti na podstrešju.": "This page isn't even in the attic.",
    "Nazaj na zbirko": "Back to the collection",
    # Napake pri uvozu
    "Uvoz ni uspel, zbirka je nespremenjena.": "The import failed. The collection is unchanged.",
    "Zapis {st} ({ime}): {kaj}": "Record {st} ({ime}): {kaj}",
    "brez naslova": "no title",
    "ni objekt.": "not an object.",
    "polje {polje} mora biti besedilo.": "the field {polje} must be text.",
    "neznana vrsta »{tip}«.": "unknown type “{tip}”.",
    "manjka naslov ali platforma.": "the title or platform is missing.",
    "polje {polje} mora biti true ali false.": "the field {polje} must be true or false.",
    "ni ne fizično ne digitalno.": "neither physical nor digital.",
    "ocena mora biti med 0 in 100.": "the score must be between 0 and 100.",
    "vir ocene mora biti spletni naslov.": "the score source must be a web address.",
    "polje ocene mora biti objekt z viri.": "the field ocene must be an object of sources.",
    "neznan vir ocene »{vir}«.": "unknown score source “{vir}”.",
    "število ocen mora biti celo število.": "the number of ratings must be a whole number.",
    "datum dodajanja ni veljaven.": "the date added is not valid.",
    "datum izida mora biti LLLL-MM-DD, LLLL-MM ali LLLL.":
        "the release date must be YYYY-MM-DD, YYYY-MM or YYYY.",
    "V paketu manjka slika {slika}.": "The image {slika} is missing from the package.",
    "Slika {slika} je prevelika.": "The image {slika} is too large.",
    "{slika} ni veljavna slika WebP, JPEG ali PNG.": "{slika} is not a valid WebP, JPEG or PNG image.",
    "To ni datoteka ZIP.": "This is not a ZIP file.",
    "Paket je prevelik.": "The package is too large.",
    "V paketu mora biti natanko ena datoteka zbirka.json.":
        "The package must contain exactly one zbirka.json file.",
    "Datoteke zbirka.json ni mogoče prebrati.": "The file zbirka.json cannot be read.",
    "Datoteka zbirka.json mora vsebovati neprazen seznam.":
        "The file zbirka.json must contain a non-empty list.",
}
# Stalne fraze v opombah iz paketov. Opombe, napisane na roko, ostanejo, kot so.
_DATUM = r"(\d{1,2})\. ?(\d{1,2})\. ?(\d{4})"
# Nintendo pokaže samo spodnjo mejo (»10hr or more«), zato »vsaj«, pod eno uro pa »A little while«.
IGRANJE = (r"(?P<vir>Steam|Nintendo)(?: \((?P<konzola>[^)]+)\))?: (?:kratek čas|(?P<vsaj>vsaj )?(?P<cas>[\d.,]+) (?P<enota>h|min)) igranja"
           rf"(?:, nazadnje {_DATUM})? \(stanje (?P<sd>\d{{1,2}})\. ?(?P<sm>\d{{1,2}})\. ?(?P<sl>\d{{4}})\)")
OPOMBE = [
    (r"delež pozitivnih ocen na Steamu, ([\d.]+) ocen", lambda m: f"positive reviews on Steam, {_tisocice(m[1])} reviews"),
    (r"uporabniki Metacritica, ([\d.]+) glasov", lambda m: f"Metacritic users, {_tisocice(m[1])} votes"),
    (r"uporabniki Metacritica, ([\d.]+) glasov: ([\d.]+)",
     lambda m: f"Metacritic users, {_tisocice(m[1])} votes: {m[2]}"),
    (r"različica za (.+)", lambda m: f"{m[1]} version"),
    (r"ocena (.+)", lambda m: f"{m[1]} score"),
    (r"Digitalno je verjetno kupljen le DLC \(ni potrjeno\)\.",
     lambda m: "Digitally, probably only the DLC was bought (not confirmed)."),
    (IGRANJE, lambda m: f"{m['vir']}{_konzola(m)}: {_cas(m, Prevajalec('en'))} played"
                        f"{f', last on {_dan(m, 6)}' if m[6] else ''} (as of {_dan(m, 9)})"),
]


def _tisocice(zapis: str) -> str:
    return zapis.replace(".", ",")


def _stevilka(zapis: str) -> str:
    return zapis.translate(str.maketrans(".,", ",."))


def _konzola(m: re.Match) -> str:
    return f" ({m['konzola']})" if m["konzola"] else ""


def _cas(m: re.Match, t: "Prevajalec") -> str:
    if not m["cas"]:
        return t("kratek čas")
    return f"{t('vsaj') + ' ' if m['vsaj'] else ''}{_stevilka(m['cas']) if t.angleski else m['cas']} {m['enota']}"


def _dan(m: re.Match, od: int) -> str:
    return f"{int(m[od])} {MESECI['en'][int(m[od + 1]) - 1]} {m[od + 2]}"


class Prevajalec:
    def __init__(self, koda: str):
        self.koda = koda if koda in JEZIKI else "sl"
        self.angleski = self.koda == "en"

    def __call__(self, besedilo: str, **podatki) -> str:
        if self.angleski:
            besedilo = ANGLESKO.get(besedilo, besedilo)
        return besedilo.format(**podatki) if podatki else besedilo

    def kolicina(self, n: int, kaj: str) -> str:
        oblike = KOLICINE[kaj][self.koda]
        stevilo = str(n) if n < 10_000 else f"{n:,}" if self.angleski else f"{n:,}".replace(",", ".")
        if self.angleski:
            return f"{stevilo} {oblike[n != 1]}"
        return f"{stevilo} {oblike[{1: 0, 2: 1, 3: 2, 4: 2}.get(n % 100, 3)]}"

    def datum(self, vrednost: str) -> str:
        meseci = MESECI[self.koda]
        if re.fullmatch(r"\d{4}-\d{2}", vrednost):  # Dan ni znan.
            leto, mesec = vrednost.split("-")
            return f"{meseci[int(mesec) - 1]} {leto}"
        try:
            d = datetime.fromisoformat(vrednost)
        except ValueError:
            return vrednost
        return f"{d.day} {meseci[d.month - 1]} {d.year}" if self.angleski else f"{d.day}. {d.month}. {d.year}"

    def stevilo(self, x: float) -> str:
        return f"{x:g}" if self.angleski else f"{x:g}".replace(".", ",")

    def opomba(self, besedilo: str) -> str:
        if not self.angleski:
            return besedilo
        vrstice = []
        for vrstica in besedilo.split("\n"):
            for vzorec, prevod in OPOMBE:
                if m := re.fullmatch(vzorec, vrstica):
                    vrstica = prevod(m)
                    break
            vrstice.append(vrstica)
        return "\n".join(vrstice)

    def igrano(self, opomba: str) -> dict | None:
        """Ure s Steama in Nintenda posebej, preostanek opombe posebej."""
        najdeno = list(re.finditer(rf"^{IGRANJE}$", opomba, re.M))
        if not najdeno:
            return None
        nazadnje = nazadnje_igrano(opomba)
        return {
            "ure": [{
                "vir": m["vir"], "konzola": _konzola(m),
                "cas": _cas(m, self),
                "stanje": self.datum(f"{m['sl']}-{int(m['sm']):02}-{int(m['sd']):02}"),
            } for m in najdeno],
            "nazadnje": self.datum(nazadnje) if nazadnje else "",
            "opomba": re.sub(rf"^{IGRANJE}$\n?", "", opomba, flags=re.M).strip(),
        }
