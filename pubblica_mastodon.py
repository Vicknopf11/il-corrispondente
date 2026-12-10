"""
Pubblicazione su Mastodon dello stesso post uscito su X.

Chiamato da pubblica_tweet.py dopo X, Telegram e Bluesky. Non blocca mai la
pubblicazione: un errore qui viene solo segnalato nei log.

Su Mastodon i link non costano nulla: ogni post esce con il permalink, e
l'istanza ne ricava da sola la scheda di anteprima (titolo e immagine OG).

L'account deve avere attiva l'opzione «Questo è un account automatizzato»
(impostazioni del profilo), come richiesto dalle istanze che ammettono bot.

Regola di mastodon.social: i contenuti di altri vanno attribuiti alla fonte
e l'uso dell'IA generativa va dichiarato. Per questo ogni post chiude con
una riga «Fonte: <testata> · Commento generato da un'IA», dove la testata
viene da posts.json (campo «fonte»), mai dal modello.

Secret necessari (GitHub → Settings → Secrets and variables → Actions):
  MASTODON_SERVER  indirizzo dell'istanza, es. https://esempio.social
  MASTODON_TOKEN   token di un'applicazione con il solo permesso write:statuses
"""

import os

MAX_CARATTERI = 500   # limite predefinito di Mastodon
PESO_LINK = 23        # Mastodon conta ogni link come 23 caratteri
SEPARATORE = "\n\n"
DICHIARAZIONE_IA = "Commento generato da un'IA"


def fonte_articolo(data: str, slug: str) -> str:
    """Testata della notizia, dal campo «fonte» di posts.json."""
    import json
    try:
        with open("docs/posts.json", encoding="utf-8") as f:
            archivio = json.load(f)
    except Exception:
        return ""
    for ed in archivio.get("edizioni", []):
        if ed.get("data") == data:
            for p in ed.get("post", []):
                if p.get("slug") == slug:
                    return (p.get("fonte") or "").strip()
    return ""


def componi_testo(testo: str, url: str = None, fonte: str = "",
                  hashtag: list = None) -> str:
    from pubblica_tweet import togli_menzioni

    testo = togli_menzioni(testo).strip()
    riga_finale = f"Fonte: {togli_menzioni(fonte)} · {DICHIARAZIONE_IA}" if fonte else DICHIARAZIONE_IA
    budget = MAX_CARATTERI - len(SEPARATORE) - len(riga_finale)
    if url:
        budget -= PESO_LINK + 1
    # Gli hashtag stanno su una riga propria, solo se c'è posto: il testo,
    # la fonte e la dichiarazione IA hanno sempre la precedenza.
    hashtag = list(hashtag or [])
    while hashtag and len(testo) + len(SEPARATORE) + len(" ".join(hashtag)) > budget:
        hashtag.pop()
    if hashtag:
        budget -= len(SEPARATORE) + len(" ".join(hashtag))
    if len(testo) > budget:
        testo = testo[:budget - 1].rstrip() + "…"
    if hashtag:
        testo = f"{testo}{SEPARATORE}{' '.join(hashtag)}"
    coda = f"{riga_finale}\n{url}" if url else riga_finale
    return f"{testo}{SEPARATORE}{coda}"


def pubblica_su_mastodon(testo: str, url: str = None, data: str = None,
                         slug: str = None):
    """Ritorna None se Mastodon non è configurato, True se il post è uscito,
    False in caso di errore. Non solleva mai eccezioni.

    La chiave data + slug evita doppioni se la stessa richiesta viene
    ripetuta: Mastodon la riconosce e non pubblica due volte."""
    server = (os.environ.get("MASTODON_SERVER") or "").rstrip("/")
    token = os.environ.get("MASTODON_TOKEN")
    if not server or not token:
        return None
    if not server.startswith("https://"):
        server = "https://" + server.split("://")[-1]

    import requests

    from hashtag import hashtag_per_post
    testo_post = componi_testo(testo, url, fonte_articolo(data, slug),
                               hashtag_per_post(testo, data, slug))
    intestazioni = {"Authorization": f"Bearer {token}"}
    if data and slug:
        intestazioni["Idempotency-Key"] = f"{data}-{slug}"
    try:
        r = requests.post(f"{server}/api/v1/statuses", headers=intestazioni,
                          data={"status": testo_post, "visibility": "public",
                                "language": "it"},
                          timeout=15)
    except Exception as e:
        # Solo il tipo di errore: il testo potrebbe contenere il token.
        print(f"⚠ Mastodon: richiesta fallita ({type(e).__name__})")
        return False

    if r.status_code == 200:
        print(f"✓ Mastodon: pubblicato — {testo_post[:60]}...")
        return True
    print(f"⚠ Mastodon: errore {r.status_code} — {r.text[:200]}")
    return False
