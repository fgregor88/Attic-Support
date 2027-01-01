import io
import json
import re
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import baza, jezik, main, prenos, serije


@pytest.fixture
def odjemalec(tmp_path, monkeypatch):
    monkeypatch.setattr(baza, "PODATKI", tmp_path)
    monkeypatch.setattr(baza, "BAZA", tmp_path / "zbirka.db")
    monkeypatch.setattr(baza, "SLIKE", tmp_path / "slike")
    monkeypatch.setattr(baza, "KOPIJE", tmp_path / "varnostne-kopije")
    with TestClient(main.app) as c:
        yield c


def zapis(naslov="Pokémon Sun", **kaj):
    return {"tip": "igra", "naslov": naslov, "platforma": "3DS", "skupina": "RPG",
            "fizicno": True, "digitalno": False, "ocena": 87, "vrsta_ocene": "metascore",
            "vir_ocene": "https://example.com/x", "slika": "", **kaj}


def paket(*zapisi, slike=None):
    izhod = io.BytesIO()
    with zipfile.ZipFile(izhod, "w") as z:
        z.writestr("zbirka/zbirka.json", json.dumps(zapisi))
        for ime, vsebina in (slike or {}).items():
            z.writestr(f"zbirka/{ime}", vsebina)
    izhod.seek(0)
    return izhod


def slika():
    izhod = io.BytesIO()
    Image.new("RGB", (160, 260), "red").save(izhod, "WEBP")
    return izhod.getvalue()


def test_ista_igra_je_ena_stvar_z_vec_izvodi(odjemalec):
    izid = prenos.uvozi(paket(
        zapis(), zapis("Pokemon: Sun", platforma="Switch", digitalno=True)))
    assert (izid["stvari_v_paketu"], izid["skupaj"]["izvodi"]) == (1, 3)
    stran = odjemalec.get("/").text
    assert stran.count('<li><a href="/stvar/') == 1
    assert "Switch, digitalno" in stran and "3DS, fizično" in stran


def test_ponovni_uvoz_ne_podvoji(odjemalec):
    prenos.uvozi(paket(zapis()))
    izid = prenos.uvozi(paket(zapis(ocena=90)))
    assert izid["novih"] == 0 and izid["skupaj"]["izvodi"] == 1
    assert ">90<" in odjemalec.get("/stvar/1").text


def test_uvoz_brez_ocene_ohrani_staro(odjemalec):
    prenos.uvozi(paket(zapis()))
    prenos.uvozi(paket(zapis(ocena=None, vrsta_ocene="", vir_ocene="")))
    stran = odjemalec.get("/stvar/1").text
    assert ">87<" in stran and "example.com" in stran


def test_figurici_z_istim_imenom_sta_loceni(odjemalec):
    f = dict(tip="figurica", platforma="amiibo", ocena=None)
    izid = prenos.uvozi(paket(zapis("Link", **f, skupina="Zelda") , zapis("Link", **f, skupina="Smash")))
    assert izid["skupaj"]["stvari"] == 2


def test_filtri_in_iskanje(odjemalec):
    prenos.uvozi(paket(
        zapis(), zapis("Bayonetta", platforma="Switch", digitalno=True, fizicno=False, ocena=84),
        zapis("Bayonetta", platforma="PC"), zapis("Ape", ocena=None)))

    def naslovi(poizvedba):
        return re.findall(r"<strong>(.*?)</strong>", odjemalec.get("/?" + poizvedba).text)

    assert naslovi("q=pokemon") == ["Pokémon Sun"]
    assert naslovi("platforma=Switch") == ["Bayonetta"]
    assert naslovi("platforma=Switch&oblika=fizicno") == []
    assert naslovi("vrsta=figurica") == []
    assert naslovi("razvrsti=naslov") == ["Ape", "Bayonetta", "Pokémon Sun"]
    assert naslovi("") == naslovi("razvrsti=metacritic") == ["Pokémon Sun", "Bayonetta", "Ape"]
    assert 'value="metacritic" selected' in odjemalec.get("/").text
    assert "Bayonetta" in odjemalec.get("/?pogled=tabela").text


