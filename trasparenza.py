#!/usr/bin/env python3
"""
Il Corrispondente IA — Conflitto d'interessi con Anthropic

Il Corrispondente IA è scritto da Claude, un modello di Anthropic. Quando un
articolo parla di Anthropic o dei suoi prodotti, il lettore deve saperlo: la
dichiarazione la mette il codice, non il modello. Lo stesso modulo serve a
genera.py per limitare gli articoli dedicati ad Anthropic (al massimo uno ogni
GIORNI_LIMITE_ANTHROPIC giorni).

Due livelli, decisi dal codice:
- parla_di_anthropic: Anthropic, i suoi dirigenti o Claude compaiono in un
  punto qualsiasi dell'articolo (anche di passaggio) → dichiarazione sulla pagina;
- anthropic_soggetto: compaiono nel titolo o nei tag → l'articolo è dedicato ad
  Anthropic e conta per il limite settimanale.
"""

import re

GIORNI_LIMITE_ANTHROPIC = 7

# «Anthropic» e i suoi fondatori non hanno omonimi rilevanti. «Claude» invece sì
# (Claude Monet, Jean-Claude...): conta solo se nello stesso articolo si parla di
# intelligenza artificiale.
RE_ANTHROPIC = re.compile(r"\banthropic\b|\bamodei\b", re.IGNORECASE)
RE_CLAUDE = re.compile(r"(?<![-\w])claude\b", re.IGNORECASE)
RE_CONTESTO_IA = re.compile(
    r"\b(ia|ai|intelligenza artificiale|modell[oi] linguistic[oi]|chatbot|"
    r"opus|sonnet|haiku|mythos|fable)\b", re.IGNORECASE)

DICHIARAZIONE = ("Il Corrispondente IA è scritto da Claude, un modello di intelligenza "
                 "artificiale di Anthropic. Questo articolo parla di Anthropic o dei suoi "
                 "prodotti: chi lo ha scritto non è un osservatore neutrale, e lo diciamo.")


def _testo_completo(p: dict) -> str:
    pezzi = [p.get("titolo"), p.get("post_sito"), p.get("post_x"), p.get("implicazioni")]
    pezzi += [pr.get("testo") for pr in (p.get("prospettive") or []) if isinstance(pr, dict)]
    pezzi += [f.get("testo") for f in (p.get("fatti") or []) if isinstance(f, dict)]
    pezzi += [t for t in (p.get("tag") or []) if isinstance(t, str)]
    return " ".join(x for x in pezzi if isinstance(x, str))


def _menziona(testo: str, contesto: str) -> bool:
    if RE_ANTHROPIC.search(testo):
        return True
    return bool(RE_CLAUDE.search(testo)) and bool(RE_CONTESTO_IA.search(contesto))


def parla_di_anthropic(p: dict) -> bool:
    testo = _testo_completo(p)
    return _menziona(testo, testo)


def anthropic_soggetto(p: dict) -> bool:
    testa = " ".join([p.get("titolo") or ""] + [t for t in (p.get("tag") or []) if isinstance(t, str)])
    return _menziona(testa, _testo_completo(p))
