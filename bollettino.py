"""
Bollettino delle Smentite — generatore (trimestrale).

Cosa fa:
1. SELEZIONE (solo codice, nessun modello): legge le pagine degli articoli
   pubblicati in una finestra di date e ne estrae le frasi con un annuncio,
   una promessa o una scadenza («ha annunciato», «promette», «entro il…»).
   Tiene al massimo una frase per articolo, 3 per sezione, 2 per attore e
   MAX_VOCI in tutto, distribuite tra i mesi della finestra.
2. VERIFICA (modello con ricerca web): per ogni voce stabilisce l'esito oggi
   — mantenuto, smentito, rinviato, ancora aperto, non verificabile — con una
   fonte. Può anche scartare una frase che non è davvero un annuncio
   («non pertinente»). Un esito con una fonte che non compare tra i risultati
   della ricerca diventa «non verificabile»: lo decide il codice.
3. BOZZA PRIVATA: il conteggio lo fa il codice; la bozza va in privato su
   Telegram (stessa chat del report) e nel Summary della run. Non scrive nel
   repo e non pubblica niente. Il JSON completo resta come artifact della run,
   per la pubblicazione dopo la lettura di Ferruccio.

Uso:
  python bollettino.py --da 2026-07-01 --a 2026-10-31            (completo)
  python bollettino.py --da 2026-07-01 --a 2026-10-31 --solo-selezione
"""

import argparse
import glob
import html
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import date

MAX_CANDIDATI = 24     # voci mandate al modello (alcune verranno scartate)
MAX_VOCI = 15          # voci nel bollettino, al massimo
SEZIONI_ESCLUSE = {"Sport"}   # annunci di atleti e squadre: non sono potere
MAX_PER_SEZIONE = 4
MAX_PER_ATTORE = 2
TENTATIVI = 2
ESITI = ["smentito", "rinviato", "mantenuto", "ancora aperto", "non verificabile"]
FILE_JSON = "bollettino_bozza.json"

# Verbi di annuncio/promessa e scadenze esplicite.
RE_ANNUNCIO = re.compile(
    r"\b(ha annunciato|annuncia|hanno annunciato|ha promesso|promette|promettono|"
    r"si è impegnat\w*|si sono impegnat\w*|ha garantito|garantisce|ha assicurato|"
    r"assicura che|ha dichiarato che .{0,80}(sarà|saranno|entro|verrà|verranno)|"
    r"entro (il|la|fine|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre|\d{1,2} \w+))\b", re.I)
# Frasi da scartare: non sono promesse di un attore con potere.
RE_ESCLUDI = re.compile(
    r"funeral|cerimonia|camera ardente|verbali|non esclud|sondaggio|risultat|"
    r"classifica|partita|gara|finale|uscita (del|di) (film|album|disco)|"
    r"in uscita|al cinema|in libreria|biglietti", re.I)
# Attore: la sequenza di parole maiuscole subito prima del verbo, oppure un
# soggetto istituzionale comune. È un'approssimazione, usata solo per limitare
# le voci per attore.
RE_ATTORE = re.compile(
    r"((?:[A-ZÀ-Ý][\wÀ-ÿ'’.-]+\s){1,3})(?:ha |hanno |si è |si sono |annuncia|promette|garantisce|assicura)")
SOGGETTI = ["governo", "commissione", "ministero", "bce", "fed", "casa bianca",
            "cremlino", "parlamento", "consiglio"]


# ── 1. Selezione ─────────────────────────────────────────────────────────────

def testo_pagina(percorso: str) -> dict:
    t = open(percorso, encoding="utf-8").read()
    sez = re.search(r'<meta property="article:section" content="([^"]+)"', t)
    tit = re.search(r'<h1 class="post-titolo">(.*?)</h1>', t, re.S)
    # Solo il testo dell'articolo: niente sezione, data, tag, fonti, prospettive.
    testo = re.search(r'<div class="post-testo">(.*?)</div>', t, re.S)
    corpo = html.unescape(re.sub(r"<[^>]+>", " ", testo.group(1) if testo else ""))
    return {
        "sezione": sez.group(1) if sez else "",
        "titolo": html.unescape(re.sub(r"<[^>]+>", "", tit.group(1))).strip() if tit else "",
        "testo": re.sub(r"\s+", " ", corpo).strip(),
    }