def test_izvoz_se_uvozi_nazaj(odjemalec):
    prenos.uvozi(paket(zapis(slika="slike/1.webp", digitalno=True, opomba="Škatla\nmanjka"),
                       zapis("Druga"), slike={"slike/1.webp": slika()}))
    prej = odjemalec.get("/izvoz.json").json()
    izvoz = odjemalec.get("/izvoz.zip")
    izid = prenos.uvozi(io.BytesIO(izvoz.content), zamenjaj=True)
    assert izid["novih"] == izid["odstranjenih"] == 0
    assert odjemalec.get("/izvoz.json").json() == prej
    assert odjemalec.get("/" + prej[0]["slika"]).content == slika()
    assert odjemalec.get("/izvoz.csv").content.startswith(b"\xef\xbb\xbfid;tip;naslov")


def test_ocene_iz_vec_virov(odjemalec):
    def vir(ocena, ime):
        return {"ocena": ocena, "povezava": f"https://example.com/{ime}", "stevilo": 12345}
    prenos.uvozi(paket(zapis("A", ocene={"metacritic": vir(70, "mc"), "steam": vir(95, "st")}),
                       zapis("B", ocene={"metacritic": vir(80, "mc"), "steam": vir(60, "st")})))
    prenos.uvozi(paket(zapis("A", ocene={"igdb": vir(77.5, "ig"), "opencritic": {"povezava": "https://example.com/oc"}})))
    stran = odjemalec.get("/stvar/1").text
    mesta = [stran.index(f"https://example.com/{x}") for x in ("mc", "st", "oc", "ig")]
    assert mesta == sorted(mesta)  # Uvoz enega vira ne izbriše drugih.
    assert '<b class="odlicno">95 %</b>' in stran and '<b class="dobro">77,5</b>' in stran and "12.345 ocen" in stran and "Brez ocene" in stran

    def seznam(razvrsti):
        # Ocena je na sliki, zato je v HTML pred naslovom.
        pari = re.findall(r"</span>(\d+)</span>.*?<strong>(.*?)</strong>", odjemalec.get(f"/?razvrsti={razvrsti}").text, re.S)
        return [(naslov, ocena) for ocena, naslov in pari]
    assert seznam("metacritic") == [("B", "80"), ("A", "70")]
    assert seznam("steam") == [("A", "95"), ("B", "60")]
    assert "<th class=\"stevilka\">OpenCritic</th>" in odjemalec.get("/?pogled=tabela").text
    assert "metacritic;steam;opencritic;igdb" in odjemalec.get("/izvoz.csv").text


@pytest.mark.parametrize("vir, ocena, pricakovano", [
    ("metacritic", 90, "odlicno"), ("metacritic", 89.5, "dobro"), ("opencritic", 75, "dobro"),
    ("igdb", 74, "mesano"), ("metacritic", 50, "mesano"), ("metacritic", 49, "slabo"),
    ("steam", 95, "odlicno"), ("steam", 94, "dobro"), ("steam", 79, "mesano"), ("steam", 39, "slabo"),
    ("steam", 0, "slabo"), ("metacritic", None, ""),
])
def test_stopnja_ocene(vir, ocena, pricakovano):
    assert main.stopnja(vir, ocena) == pricakovano


def test_barva_ocene_v_mrezi_sledi_viru(odjemalec):
    ocene = {"metacritic": {"ocena": 92}, "steam": {"ocena": 92}}
    prenos.uvozi(paket(zapis(ocene=ocene)))
    assert 'class="ocena odlicno"' in odjemalec.get("/").text
    assert 'class="ocena dobro"' in odjemalec.get("/?razvrsti=steam").text
    assert all(f'<b class="{s}">' in odjemalec.get("/stvar/1").text for s in ("odlicno", "dobro"))


STARE = [
    (87, "metascore", "različica za PC", "https://www.metacritic.com/game/a/"),
    (92, "druga", "delež pozitivnih ocen na Steamu, 19.008 ocen", "https://store.steampowered.com/app/130/"),
    (80, "druga", "ocena Nintendo Life", "https://www.metacritic.com/game/b/"),
]
NOVE = [
    ("metacritic", 87, None, "različica za PC"), ("steam", 92, 19008, ""), ("metacritic", None, None, "Nintendo Life: 80"),
]


