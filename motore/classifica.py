"""Classificazione delle notizie: tema, aree, fascia di punteggio, selezione consigliata. Usato dal motore e dalla pagina."""
import collections

from .punteggio import _re_lista, trova
from .cluster import token

_RX = {}
FASCE = ("ottima", "buona", "mediocre", "da_scartare")
ETICHETTE = {"ottima": "Ottima", "buona": "Buona", "mediocre": "Mediocre", "da_scartare": "Da scartare"}


def rx(nome, parole):
    k = (nome, len(parole), hash(tuple(parole)))
    if k not in _RX:
        _RX[k] = _re_lista(parole)
    return _RX[k]


def tema_aree(cfg, titolo, titolo_o, riass, riass_o):
    tt, tr = titolo + " " + titolo_o, riass + " " + riass_o
    best, bscore = "altro", 0
    for nome, parole in cfg["temi"].items():
        r = rx("t" + nome, parole)
        sc = 2 * len(trova(r, tt)) + len(trova(r, tr))
        if sc > bscore:
            best, bscore = nome, sc
    aree = [a for a, parole in cfg["aree"].items() if rx("a" + a, parole).search(tt + " " + tr)]
    return best, aree


def fascia(cfg, formato, punteggio):
    s = cfg["formati"][formato].get("fasce") or {"ottima": 75, "buona": 65, "mediocre": 50}
    if punteggio >= s["ottima"]:
        return "ottima"
    if punteggio >= s["buona"]:
        return "buona"
    if punteggio >= s["mediocre"]:
        return "mediocre"
    return "da_scartare"


def firma_notizia(n):
    c = collections.Counter(t for e in [x for l in n["chi_ne_parla"].values() for x in l]
                            for t in set(token(e["titolo"] + " " + (e.get("titolo_it") or ""))))
    return sorted(t for t, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:10])


def links_notizia(n):
    return [e["link"] for l in n["chi_ne_parla"].values() for e in l][:30]


def jacc(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0


def completa(cfg, formato, n):
    """Aggiunge a una notizia: tema, aree, n_it, n_est, fascia (da config corrente)."""
    n["tema"], n["aree"] = tema_aree(cfg, n["titolo"], n["titolo_originale"], n["riassunto"], n["riassunto_originale"])
    c = n["chi_ne_parla"]
    n["n_it"] = sum(1 for e in c["italia"] if e["indipendente"])
    n["n_est"] = sum(1 for e in c["estero"] if e["indipendente"])
    n["fascia"] = fascia(cfg, formato, n["punteggio"])
    return n


def consiglia(cfg, formato, notizie):
    """Pre-seleziona le migliori N notizie, diverse tra loro: solo fascia ottima/buona, max X per tema e per area,
    niente due notizie sullo stesso fatto. Segna n['consigliata'] e n['perche']. Ritorna il numero di consigliate."""
    sel = cfg.get("selezione", {})
    N = cfg["formati"][formato].get("consigliate", 6)
    max_t, max_a, simile = sel.get("max_per_tema", 2), sel.get("max_per_area", 2), sel.get("firma_simile", 0.4)
    for n in notizie:
        n["consigliata"] = False
        n.pop("perche", None)
    temi, aree, prese = collections.Counter(), collections.Counter(), []
    medie = sorted(n["n_indipendenti"] for n in notizie)
    mediana = medie[len(medie) // 2] if medie else 0
    for n in sorted(notizie, key=lambda x: -x["punteggio"]):
        if len(prese) >= N:
            break
        if n["fascia"] not in ("ottima", "buona") or n.get("usata_prima"):
            continue
        if temi[n["tema"]] >= max_t or any(aree[a] >= max_a for a in n["aree"]):
            continue
        f = firma_notizia(n)
        if any(jacc(f, firma_notizia(p)) >= simile for p in prese):
            continue
        motivi = []
        if temi[n["tema"]] == 0:
            motivi.append("tema nuovo nella selezione")
        if any(aree[a] == 0 for a in n["aree"]):
            motivi.append("area nuova: " + ", ".join(a for a in n["aree"] if aree[a] == 0))
        if n["n_indipendenti"] > mediana:
            motivi.append(f"molte fonti ({n['n_indipendenti']})")
        motivi.append("fascia " + ETICHETTE[n["fascia"]].lower() + f" ({n['punteggio']})")
        n["consigliata"], n["perche"] = True, ", ".join(motivi)
        prese.append(n)
        temi[n["tema"]] += 1
        for a in n["aree"]:
            aree[a] += 1
    return len(prese)