def frasi(testo: str) -> list:
    return [f.strip() for f in re.split(r"(?<=[.!?»])\s+(?=[A-ZÀ-Ý«])", testo) if f.strip()]


def attore(frase: str) -> str:
    m = RE_ATTORE.search(frase)
    if m:
        return m.group(1).strip().lower()
    basso = frase.lower()
    for s in SOGGETTI:
        if s in basso:
            return s
    return ""


def parole(frase: str) -> set:
    return {w for w in re.findall(r"\w{4,}", frase.lower())}


def simile(a: str, b: str) -> bool:
    """Stesso annuncio raccontato in due articoli (anche di sezioni diverse)."""
    pa, pb = parole(a), parole(b)
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) > 0.4


def seleziona(da: date, a: date) -> list:
    candidati = []
    for percorso in sorted(glob.glob("docs/20*/*/*/*/index.html")):
        parti = percorso.split("/")
        try:
            giorno = date(int(parti[1]), int(parti[2]), int(parti[3]))
        except (ValueError, IndexError):
            continue
        if not (da <= giorno <= a):
            continue
        pagina = testo_pagina(percorso)
        if pagina["sezione"] in SEZIONI_ESCLUSE:
            continue
        for f in frasi(pagina["testo"]):
            if 40 <= len(f) <= 400 and RE_ANNUNCIO.search(f) and not RE_ESCLUDI.search(f):
                candidati.append({
                    "data": giorno.isoformat(),
                    "sezione": pagina["sezione"],
                    "titolo": pagina["titolo"],
                    "url": "https://corrispondente.filoclastos.it/" + "/".join(parti[1:5]) + "/",
                    "frase": f,
                    "attore": attore(f),
                })
                break   # una sola frase per articolo

    # Distribuzione tra i mesi: si pesca a turno dal mese meno rappresentato,
    # dentro ogni mese dal più vecchio al più recente.
    per_mese = defaultdict(list)
    for c in candidati:
        per_mese[c["data"][:7]].append(c)
    scelti, per_sez, per_att = [], Counter(), Counter()
    while len(scelti) < MAX_CANDIDATI and any(per_mese.values()):
        for mese in sorted(per_mese):
            while per_mese[mese]:
                c = per_mese[mese].pop(0)
                if per_sez[c["sezione"]] >= MAX_PER_SEZIONE:
                    continue
                if c["attore"] and per_att[c["attore"]] >= MAX_PER_ATTORE:
                    continue
                if any(simile(c["frase"], s["frase"]) for s in scelti):
                    continue
                scelti.append(c)
                per_sez[c["sezione"]] += 1
                if c["attore"]:
                    per_att[c["attore"]] += 1
                break
            if len(scelti) >= MAX_CANDIDATI:
                break
    scelti.sort(key=lambda c: c["data"])
    for i, c in enumerate(scelti, 1):
        c["id"] = i
    print(f"✓ Selezione: {len(candidati)} articoli con un annuncio, {len(scelti)} voci scelte.")
    return scelti


# ── 2. Verifica ──────────────────────────────────────────────────────────────

