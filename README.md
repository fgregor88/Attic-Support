# Attic Support

Popis iger in figuric, ki prej ali slej končajo na podstrešju. Teče v Dockerju na domačem NAS-u, vmesnik je v slovenščini in angleščini.

Prva različica zbirko **prikaže**: mreža z naslovnicami, tabela, iskanje, filtri in razvrščanje, na strani igre pa še izvodi, ure s Steama ter igre iz iste serije in istega razvijalca. Novi vnosi pridejo s paketom ZIP na strani »Nastavitve«, kjer so tudi jezik, videz, velikost naslovnic in značke z oceno ter izvoz. Ročni vnos bo dodan kasneje.

Zbirka in slike niso v tem repozitoriju. So samo v mapi `docker/attic-support` na NAS-u.

## Namestitev na Synology

Potrebuješ DSM 7.2 ali novejši s paketom Container Manager. Sliko za Docker pripravi GitHub, zato na NAS ne nalagaš kode.

1. V File Station ustvari mapo `docker/attic-support`.
2. V Container Manager izberi **Project > Create**. Ime je `attic-support`, pot je `/docker/attic-support`. Prilepi vsebino datoteke [`docker-compose.yml`](docker-compose.yml) in dokončaj čarovnika.
3. Odpri `http://IP-NASLOV-NASA:18420`, izberi **Nastavitve** in v razdelku **Uvoz** naloži `zbirka-izvoz.zip`. Izpisati se mora 188 stvari in 190 izvodov.

Če je mapa na drugem disku ali so vrata 18420 zasedena, v YAML popravi `/volume1/docker/attic-support` oziroma prvo številko v `18420:8000`.

Aplikacija nima prijave. Namenjena je samo domačemu omrežju, zato vrat 18420 na usmerjevalniku ne odpiraj v internet.

## Posodobitev

V Container Manager izberi projekt, nato **Action > Stop**, **Action > Clean** in **Action > Build**. NAS prenese najnovejšo sliko, zbirka ostane v svoji mapi.

Baza se ob zagonu nadgradi sama, pred tem se shrani njena kopija.

## Varnostna kopija

Vse je v mapi `docker/attic-support`:

- `zbirka.db` je baza,
- `slike` so naslovnice in slike figuric,
- `varnostne-kopije` je zadnjih 10 kopij baze, narejenih pred uvozi in nadgradnjami.

Kopiraj celo mapo, na primer s Hyper Backup. Najbolj zanesljivo je, da med kopiranjem ni uvoza. Za obnovitev ustavi projekt, vrni mapo in projekt zaženi. Druga možnost je »Vse s slikami (ZIP)« v nastavitvah.

## Oblika paketa za uvoz

ZIP vsebuje natanko eno datoteko `zbirka.json` (seznam zapisov) in slike, na katere kaže polje `slika` glede na mapo te datoteke.

```json
[
  {
    "tip": "igra",
    "naslov": "Metroid Dread",
    "platforma": "Switch",
    "trgovina": "",
    "skupina": "Metroidvania in raziskovanje",
    "fizicno": true,
    "digitalno": false,
    "ocene": {
      "metacritic": {"ocena": 88, "povezava": "https://www.metacritic.com/game/metroid-dread/", "dne": "2026-12-28"}
    },
    "slika": "slike/24.webp",
    "opomba": "",
    "izid": "2021-10-08",
    "zanri": "Metroidvania; Akcija",
    "opis": "Samus Aran na planetu ZDR beži pred roboti EMMI.",
    "opis_en": "Samus Aran evades the EMMI robots on planet ZDR.",
    "naslov_en": "",
    "razvijalec": "MercurySteam; Nintendo"
  }
]
```

