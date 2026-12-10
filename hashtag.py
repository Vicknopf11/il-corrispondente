"""
Hashtag per Mastodon e Bluesky, ricavati dal codice dai «tag» dell'articolo
in posts.json (mai scritti dal modello nel testo del post).

Su Mastodon gli hashtag sono il modo principale per essere trovati: chi segue
un hashtag vede i post che lo contengono. Su X non si usano.

Regole:
- al massimo 2 hashtag per post, nell'ordine dei tag dell'articolo;
- niente tag troppo generici (stesso elenco della sintesi longitudinale, più
  qualche voce), niente tag già presenti come hashtag nel testo;
- «intelligenza-artificiale» → #IntelligenzaArtificiale, «afd» → #AFD.
"""

import json
import re

POSTS_FILE = "docs/posts.json"
MAX_HASHTAG = 2
TAG_TROPPO_GENERICI = {
    "italia", "usa", "mondiali", "europei", "cronaca", "nazionale",
    "internazionale", "economia", "sport", "politica", "cultura", "notizie",
    "attualità", "mondo", "giovani",
}


def tag_articolo(data: str, slug: str) -> list:
    try:
        with open(POSTS_FILE, encoding="utf-8") as f:
            archivio = json.load(f)
    except Exception:
        return []
    for ed in archivio.get("edizioni", []):
        if ed.get("data") == data:
            for p in ed.get("post", []):
                if p.get("slug") == slug:
                    return [t for t in (p.get("tag") or []) if isinstance(t, str)]
    return []


def in_hashtag(tag: str) -> str:
    """«fratelli d'italia» → «FratelliDItalia». Stringa vuota se non adatto."""
    parole = [p for p in re.split(r"[\s\-_'’]+", tag.strip()) if p]
    parole = ["".join(c for c in p if c.isalnum()) for p in parole]
    parole = [p for p in parole if p]
    if not parole:
        return ""
    if len(parole) == 1 and len(parole[0]) <= 3 and parole[0].isalpha():
        testo = parole[0].upper()            # sigle: afd → AFD, ue → UE
    else:
        testo = "".join(p[:1].upper() + p[1:] for p in parole)
    if testo.isdigit() or len(testo) > 30:
        return ""
    return "#" + testo


def hashtag_per_post(testo: str, data: str, slug: str) -> list:
    presenti = {h.lower() for h in re.findall(r"#(\w+)", testo or "")}
    scelti = []
    for t in tag_articolo(data, slug):
        if t.strip().lower() in TAG_TROPPO_GENERICI:
            continue
        h = in_hashtag(t)
        if h and h[1:].lower() not in presenti and h not in scelti:
            scelti.append(h)
        if len(scelti) == MAX_HASHTAG:
            break
    return scelti
