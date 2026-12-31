import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import baza, main, prenos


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
        import re
        return re.findall(r"<strong>(.*?)</strong>", odjemalec.get("/?" + poizvedba).text)

    assert naslovi("q=pokemon") == ["Pokémon Sun"]
    assert naslovi("platforma=Switch") == ["Bayonetta"]
    assert naslovi("platforma=Switch&oblika=fizicno") == []
    assert naslovi("vrsta=figurica") == []
    assert naslovi("razvrsti=naslov") == ["Ape", "Bayonetta", "Pokémon Sun"]
    assert naslovi("razvrsti=ocena")[-1] == "Ape"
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
    zapis(izid="2026-13-01"), zapis(izid="8. 10. 2021"),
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
    assert main.sklanjaj(n, "izvod", "izvoda", "izvodi", "izvodov") == pricakovano
