"""Deduplica tra giorni (seen.json): la stessa notizia non ricompare, salvo grosso sviluppo."""
import datetime, collections
from . import util
from .cluster import token

SEEN = util.DATI / "seen.json"


def firma(voci):
    c = collections.Counter(t for v in voci for t in set(token(v["titolo_c"])))
    return sorted([t for t, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:10]])


def _jacc(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0


def carica(formato):
    seen = util.leggi_json(SEEN, {})
    limite = (util.ora() - datetime.timedelta(days=30)).strftime("%Y-%m-%d")
    return seen, [r for r in seen.get(formato, []) if r["data"] >= limite]


def gia_vista(registro, voci, n_ind, oggi):
    """Ritorna (esclusa, aggiornamento). Ignora le voci di oggi (riesecuzione dello stesso giorno)."""
    links = {v["link"] for v in voci if v["link"]}
    sig = firma(voci)
    for r in registro:
        if r["data"] >= oggi:
            continue
        if links & set(r["links"]) or _jacc(sig, r["firma"]) >= 0.5:
            if n_ind >= r["n_ind"] * 1.5 and n_ind - r["n_ind"] >= 3:
                return False, True
            return True, False
    return False, False


def registra(formato, registro, scelte, oggi):
    seen = util.leggi_json(SEEN, {})
    tenuti = [r for r in registro if r["data"] != oggi]
    for n in scelte:
        tenuti.append({"data": oggi, "n_ind": n["n_indipendenti"], "titolo": n["titolo"], "links": n["_links"][:30], "firma": n["_firma"]})
    seen[formato] = tenuti
    util.scrivi_json(SEEN, seen)
