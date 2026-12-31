"""Igre iz iste serije, prepoznane po začetku naslova. Podatka o seriji zbirka nima."""

import re

from .prenos import normaliziraj

NEPOMEMBNE = set("a an and at for in new of on s the to".split())
# Zaporedna številka ali letnica na koncu imena: »Half-Life 2«, »Portal II«, »F1 2021«.
STEVILKA = re.compile(r"\d{1,2}|(19|20)\d\d|[ivx]+")


def _osnova(naslov: str) -> list[str]:
    besede = normaliziraj(re.split(r":| [–—-] ", naslov)[0]).split()
    while len(besede) > 1 and STEVILKA.fullmatch(besede[-1]):
        besede.pop()
    return besede


def poisci(stvar_id: int, igre) -> tuple[str, list[int]]:
    """Vrne ime serije in id-je drugih iger iz nje. Raje nič kot napačno ujemanje."""
    naslov = next(i["naslov"] for i in igre if i["id"] == stvar_id)
    osnova = _osnova(naslov)
    druge = [(i["id"], i["naslov"]) for i in igre if i["id"] != stvar_id]
    normalizirane = [(id_, normaliziraj(n) + " ") for id_, n in druge]
    for dolzina in range(len(osnova), 0, -1):
        zacetek = osnova[:dolzina]
        if dolzina == 1:
            # Ena beseda je premalo (»Rise« in »Rise of the Tomb Raider«), razen če je celo ime.
            idji = [id_ for id_, n in druge if len(osnova) == 1 and _osnova(n) == osnova]
        elif zacetek[-1] in NEPOMEMBNE or (
            dolzina < len(osnova) and sum(b not in NEPOMEMBNE for b in zacetek) < 2
        ):
            continue
        else:
            idji = [id_ for id_, n in normalizirane if n.startswith(" ".join(zacetek) + " ")]
        if idji:
            konec = [m.end() for m in re.finditer(r"\w+", naslov)]
            return naslov[:konec[dolzina - 1]] if dolzina <= len(konec) else naslov, idji
    return "", []