def test_stare_ocene_dobijo_vir(tmp_path, monkeypatch):
    """Nadgradnja baze in uvoz starega paketa morata dati enak izid."""
    for ime, pot in (("PODATKI", ""), ("BAZA", "zbirka.db"), ("SLIKE", "slike"), ("KOPIJE", "kopije")):
        monkeypatch.setattr(baza, ime, tmp_path / pot)
    vse = baza.NADGRADNJE
    monkeypatch.setattr(baza, "NADGRADNJE", vse[:3])
    baza.pripravi()
    with baza.transakcija() as db:
        for i, (ocena, vrsta, opomba, povezava) in enumerate(STARE):
            db.execute("INSERT INTO stvar (kljuc, vrsta_id, naslov, iskanje, dodano, ocena, vrsta_ocene, opomba_ocene,"
                       " vir_ocene) VALUES (?, 'igra', 'A', 'a', '2026-12-28', ?, ?, ?, ?)",
                       (f"igra|{i}", ocena, vrsta, opomba, povezava))
    monkeypatch.setattr(baza, "NADGRADNJE", vse)
    baza.pripravi()
    with baza.povezava() as db:
        iz_baze = [tuple(v) for v in db.execute(
            "SELECT vir, ocena, stevilo, opomba, povezava FROM ocena ORDER BY stvar_id")]
    assert iz_baze == [(*n, s[3]) for n, s in zip(NOVE, STARE)]
    for (ocena, vrsta, opomba, povezava), nova in zip(STARE, iz_baze):
        [(vir, o)] = prenos._stare_ocene(
            {"ocena": ocena, "vrsta_ocene": vrsta, "opomba_ocene": opomba, "vir_ocene": povezava}).items()
        assert (vir, o["ocena"], o.get("stevilo"), o["opomba"], o["povezava"]) == nova


def test_datum_izida(odjemalec):
    prenos.uvozi(paket(zapis(izid="2016-11-18"), zapis("Leto", izid="1998"),
                       zapis("Mesec", izid="2027-03"), zapis("Brez")))
    prenos.uvozi(paket(zapis()))  # Paket brez datuma obstoječega ne izbriše.
    assert "18. 11. 2016" in odjemalec.get("/stvar/1").text
    assert "Datum izida" not in odjemalec.get("/stvar/4").text
    tabela = odjemalec.get("/?pogled=tabela&razvrsti=izid").text
    mesta = [tabela.index(x) for x in ("marec 2027", "18. 11. 2016", ">1998<", ">Brez<")]
    assert mesta == sorted(mesta)
    assert odjemalec.get("/izvoz.json").json()[0]["izid"] == "2016-11-18"


def test_stara_baza_dobi_datum_izida(tmp_path, monkeypatch):
    for ime, pot in (("PODATKI", ""), ("BAZA", "zbirka.db"), ("SLIKE", "slike"), ("KOPIJE", "kopije")):
        monkeypatch.setattr(baza, ime, tmp_path / pot)
    vse = baza.NADGRADNJE
    monkeypatch.setattr(baza, "NADGRADNJE", vse[:1])
    baza.pripravi()
    with baza.transakcija() as db:
        db.execute("INSERT INTO stvar (kljuc, vrsta_id, naslov, iskanje, dodano)"
                   " VALUES ('igra|a', 'igra', 'A', 'a', '2026-12-28')")
    monkeypatch.setattr(baza, "NADGRADNJE", vse)
    baza.pripravi()
    with baza.povezava() as db:
        assert tuple(db.execute("SELECT naslov, izid FROM stvar").fetchone()) == ("A", "")
    assert len(list(baza.KOPIJE.glob("*.db"))) == 1


def test_zamenjava_odstrani_manjkajoce(odjemalec):
    prenos.uvozi(paket(zapis(), zapis("Druga", digitalno=True)))
    izid = prenos.uvozi(paket(zapis("Druga")), zamenjaj=True)
    assert izid["odstranjenih"] == 1
    assert (izid["skupaj"]["stvari"], izid["skupaj"]["izvodi"]) == (1, 1)
    assert list(baza.KOPIJE.glob("*.db"))


