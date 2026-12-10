"""
Pubblicazione su Bluesky (protocollo AT) dello stesso post uscito su X.

Chiamato da pubblica_tweet.py dopo X e Telegram. Come Telegram, non blocca
mai la pubblicazione: un errore qui viene solo segnalato nei log.

Su Bluesky i link non costano nulla, quindi OGNI post esce con la scheda di
anteprima dell'articolo (titolo, estratto e immagine OG), senza mettere
l'indirizzo nel testo: così il testo resta identico a quello di X.

Secret necessari (GitHub → Settings → Secrets and variables → Actions):
  BLUESKY_HANDLE        es. corrispondente.filoclastos.it
  BLUESKY_APP_PASSWORD  una «password per app» di Bluesky, mai quella vera
"""

import json
import os
import re
from datetime import datetime, timezone

SERVER = "https://bsky.social"
POSTS_FILE = "docs/posts.json"
MAX_GRAFEMI = 300          # limite di Bluesky per il testo di un post
MAX_DESCRIZIONE = 240      # estratto nella scheda di anteprima
MAX_IMMAGINE = 950_000     # Bluesky rifiuta immagini oltre ~976 KB

# Hashtag: # seguito da lettere/cifre (accentate comprese), non preceduto da
# una lettera o da un altro # (così «C#» o «##» non diventano tag).
RE_HASHTAG = re.compile(r"(?<![\w#])#(\w+)", re.UNICODE)


def prepara_testo(testo: str, hashtag: list = None) -> str:
    """Toglie le menzioni (stessa regola di X), aggiunge gli hashtag se c'è
    posto e rispetta i 300 caratteri. Il testo ha la precedenza: gli hashtag
    che non ci stanno vengono tolti, il testo non viene mai tagliato per loro."""
    from pubblica_tweet import togli_menzioni

    testo = togli_menzioni(testo).strip()
    # len() conta i code point, che sono sempre >= dei grafemi: se rientra
    # qui, rientra anche nel conteggio di Bluesky.
    if len(testo) > MAX_GRAFEMI:
        testo = testo[:MAX_GRAFEMI - 1].rstrip() + "…"
    hashtag = list(hashtag or [])
    while hashtag and len(testo) + 2 + len(" ".join(hashtag)) > MAX_GRAFEMI:
        hashtag.pop()
    return f"{testo}\n\n{' '.join(hashtag)}" if hashtag else testo


def facet_hashtag(testo: str) -> list:
    """Rende cliccabili gli hashtag. Bluesky vuole le posizioni in byte UTF-8."""
    facets = []
    for m in RE_HASHTAG.finditer(testo):
        inizio = len(testo[:m.start()].encode("utf-8"))
        fine = len(testo[:m.end()].encode("utf-8"))
        facets.append({
            "index": {"byteStart": inizio, "byteEnd": fine},
            "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": m.group(1)}],
        })
    return facets


def dati_articolo(data: str, slug: str) -> tuple:
    """Titolo ed estratto dell'articolo, presi da posts.json (mai dal modello)."""
    try:
        with open(POSTS_FILE, encoding="utf-8") as f:
            archivio = json.load(f)
    except Exception:
        return "", ""
    for ed in archivio.get("edizioni", []):
        if ed.get("data") != data:
            continue
        for p in ed.get("post", []):
            if p.get("slug") == slug:
                estratto = (p.get("post_sito") or "").strip()
                if len(estratto) > MAX_DESCRIZIONE:
                    estratto = estratto[:MAX_DESCRIZIONE].rsplit(" ", 1)[0] + "…"
                return p.get("titolo", ""), estratto
    return "", ""


def _ora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def pubblica_su_bluesky(testo: str, url: str = None, data: str = None,
                        slug: str = None, percorso_immagine: str = None):
    """Ritorna None se Bluesky non è configurato, True se il post è uscito,
    False in caso di errore. Non solleva mai eccezioni."""
    handle = os.environ.get("BLUESKY_HANDLE")
    password = os.environ.get("BLUESKY_APP_PASSWORD")
    if not handle or not password:
        return None

    import requests

    try:
        r = requests.post(f"{SERVER}/xrpc/com.atproto.server.createSession",
                          json={"identifier": handle, "password": password}, timeout=15)
        if r.status_code != 200:
            print(f"⚠ Bluesky: accesso non riuscito ({r.status_code}) — {r.text[:200]}")
            return False
        sessione = r.json()
        intestazioni = {"Authorization": f"Bearer {sessione['accessJwt']}"}

        from hashtag import hashtag_per_post
        testo_post = prepara_testo(testo, hashtag_per_post(testo, data, slug))
        record = {
            "$type": "app.bsky.feed.post",
            "text": testo_post,
            "createdAt": _ora_iso(),
            "langs": ["it"],
        }
        facets = facet_hashtag(testo_post)
        if facets:
            record["facets"] = facets

        if url:
            titolo, estratto = dati_articolo(data, slug)
            esterno = {"uri": url, "title": titolo or "Il Corrispondente IA",
                       "description": estratto}
            if percorso_immagine and os.path.getsize(percorso_immagine) <= MAX_IMMAGINE:
                with open(percorso_immagine, "rb") as f:
                    ri = requests.post(f"{SERVER}/xrpc/com.atproto.repo.uploadBlob",
                                       headers={**intestazioni, "Content-Type": "image/png"},
                                       data=f.read(), timeout=30)
                if ri.status_code == 200:
                    esterno["thumb"] = ri.json()["blob"]
                else:
                    print(f"⚠ Bluesky: immagine non caricata ({ri.status_code}), scheda senza immagine.")
            record["embed"] = {"$type": "app.bsky.embed.external", "external": esterno}

        rp = requests.post(f"{SERVER}/xrpc/com.atproto.repo.createRecord",
                           headers=intestazioni,
                           json={"repo": sessione["did"], "collection": "app.bsky.feed.post",
                                 "record": record},
                           timeout=15)
    except Exception as e:
        # Solo il tipo di errore: il testo potrebbe contenere dati di accesso.
        print(f"⚠ Bluesky: richiesta fallita ({type(e).__name__})")
        return False

    if rp.status_code == 200:
        print(f"✓ Bluesky: pubblicato — {testo_post[:60]}...")
        return True
    print(f"⚠ Bluesky: errore {rp.status_code} — {rp.text[:200]}")
    return False
