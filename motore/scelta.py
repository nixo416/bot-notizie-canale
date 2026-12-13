"""Quale notizia pubblicare: stessi criteri su PC e cloud (file identico).
Italiane (almeno una fonte in italiano): 3 testate indipendenti; 2 se non esce nulla da 3 ore. Solo estere: 5.
Precede la piu' rilevante tra quelle arrivate alla soglia nelle ultime 3 ore; le piu' vecchie solo se non ce ne sono."""
import datetime

from . import classifica, dedup
from .cluster import raggruppa, token
from .punteggio import Valutatore, NON_CONTANO, _re_lista
from .redazione import nome_testata

GENERICHE = {"morti", "morto", "almeno", "feriti", "guerra", "nuovo", "govern", "presid", "minist"}


def per_testata(vs):
    """Una notizia per testata indipendente: una per gruppo editoriale; chi ripete lo stesso testo di agenzia conta una volta sola."""
    per_gruppo = {}
    for v in sorted((v for v in vs if v["tipo"] not in NON_CONTANO), key=lambda v: -v["peso"]):
        per_gruppo.setdefault(v["gruppo"], v)
    reps = list(per_gruppo.values())
    tok = [set(token(v["titolo"] + " " + v["riassunto"][:250])) for v in reps]
    tit = [set(token(v["titolo"])) for v in reps]
    padre = list(range(len(reps)))

    def r(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x
    for i in range(len(reps)):
        for j in range(i + 1, len(reps)):
            a, b = reps[i], reps[j]
            if a["lingua"] != b["lingua"]:
                continue
            # tra le estere molte testate ripubblicano il lancio di agenzia con lo stesso titolo e sommari diversi
            if classifica.jacc(tok[i], tok[j]) >= 0.75 or (a["lingua"] != "it" and len(tit[i]) >= 6 and classifica.jacc(tit[i], tit[j]) >= 0.7):
                padre[r(j)] = r(i)
    return [reps[i] for i in sorted({r(i) for i in range(len(reps))})]


def testate_indipendenti(vs):
    reps = per_testata(vs)
    return len(reps), reps


def unisci(gruppi, soglia):
    """Unisce i gruppi che parlano evidentemente dello stesso fatto (titoli scritti in modo diverso o in un'altra lingua)."""
    firme = [dedup.firma(g) for g in gruppi]
    padre = list(range(len(gruppi)))

    def radice(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x
    for i in range(len(gruppi)):
        for j in range(i + 1, len(gruppi)):
            if classifica.jacc(firme[i], firme[j]) >= soglia:
                padre[radice(j)] = radice(i)
    out = {}
    for i, g in enumerate(gruppi):
        out.setdefault(radice(i), []).extend(g)
    return list(out.values())


def gruppi(cfg, voci):
    cl = cfg["clustering"]
    b = cfg.get("breaking", {})
    soglia = b.get("unisci_se_firma_simile", b.get("soglie", {}).get("unisci_se_firma_simile", 0.35))
    g = [[voci[i] for i in x] for x in raggruppa(voci, cl["soglia"], cl["peso_riassunto"])] if voci else []
    return unisci(g, soglia)


def _candidata(vs, reps, punteggio):
    italiana = any(v["lingua"] == "it" for v in vs)
    return {"vs": vs, "n": len(reps), "punteggio": punteggio, "solo_estera": not italiana,
            "firma": dedup.firma(vs), "links": [v["link"] for v in vs][:60]}


def maturata(vs, k):
    """Quando la notizia ha raggiunto la k-esima testata."""
    prima = {}
    for v in sorted((v for v in vs if v["tipo"] not in NON_CONTANO), key=lambda v: v["data"]):
        prima.setdefault(v["gruppo"], v["data"])
    date = sorted(prima.values())
    return date[min(k, len(date)) - 1]


def candidati(cfg, voci, adesso, ferma=False):
    """ferma: non esce nulla da troppo tempo. Ritorna le notizie con abbastanza testate, nell'ordine in cui provarle."""
    t = cfg["telegram"]
    val = Valutatore(cfg, "ultime_24h")
    esc = _re_lista(t["parole_escluse"])
    fresche = datetime.timedelta(hours=t.get("fresche_ore", 3))
    out = []
    for vs in gruppi(cfg, voci):
        reps = per_testata(vs)
        italiana = any(v["lingua"] == "it" for v in vs)
        piena = t["min_testate"] if italiana else t["min_testate_estere"]
        serve = t["min_testate_ferma"] if italiana and ferma else piena
        if len(reps) < serve:
            continue
        # una notizia solo estera senza titolo tradotto potrebbe essere un doppione di un'italiana: non si usa
        if not italiana and not any(v.get("titolo_it") for v in vs):
            continue
        if esc and esc.search(" ".join(v["titolo_c"] for v in vs[:8])):
            continue
        r = val.valuta(vs, adesso)
        if not r:
            continue
        c = _candidata(vs, reps, r["punteggio"])
        c["sotto_soglia"] = len(reps) < piena
        c["vecchia"] = adesso - maturata(vs, serve) > fresche
        out.append(c)
    out.sort(key=lambda c: (c["sotto_soglia"], c["vecchia"], -c["punteggio"], -c["n"]))
    return out


def ultimora(cfg, voci, adesso, testate, minuti, fresca_ore, parole_allerta, parole_escluse):
    """Ultim'ora (regole di sempre): N testate italiane entro M minuti, fatto fresco, parola di allerta, 2 testi indipendenti."""
    t = cfg["telegram"]
    val = Valutatore(cfg, "ultime_24h")
    rx_all, rx_esc = _re_lista(parole_allerta), _re_lista(parole_escluse + t["parole_escluse"])
    out = []
    for vs in gruppi(cfg, voci):
        it = [v for v in vs if v["lingua"] == "it" and v["tipo"] not in NON_CONTANO]
        prima = {}
        for v in sorted(it, key=lambda v: v["data"]):
            prima.setdefault(v["gruppo"], v["data"])
        date = sorted(prima.values())
        if not any(date[i + testate - 1] - date[i] <= datetime.timedelta(minutes=minuti) for i in range(len(date) - testate + 1)):
            continue
        if adesso - min(v["data"] for v in vs) > datetime.timedelta(hours=fresca_ore):
            continue
        testo = " ".join(v["titolo_c"] + " " + v["riassunto"] for v in it)
        if (rx_esc and rx_esc.search(" ".join(v["titolo_c"] for v in vs))) or not (rx_all and rx_all.search(testo)):
            continue
        reps = per_testata(vs)
        if len(reps) < t["min_testate_breaking"]:
            continue
        r = val.valuta(vs, adesso)
        if r:
            out.append(_candidata(vs, reps, r["punteggio"]))
    out.sort(key=lambda c: (-c["punteggio"], -c["n"]))
    return out


def fonti_per_scrivere(vs, massimo=6):
    """Fino a 6 testate diverse, anche in lingue diverse, preferendo i sommari piu' completi; un'italiana se c'e'."""
    ordine = sorted((v for v in vs if v["tipo"] not in NON_CONTANO),
                    key=lambda v: (min(len(v["riassunto"]), 400), v["peso"], v["data"]), reverse=True)
    italiana = next((v for v in ordine if v["lingua"] == "it"), None)
    if italiana:
        ordine.remove(italiana)
        ordine.insert(0, italiana)
    visti, scelte = set(), []
    for v in ordine:
        chiavi = {nome_testata(v["nome"]), v["gruppo"]}
        if chiavi & visti:
            continue
        visti |= chiavi
        scelte.append(v)
        if len(scelte) == massimo:
            break
    return scelte


def fonti_r(vs):
    return [{"fonte": v["nome"], "titolo": v["titolo"], "riassunto": v["riassunto"], "lingua": v["lingua"], "link": v["link"],
             "data": v["data"].astimezone()} for v in vs]


def correlate(c, voci):
    """Le notizie del gruppo piu' quelle vicine per argomento (le piu' recenti), per confrontare i numeri."""
    chiave = set(c.get("firma") or dedup.firma(c["vs"])) - GENERICHE
    links = {v["link"] for v in c["vs"]}
    vicine = [v for v in voci if v["link"] in links or len(chiave & set(token(v["titolo_c"] + " " + v["riassunto"][:200]))) >= 3]
    return [f | {"riassunto": f["riassunto"][:300]} for f in fonti_r(sorted(vicine, key=lambda v: v["data"], reverse=True)[:14])]