@pytest.mark.parametrize("slab", [
    zapis(ocena=101), zapis(tip="film"), zapis(fizicno=False), zapis(slika="slike/ni.webp"),
    zapis(vir_ocene="javascript:alert(1)"), zapis(naslov=""), zapis(slika="slike/lazna.webp"),
    zapis(ocene={"ign": {}}), zapis(ocene={"igdb": {"ocena": 101}}), zapis(ocene={"igdb": {"povezava": "data:x"}}),
    zapis(ocene=[]), zapis(ocene={"steam": {"stevilo": "9"}}), zapis(izid="2026-13-01"), zapis(izid="8. 10. 2021"),
])
def test_napaka_ne_spremeni_zbirke(odjemalec, slab):
    prenos.uvozi(paket(zapis()))
    odgovor = odjemalec.post("/uvoz", files={
        "paket": ("a.zip", paket(zapis("Nova"), slab, slike={"slike/lazna.webp": b"<script>"}))})
    assert odgovor.status_code == 422
    assert len(odjemalec.get("/izvoz.json").json()) == 1


def test_uvoz_z_druge_strani_je_zavrnjen(odjemalec):
    datoteka = {"paket": ("a.zip", paket(zapis()))}
    assert odjemalec.post("/uvoz", files=datoteka, headers={"Origin": "http://zlo.test"}).status_code == 403
    datoteka["paket"][1].seek(0)
    assert odjemalec.post("/uvoz", files=datoteka, headers={"Origin": "http://testserver"}).status_code == 200


def test_naslov_je_ubezan(odjemalec):
    prenos.uvozi(paket(zapis("<img src=x onerror=1>")))
    assert "<img src=x" not in odjemalec.get("/").text


@pytest.mark.parametrize("n,pricakovano", [
    (1, "1 izvod"), (2, "2 izvoda"), (3, "3 izvodi"), (5, "5 izvodov"), (101, "101 izvod"), (190, "190 izvodov")])
def test_sklanjatev(n, pricakovano):
    assert jezik.Prevajalec("sl").kolicina(n, "izvod") == pricakovano


OPISANA = dict(zanri="Akcija; Igranje vlog (RPG)", opis="Lovi pošasti.", opis_en="Catch monsters.")


def test_opis_in_zanri(odjemalec):
    prenos.uvozi(paket(zapis(**OPISANA), zapis("Druga", zanri="Akcija"), zapis("Brez")))
    prenos.uvozi(paket(zapis()))  # Paket brez opisa obstoječega ne izbriše.
    stran = odjemalec.get("/stvar/1").text
    assert "Lovi pošasti." in stran and ">Igranje vlog (RPG)<" in stran and "Catch" not in stran
    seznam = odjemalec.get("/", params={"zanr": "Igranje vlog (RPG)"}).text
    assert re.findall(r"<strong>(.*?)</strong>", seznam) == ["Pokémon Sun"]
    assert "<span>Akcija</span><small>2</small>" in seznam
    assert odjemalec.get("/", params={"zanr": "vlog"}).text.count('<li><a href="/stvar/') == 0


def test_preklop_jezika(odjemalec):
    prenos.uvozi(paket(
        zapis(**OPISANA, izid="2016-11-18", ocena=87.5, opomba_ocene="različica za PC"),
        zapis("Samo slovensko", opis="Le slovenski opis."),
        zapis("Zeleni Yoshi", tip="figurica", platforma="amiibo", naslov_en="Green Yoshi")))
    assert odjemalec.get("/").text.startswith('<!doctype html>\n<html lang="sl">')
    assert odjemalec.post("/jezik", data={"jezik": "en"}).url.path == "/nastavitve"
    stran = odjemalec.get("/stvar/1").text
    for besedilo in ('<html lang="en">', "Catch monsters.", ">Action<", "18 November 2016",
                     "<b>3DS</b>", ">Physical<", ">87.5<", "PC version"):
        assert besedilo in stran
    assert 'lang="sl">Le slovenski opis.' in odjemalec.get("/stvar/2").text
    assert "3 items, 3 copies, one attic" in odjemalec.get("/").text
    assert "<strong>Green Yoshi</strong>" in odjemalec.get("/?q=green").text
    assert "<strong>Green Yoshi</strong>" in odjemalec.get("/?q=zeleni").text
    odgovor = odjemalec.post("/uvoz", files={"paket": ("a.zip", paket(zapis(naslov="")))})
    assert "Record 1 (no title): the title or platform is missing." in odgovor.text
    odjemalec.post("/jezik", data={"jezik": "xx"})
    assert '<html lang="en">' in odjemalec.get("/").text
    odjemalec.post("/jezik", data={"jezik": "sl"})
    assert "Lovi pošasti." in odjemalec.get("/stvar/1").text