SYSTEM = """Sei Il Corrispondente IA, un commentatore ironico generato dall'intelligenza artificiale. Racconti notizie vere: i fatti li riporti esatti e con la loro fonte; il commento usa gli strumenti della satira (ironia, paradosso, esagerazione dichiarata), ma mai sui fatti.

Stai preparando il «Bollettino delle Smentite»: per ogni annuncio, promessa o previsione fatta mesi fa da un attore con potere (governi, partiti, aziende, istituzioni), verifichi con la ricerca web che cosa è successo davvero.

REGOLE
- Una voce è «non pertinente» se la frase non contiene un annuncio, una promessa o una previsione verificabile di un attore con potere (per esempio una semplice cronaca, un dato statistico, una stima di analisti). Le voci non pertinenti vengono scartate: è un esito normale.
- Esiti possibili per le altre voci:
  · «mantenuto»: è successo quanto annunciato, nei tempi o quasi;
  · «smentito»: non è successo, o è successo il contrario, o è stato ritirato;
  · «rinviato»: non è ancora successo e la scadenza è stata spostata;
  · «ancora aperto»: la scadenza non è passata o non c'è ancora un esito;
  · «non verificabile»: le fonti trovate non permettono di stabilirlo.
- Ogni esito diverso da «non pertinente» e «non verificabile» deve avere una fonte trovata nella ricerca (nome della testata e indirizzo esatto della pagina). Senza fonte, l'esito è «non verificabile».
- «annuncio»: riscrivi in una frase neutra chi ha annunciato che cosa e quando, senza ironia.
- «cosa_e_successo»: una o due frasi neutre, solo fatti con la loro fonte.
- «commento»: una sola frase ironica sulla distanza tra annuncio e realtà. Mai sui fatti, mai sulle persone in quanto tali, mai battute su morti o malattie. Per gli annunci mantenuti il commento può riconoscerlo con lo stesso tono asciutto.
- Lo stesso metro per tutti: governo e opposizione, aziende e istituzioni, italiani e stranieri.
- Usa le virgolette basse « » dentro i testi, mai le virgolette dritte."""

PROMPT = """Oggi è il {oggi}. Verifica queste {n} voci, tratte da articoli del Corrispondente IA pubblicati tra il {da} e il {a}.

{voci}

Rispondi SOLO con un oggetto JSON, senza testo prima o dopo, in questo formato:
{{
  "voci": [
    {{
      "id": 1,
      "esito": "smentito",
      "annuncio": "…",
      "cosa_e_successo": "…",
      "fonte": "nome testata",
      "url": "https://…",
      "commento": "…"
    }}
  ]
}}
Una voce per ogni id, nello stesso ordine. Per «non pertinente» bastano id ed esito."""


def verifica(voci: list, da: date, a: date) -> tuple:
    import anthropic
    from genera import estrai_json, _nessuna_chiave_doppia, raccogli_url_ricerca

    elenco = "\n\n".join(
        f"[{v['id']}] {v['data']} · {v['sezione']} · «{v['titolo']}»\n{v['frase']}" for v in voci)
    prompt = PROMPT.format(oggi=date.today().strftime("%d/%m/%Y"), n=len(voci),
                           da=da.strftime("%d/%m/%Y"), a=a.strftime("%d/%m/%Y"), voci=elenco)
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], max_retries=5)
    ultimo = None
    for tentativo in range(1, TENTATIVI + 1):
        risposta = client.messages.create(
            model="claude-sonnet-4-6", max_tokens=16000, system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 30}],
        )
        testo = "".join(b.text for b in risposta.content if hasattr(b, "text"))
        if risposta.stop_reason == "max_tokens":
            raise ValueError("Risposta troncata da max_tokens.")
        try:
            dati = json.loads(estrai_json(testo), object_pairs_hook=_nessuna_chiave_doppia)
            return dati.get("voci", []), raccogli_url_ricerca(risposta), risposta.usage
        except (ValueError, json.JSONDecodeError) as e:
            ultimo = e
            print(f"⚠ Tentativo {tentativo}/{TENTATIVI}: JSON non valido ({e}).")
            time.sleep(20)
    raise ultimo