- Obvezni so `tip` (`igra` ali `figurica`), `naslov`, `platforma` in vsaj eno od `fizicno` in `digitalno`. Pri figurici je `platforma` znamka, na primer `amiibo`, `skupina` pa serija.
- Vsaka platforma iste igre je svoj zapis. Aplikacija jih po naslovu združi v eno igro z več izvodi. Velike črke, naglasi in ločila pri tem ne štejejo.
- `trgovina` je po želji, na primer `Steam`, `GOG` ali `Battle.net`. Ista igra v dveh trgovinah sta dva zapisa in dva izvoda. Škatla s kodo ima `fizicno: true` in trgovino. Obstoječi izvod brez trgovine jo ob uvozu dobi, zapis brez trgovine pa obstoječih izvodov ne spremeni in ne podvoji.
- `izid` je datum, ko je igra prvič izšla, ne datum prihoda v posamezno trgovino. Če dan ali mesec nista znana, zadošča `2021-10` ali `2021`.
- `zanri` so slovenska imena, ločena s podpičjem. Seznam z angleškimi imeni je v `app/jezik.py`.
- `razvijalec` je studio, ki je igro naredil, ne založnik. Več jih loči s podpičjem. Ime istega studia mora biti povsod zapisano enako.
- `ocene` ima ključe `metacritic`, `steam`, `opencritic` in `igdb`. Vsak vir ima `ocena` (0 do 100 ali `null`), `povezava`, `stevilo` (koliko ocen), `opomba` in `dne`, vse po želji. Pri Steamu je ocena delež pozitivnih. Barva ocene je modra od 90, zelena od 75, oranžna od 50 in rdeča pod 50, pri Steamu pa od 95, od 80, od 40 in pod 40. Uvoz zamenja samo vire, ki so v paketu. Starejši paketi z eno oceno (`ocena`, `vrsta_ocene`, `vir_ocene`) še vedno delujejo.
- `opis` je slovenski, `opis_en` angleški. Če eden manjka, se v obeh jezikih pokaže drugi. `naslov_en` izpolni samo, če se angleški naslov razlikuje.
- Iz vrstice v `opomba` oblike `Steam: 12,5 h igranja, nazadnje 28. 10. 2015 (stanje 31. 12. 2026)` aplikacija prebere ure in razvrščanje »Nazadnje igrano«. Enako prebere `Nintendo: vsaj 10 h igranja, nazadnje 26. 12. 2026 (stanje 31. 12. 2026)`; Nintendo pokaže samo spodnjo mejo, zato »vsaj«, pod eno uro pa samo `Nintendo: kratek čas igranja (stanje 31. 12. 2026)`. Če si igro igral na več konzolah, ima vsaka svojo vrstico, na primer `Nintendo (Wii U): vsaj 1 h igranja (stanje 8. 2. 2020)`. Ena igra ima lahko več vrstic: za »Nazadnje igrano« velja najpoznejši datum, za »Čas igranja« pa seštevek.
- **Dopolni** doda nove stvari in izvode ter posodobi obstoječe. Prazna polja ne izbrišejo starih podatkov.
- **Zamenjaj** odstrani še vse, česar v paketu ni. Uporabi ga za brisanje: izvozi zbirko, odstrani zapis in jo uvozi nazaj.
- Ob napaki v kateremkoli zapisu se ne spremeni nič.
- Slike so WebP, JPEG ali PNG.

## Razvoj

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/uvicorn app.main:app --reload
```

Ob vsaki spremembi veje `main` GitHub požene teste, zgradi sliko in jo objavi kot `ghcr.io/fgregor88/attic-support`.

Python, FastAPI in SQLite, brez koraka za gradnjo vmesnika. Besedila so v predlogah slovenska, prevodi so v `app/jezik.py`. Test opozori, če kateri manjka. Shema je v `app/baza.py`: `stvar` je naslov, `izvod` je primerek na platformi, `ocena` je ocena enega vira. Nove vrste (filmi, serije, knjige) so nove vrstice v tabeli `vrsta`, njihova posebna polja gredo v `stvar.dodatno`.

Pisava Bricolage Grotesque je pod licenco SIL OFL 1.1 (`app/static/bricolage-OFL.txt`).