def test_nastavitve(odjemalec):
    assert "Ni še nobene." in odjemalec.get("/nastavitve").text
    assert odjemalec.get("/uvoz").url.path == "/nastavitve"
    odgovor = odjemalec.post("/uvoz", files={"paket": ("a.zip", paket(zapis()))})
    assert "V paketu: 1 zapis, 1 stvar, 1 izvod." in odgovor.text
    assert "Shranjenih: 1, največ 10." in odgovor.text


def test_predogled_velikosti(odjemalec):
    assert "predogled" not in odjemalec.get("/nastavitve").text  # Prazna zbirka nima česa pokazati.
    prenos.uvozi(paket(zapis(slika="slike/a.webp"), zapis("Brez slike"), slike={"slike/a.webp": slika()}))
    stran = odjemalec.get("/nastavitve").text
    predogled = stran[stran.index('class="mreza predogled"'):]
    assert "Pokémon Sun" in predogled and "Brez slike" not in predogled
    assert stran.count('type="range"') == 2


def test_vsa_besedila_imajo_prevod():
    besedila = set()
    for predloga in (main.TUKAJ / "templates").glob("*.html"):
        besedila |= set(re.findall(r'\bt\("(.+?)"[,)]', predloga.read_text()))
    besedila |= set(re.findall(r'(?:NapakaUvoza|napaka)\("(.+?)"[,)]', (main.TUKAJ / "prenos.py").read_text()))
    besedila |= set(main.OBLIKE.values()) | {v[0] for v in main.RAZVRSTITVE.values()}
    besedila |= {"Igra", "Igre", "Figurica", "Figurice", "Kot naprava", "Svetel", "Temen"}
    assert len(besedila) > 60
    assert besedila - set(jezik.ANGLESKO) == set()


@pytest.mark.parametrize("sl,en", [
    ("delež pozitivnih ocen na Steamu, 289.570 ocen", "positive reviews on Steam, 289,570 reviews"),
    ("Steam: 1.012,5 h igranja (stanje 31. 12. 2026)", "Steam: 1,012.5 h played (as of 31 December 2026)"),
    ("Steam: 52 min igranja, nazadnje 1. 3. 2025 (stanje 31. 12. 2026)",
     "Steam: 52 min played, last on 1 March 2025 (as of 31 December 2026)"),
    ("Nintendo: vsaj 10 h igranja, nazadnje 26. 12. 2026 (stanje 31. 12. 2026)",
     "Nintendo: at least 10 h played, last on 26 December 2026 (as of 31 December 2026)"),
    ("Nintendo: kratek čas igranja (stanje 31. 12. 2026)",
     "Nintendo: a little while played (as of 31 December 2026)"),
    ("Moja opomba", "Moja opomba"),
])
def test_prevod_opomb(sl, en):
    assert jezik.Prevajalec("en").opomba(sl) == en
    assert jezik.Prevajalec("sl").opomba(sl) == sl


IGRANO = "Steam: 12,5 h igranja, nazadnje 3. 10. 2025 (stanje 31. 12. 2026)"


