# Attic Support

Popis iger in figuric, ki prej ali slej končajo na podstrešju. Teče v Dockerju na domačem NAS-u, vmesnik je slovenski.

Prva različica zbirko **prikaže**: mreža z naslovnicami, tabela, iskanje, filtri in razvrščanje. Novi vnosi pridejo s paketom ZIP na strani »Uvoz in izvoz«. Ročni vnos bo dodan kasneje.

Zbirka in slike niso v tem repozitoriju. So samo v mapi `podatki` na NAS-u.

## Namestitev na Synology

Potrebuješ DSM 7.2 ali novejši s paketom Container Manager.

1. Na GitHubu izberi **Code > Download ZIP** in paket razširi.
2. V File Station ustvari mapo `docker/attic-support` in vanjo naloži **vsebino** razširjene mape. `docker-compose.yml` in mapa `podatki` morata biti neposredno v `docker/attic-support`.
3. V Container Manager odpri **Project > Create**. Ime je `attic-support`, pot je `/docker/attic-support`. Izberi uporabo obstoječega `docker-compose.yml`, spletnega portala ne potrebuješ.
4. Dokončaj čarovnika. Prva gradnja potrebuje internet.
5. Odpri `http://IP-NASLOV-NASA:8420`, izberi **Uvoz in izvoz** in naloži `zbirka-izvoz.zip`. Izpisati se mora 188 stvari in 190 izvodov.

Če je vrata 8420 že zasedel drug program, v `docker-compose.yml` spremeni prvo številko v `8420:8000`.

Aplikacija nima prijave. Namenjena je samo domačemu omrežju, zato vrat 8420 na usmerjevalniku ne odpiraj v internet.

## Posodobitev

1. Prenesi nov ZIP z GitHuba in z njim prepiši datoteke v `docker/attic-support`. Mape `podatki` ne briši.
2. V Container Manager izberi projekt, nato **Stop** in **Action > Clean**. To odstrani samo vsebnik, mapa `podatki` ostane.
3. Pod **Image** odstrani sliko `attic-support`, da se zanesljivo zgradi nova.
4. V projektu izberi **Action > Build**.

Baza se ob zagonu nadgradi sama, pred tem se shrani njena kopija.

## Varnostna kopija

Vse je v mapi `docker/attic-support/podatki`:

- `zbirka.db` je baza,
- `slike` so naslovnice in slike figuric,
- `varnostne-kopije` je zadnjih 10 kopij baze, narejenih pred uvozi in nadgradnjami.

Kopiraj celo mapo, na primer s Hyper Backup. Najbolj zanesljivo je, da med kopiranjem ni uvoza. Za obnovitev ustavi projekt, vrni mapo in projekt zaženi. Druga možnost je »Vse s slikami (ZIP)« na strani za izvoz.

## Oblika paketa za uvoz

ZIP vsebuje natanko eno datoteko `zbirka.json` (seznam zapisov) in slike, na katere kaže polje `slika` glede na mapo te datoteke.

```json
[
  {
    "tip": "igra",
    "naslov": "Metroid Dread",
    "platforma": "Switch",
    "skupina": "Metroidvania in raziskovanje",
    "fizicno": true,
    "digitalno": false,
    "ocena": 88,
    "vrsta_ocene": "metascore",
    "opomba_ocene": "",
    "vir_ocene": "https://www.metacritic.com/game/metroid-dread/",
    "ocena_dne": "2026-12-28",
    "slika": "slike/24.webp",
    "opomba": ""
  }
]
```

- Obvezni so `tip` (`igra` ali `figurica`), `naslov`, `platforma` in vsaj eno od `fizicno` in `digitalno`. Pri figurici je `platforma` znamka, na primer `amiibo`, `skupina` pa serija.
- Vsaka platforma iste igre je svoj zapis. Aplikacija jih po naslovu združi v eno igro z več izvodi. Velike črke, naglasi in ločila pri tem ne štejejo.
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

Python, FastAPI in SQLite, brez koraka za gradnjo vmesnika. Shema je v `app/baza.py`: `stvar` je naslov, `izvod` je primerek na platformi. Nove vrste (filmi, serije, knjige) so nove vrstice v tabeli `vrsta`, njihova posebna polja gredo v `stvar.dodatno`.

Pisava Bricolage Grotesque je pod licenco SIL OFL 1.1 (`app/static/bricolage-OFL.txt`).