def controlla(voci: list, esiti: list, url_ricerca: set) -> list:
    """Unisce selezione ed esiti; il codice decide cosa resta e cosa cambia."""
    per_id = {e.get("id"): e for e in esiti if isinstance(e, dict)}
    finali = []
    for v in voci:
        e = per_id.get(v["id"], {})
        esito = (e.get("esito") or "non verificabile").strip().lower()
        if esito == "non pertinente":
            continue
        if esito not in ESITI:
            esito = "non verificabile"
        url = (e.get("url") or "").strip()
        nota = ""
        if esito != "non verificabile":
            from genera import normalizza_url
            # Stessa regola dei «fatti» degli articoli: la fonte deve essere
            # tra le pagine che la ricerca web ha davvero restituito.
            if not url or normalizza_url(url) not in url_ricerca:
                nota = f"(esito proposto «{esito}», ma la fonte non risulta tra quelle trovate)"
                esito = "non verificabile"
        finali.append({**v, "esito": esito, "annuncio": e.get("annuncio") or v["frase"],
                       "cosa_e_successo": e.get("cosa_e_successo", ""),
                       "fonte": e.get("fonte", ""), "url_fonte": url,
                       "commento": e.get("commento", ""), "nota_codice": nota})
    return finali


# ── 3. Bozza ─────────────────────────────────────────────────────────────────

def bozza(finali: list, da: date, a: date, scartate: int) -> str:
    conta = Counter(v["esito"] for v in finali)
    righe = [
        "📰 BOLLETTINO DELLE SMENTITE — bozza privata, da non pubblicare",
        f"Annunci pubblicati tra il {da.strftime('%d/%m/%Y')} e il {a.strftime('%d/%m/%Y')}, verificati il {date.today().strftime('%d/%m/%Y')}.",
        "Conteggio: " + " · ".join(f"{e} {conta[e]}" for e in ESITI if conta[e]) +
        f" (scartate perché non erano annunci: {scartate})",
    ]
    for esito in ESITI:
        gruppo = [v for v in finali if v["esito"] == esito]
        if not gruppo:
            continue
        righe.append(f"\n━━ {esito.upper()} ({len(gruppo)}) ━━")
        for v in gruppo:
            righe.append(f"\n[{v['id']}] {v['data']} · {v['sezione']}")
            righe.append(f"Annuncio: {v['annuncio']}")
            if v["cosa_e_successo"]:
                righe.append(f"Com'è andata: {v['cosa_e_successo']}")
            if v["fonte"] or v["url_fonte"]:
                righe.append(f"Fonte: {v['fonte']} {v['url_fonte']}".strip())
            if v["commento"]:
                righe.append(f"Commento: {v['commento']}")
            if v["nota_codice"]:
                righe.append(f"⚠ {v['nota_codice']}")
            righe.append(f"Articolo: {v['url']}")
    return "\n".join(righe)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--da", required=True)
    ap.add_argument("--a", required=True)
    ap.add_argument("--solo-selezione", action="store_true")
    arg = ap.parse_args()
    da, a = date.fromisoformat(arg.da), date.fromisoformat(arg.a)

    voci = seleziona(da, a)
    if arg.solo_selezione or not voci:
        for v in voci:
            print(f"[{v['id']}] {v['data']} · {v['sezione']} · {v['attore'] or '—'}\n    {v['frase'][:220]}")
        return 0

    esiti, url_ricerca, usage = verifica(voci, da, a)
    finali = controlla(voci, esiti, url_ricerca)
    scartate = len(voci) - len(finali)
    # Nel bollettino al massimo MAX_VOCI, le verificabili prima.
    finali.sort(key=lambda v: (v["esito"] == "non verificabile", v["data"]))
    finali = sorted(finali[:MAX_VOCI], key=lambda v: v["data"])
    testo = bozza(finali, da, a, scartate)
    print(testo)
    print(f"\nToken: {usage.input_tokens} in, {usage.output_tokens} out; "
          f"ricerche: {getattr(getattr(usage, 'server_tool_use', None), 'web_search_requests', '?')}")

    with open(FILE_JSON, "w", encoding="utf-8") as f:
        json.dump({"da": arg.da, "a": arg.a, "verificato": date.today().isoformat(),
                   "voci": finali}, f, ensure_ascii=False, indent=2)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("```\n" + testo + "\n```\n")
    if os.environ.get("INVIA", "si") == "si":
        from report_privato import invia
        if not invia(testo):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