def test_nazadnje_igrano(odjemalec):
    prenos.uvozi(paket(
        zapis("Nikoli"), zapis("Prej", opomba="Steam: 52 min igranja, nazadnje 28. 9. 2025 (stanje 31. 12. 2026)"),
        zapis("Zadnja", opomba=f"Škatla manjka.\n{IGRANO}"),
        zapis("Brez datuma", opomba="Steam: 5 h igranja (stanje 31. 12. 2026)")))
    naslovi = re.findall(r"<strong>(.*?)</strong>", odjemalec.get("/?razvrsti=igrano").text)
    assert naslovi[:2] == ["Zadnja", "Prej"]
    stran = odjemalec.get("/stvar/3").text
    assert "<dd>12,5 h</dd>" in stran and "<dd>3. 10. 2025</dd>" in stran
    assert '<p class="opomba">Škatla manjka.</p>' in stran
    odjemalec.post("/jezik", data={"jezik": "en"})
    stran = odjemalec.get("/stvar/3").text
    assert "<dd>12.5 h</dd>" in stran and "<dd>3 October 2025</dd>" in stran
    stran = odjemalec.get("/stvar/4").text
    assert "<dd>5 h</dd>" in stran and "Last played" not in stran


def test_igrano_na_steamu_in_nintendu(odjemalec):
    prenos.uvozi(paket(
        zapis("Steam", opomba=IGRANO),
        zapis("Oboje", opomba=f"{IGRANO}\nŠkatla manjka.\nNintendo: vsaj 20 h igranja, nazadnje 24. 12. 2026 (stanje 31. 12. 2026)"),
        zapis("3DS", opomba="Nintendo: vsaj 45 h igranja (stanje 8. 2. 2020)"),
        zapis("Kratko", opomba="Nintendo: kratek čas igranja (stanje 31. 12. 2026)")))
    naslovi = re.findall(r"<strong>(.*?)</strong>", odjemalec.get("/?razvrsti=igrano").text)
    assert naslovi == ["Oboje", "Steam", "3DS", "Kratko"]
    stran = odjemalec.get("/stvar/2").text
    assert "<dd>12,5 h</dd>" in stran and "<dd>vsaj 20 h</dd>" in stran
    assert "<dd>24. 12. 2026</dd>" in stran and "<dd>3. 10. 2025</dd>" not in stran
    assert '<p class="opomba">Škatla manjka.</p>' in stran
    stran = odjemalec.get("/stvar/3").text
    assert "Igrano na Nintendu" in stran and "stanje 8. 2. 2020" in stran and "Nazadnje igrano</dt>" not in stran
    stran = odjemalec.get("/stvar/4").text
    assert "<dd>kratek čas</dd>" in stran and "Opomba</h2>" not in stran
    odjemalec.post("/jezik", data={"jezik": "en"})
    assert "<dd>a little while</dd>" in odjemalec.get("/stvar/4").text
    assert "<dd>at least 20 h</dd>" in odjemalec.get("/stvar/2").text


def test_cas_igranja_po_konzolah(odjemalec):
    prenos.uvozi(paket(
        zapis("Brez podatka", opomba="Škatla manjka."),
        zapis("Kratko", opomba="Nintendo: kratek čas igranja (stanje 31. 12. 2026)"),
        zapis("Minute", opomba="Steam: 52 min igranja (stanje 31. 12. 2026)"),
        zapis("Vsota", opomba="Steam: 1,5 h igranja (stanje 31. 12. 2026)\n"
              "Nintendo (Switch): vsaj 5 h igranja, nazadnje 29. 1. 2024 (stanje 31. 12. 2026)\n"
              "Nintendo (Wii U): kratek čas igranja (stanje 8. 2. 2020)"),
        zapis("Šest", opomba="Nintendo: vsaj 6 h igranja (stanje 31. 12. 2026)"),
        zapis("Tisoč", opomba="Steam: 1.012,5 h igranja (stanje 31. 12. 2026)")))
    naslovi = re.findall(r"<strong>(.*?)</strong>", odjemalec.get("/?razvrsti=cas").text)
    assert naslovi == ["Tisoč", "Vsota", "Šest", "Minute", "Kratko", "Brez podatka"]
    stran = odjemalec.get("/stvar/4").text
    assert "Igrano na Nintendu (Switch)</dt><dd>vsaj 5 h</dd>" in stran
    assert "Igrano na Nintendu (Wii U)</dt><dd>kratek čas</dd>" in stran
    assert "<dd>29. 1. 2024</dd>" in stran and "Opomba</h2>" not in stran
    assert jezik.Prevajalec("en").opomba("Nintendo (Wii U): vsaj 1 h igranja (stanje 8. 2. 2020)") \
        == "Nintendo (Wii U): at least 1 h played (as of 8 February 2020)"


@pytest.mark.parametrize("naslov,ime,pricakovano", [
    ("Monster Hunter Rise", "Monster Hunter", {"Monster Hunter: World"}),
    ("Half-Life 2", "Half-Life", {"Half-Life: Source"}),
    ("The Legend of Zelda: Breath of the Wild", "The Legend of Zelda", {"The Legend of Zelda: Echoes of Wisdom"}),
    ("DOOM", "DOOM", {"DOOM II"}),
    ("Rise", "", set()),
    ("Monster Prom", "", set()),
    ("New Super Lucky’s Tale", "", set()),
])
def test_serija(naslov, ime, pricakovano):
    naslovi = ["Monster Hunter Rise", "Monster Hunter: World", "Monster Prom", "Half-Life 2", "Half-Life: Source",
               "The Legend of Zelda: Breath of the Wild", "The Legend of Zelda: Echoes of Wisdom", "The Last of Us",
               "DOOM", "DOOM II", "Rise", "Rise of the Tomb Raider", "New Super Lucky’s Tale", "New Super Mario Bros. 2"]
    igre = [{"id": st, "naslov": n} for st, n in enumerate(naslovi)]
    serija, idji = serije.poisci(naslovi.index(naslov), igre)
    assert (serija, {naslovi[i] for i in idji}) == (ime, pricakovano)


def test_meni_in_serija_na_strani_igre(odjemalec):
    prenos.uvozi(paket(zapis("Portal"), zapis("Portal 2"), zapis("Link", tip="figurica", platforma="amiibo")))
    stran = odjemalec.get("/stvar/1").text
    assert "Še iz serije Portal" in stran and "<strong>Portal 2</strong>" in stran
    assert "<span>3DS</span><small>2</small>" in stran
    assert "Še iz serije" not in odjemalec.get("/stvar/3").text
    assert "<span>3DS</span>" in odjemalec.get("/ni-te-strani").text


def test_igre_istega_razvijalca(odjemalec):
    prenos.uvozi(paket(
        zapis("Portal", razvijalec="Valve"), zapis("Portal 2", razvijalec="Valve; Drugi"),
        zapis("Dota 2", razvijalec="Valve", izid="2013-07-09"), zapis("Skupna", razvijalec="Drugi; Valve"),
        zapis("Tuja", razvijalec="Valve South"), zapis("Brez")))
    prenos.uvozi(paket(zapis("Portal")))  # Paket brez razvijalca obstoječega ne izbriše.

    def naslovi(html):
        return re.findall(r"<strong>(.*?)</strong>", html)

    stran = odjemalec.get("/stvar/1").text
    serija, studio = stran.split("Še od razvijalca Valve</h2>")
    assert '<a href="/?razvijalec=Valve">Valve</a>' in serija
    assert naslovi(serija) == ["Portal 2"] and naslovi(studio) == ["Dota 2", "Portal 2", "Skupna"]
    stran = odjemalec.get("/stvar/2").text  # Skupna igra je pri obeh razvijalcih.
    assert naslovi(stran.split("Še od razvijalca Drugi</h2>")[1]) == ["Skupna"]
    assert naslovi(stran).count("Skupna") == 2 and naslovi(stran).count("Portal") == 2
    assert "azvijalc" not in odjemalec.get("/stvar/6").text
    seznam = odjemalec.get("/?razvijalec=Valve").text
    assert sorted(naslovi(seznam)) == ["Dota 2", "Portal", "Portal 2", "Skupna"]
    assert 'name="razvijalec" value="Valve"' in seznam and "Razvijalec: <b>Valve</b>" in seznam
    assert odjemalec.get("/izvoz.json").json()[0]["razvijalec"] == "Valve"


def test_trgovine(odjemalec):
    pc = dict(platforma="PC", fizicno=False, digitalno=True)
    prenos.uvozi(paket(zapis("Obe", **pc), zapis("Overwatch", platforma="PC"), zapis("Obe", platforma="Switch")))
    novi = [zapis("Obe", **pc, trgovina="Steam"), zapis("Obe", **pc, trgovina="GOG"),
            zapis("Overwatch", platforma="PC", trgovina="Battle.net"), zapis("Nova", **pc, trgovina="GOG")]
    for _ in range(2):  # Izvod brez trgovine jo dobi, ponovni uvoz ne podvoji ničesar.
        assert prenos.uvozi(paket(*novi))["skupaj"]["izvodi"] == 5
    assert prenos.uvozi(paket(zapis("Obe", **pc)))["skupaj"]["izvodi"] == 5  # Stari paket ne doda dvojnika.

    def naslovi(**p):
        return sorted(re.findall(r"<strong>(.*?)</strong>", odjemalec.get("/", params=p).text))

    assert naslovi(platforma="PC") == ["Nova", "Obe", "Overwatch"]
    assert naslovi(platforma="PC/GOG") == ["Nova", "Obe"] and naslovi(platforma="PC/Steam") == ["Obe"]
    assert naslovi(platforma="PC/Battle.net", oblika="fizicno") == ["Overwatch"]
    assert naslovi(platforma="Switch/GOG") == []
    seznam = odjemalec.get("/?platforma=PC/GOG").text
    assert 'value="PC/GOG" checked><span>GOG</span><small>2</small>' in seznam
    assert "Switch, PC · Steam, GOG" in seznam
    stran = odjemalec.get("/stvar/1").text
    assert "3 izvodi" in stran and "<b>PC, Steam</b>" in stran and "<b>PC, GOG</b>" in stran and "<b>Switch</b>" in stran
    prej = odjemalec.get("/izvoz.json").json()
    assert [z["trgovina"] for z in prej if z["naslov"] == "Obe"] == ["", "Steam", "GOG"]
    izid = prenos.uvozi(io.BytesIO(odjemalec.get("/izvoz.zip").content), zamenjaj=True)
    assert izid["skupaj"]["izvodi"] == 5 and odjemalec.get("/izvoz.json").json() == prej
    izid = prenos.uvozi(paket(zapis("Obe", **pc, trgovina="GOG")), zamenjaj=True)
    assert izid["skupaj"]["izvodi"] == 1 and naslovi(platforma="PC/GOG") == ["Obe"]


def test_stara_baza_dobi_trgovine(tmp_path, monkeypatch):
    for ime, pot in (("PODATKI", ""), ("BAZA", "zbirka.db"), ("SLIKE", "slike"), ("KOPIJE", "kopije")):
        monkeypatch.setattr(baza, ime, tmp_path / pot)
    vse = baza.NADGRADNJE
    monkeypatch.setattr(baza, "NADGRADNJE", vse[:5])
    baza.pripravi()
    with baza.transakcija() as db:
        for i, opomba in enumerate(["Steam: 5 h\nPC: Steam, GOG", "PC: GOG", "Moja PC: GOG zbirka"], 1):
            db.execute("INSERT INTO stvar (id, kljuc, vrsta_id, naslov, iskanje, dodano, opomba)"
                       " VALUES (?, ?, 'igra', 'A', 'a', '2026-12-28', ?)", (i, f"igra|{i}", opomba))
            db.execute("INSERT INTO izvod (stvar_id, platforma_id, oblika, dodano) VALUES (?, 1, 'digitalno', '2026')", (i,))
    monkeypatch.setattr(baza, "NADGRADNJE", vse)
    baza.pripravi()
    with baza.povezava() as db:
        assert [v[0] for v in db.execute("SELECT opomba FROM stvar ORDER BY id")] == ["Steam: 5 h", "", "Moja PC: GOG zbirka"]
        assert [tuple(v) for v in db.execute("SELECT stvar_id, trgovina, dodano FROM izvod")] == [(i, "", "2026") for i in (1, 2, 3)]
