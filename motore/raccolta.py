"""Scarica tutte le fonti in parallelo (robots.txt rispettato, fonte bloccata = saltata), tiene le notizie delle ultime ore
e traduce in italiano i titoli esteri (in locale, gratis) per riconoscere lo stesso fatto tra lingue diverse. Stesso file su PC e cloud."""
import datetime, time
from concurrent.futures import ThreadPoolExecutor, wait

from . import util
from .feed import leggi_feed
from .rete import Rete

UTC = datetime.timezone.utc


def raccogli(fonti, rc, file_archivio, file_cache, ore=13):
    """Ritorna (archivio {link: notizia}, stato_fonti, quante fonti funzionano)."""
    cache = util.leggi_json(file_cache, None) or {}
    cache.setdefault("cond", {})
    cache.setdefault("robots", {})
    arc = util.leggi_json(file_archivio, {})
    if not arc:
        cache["cond"] = {}   # senza archivio i "non e' cambiato" lascerebbero la raccolta vuota
    rete = Rete(rc["timeout_s"], rc["pausa_dominio_s"], cache["robots"])

    def uno(f):
        r = rete.scarica(f["url"], cache["cond"].get(f["url"]))
        voci, stato = [], r["stato"]
        if stato == "ok":
            try:
                voci = leggi_feed(r["corpo"])
                if any((r.get("cond") or {}).values()):
                    cache["cond"][f["url"]] = r["cond"]
            except ValueError:
                stato = "non_feed"
        return f, stato, r.get("errore", ""), voci

    ex = ThreadPoolExecutor(rc["parallelo"])
    futuri = {ex.submit(uno, f): f for f in fonti}
    fatti, in_ritardo = wait(futuri, timeout=rc["tempo_max_s"])
    ex.shutdown(wait=False, cancel_futures=True)
    stato_fonti = {futuri[x]["id"]: "troppo lenta" for x in in_ritardo}
    for x in fatti:
        try:
            f, stato, errore, voci = x.result()
        except Exception as e:
            stato_fonti[futuri[x]["id"]] = f"errore {type(e).__name__}"
            continue
        stato_fonti[f["id"]] = "ok" if stato in ("ok", "invariata") else f"{stato} {errore}"[:80].strip()
        for v in voci:
            if v["data"] and v["titolo"] and v["link"]:
                vecchia = arc.get(v["link"], {})
                arc[v["link"]] = {"f": f["id"], "t": v["titolo"], "r": v["riassunto"], "d": v["data"].isoformat()}
                if vecchia.get("t") == v["titolo"] and vecchia.get("it"):
                    arc[v["link"]]["it"] = vecchia["it"]
    adesso = datetime.datetime.now(UTC)
    lim, poi = adesso - datetime.timedelta(hours=ore), adesso + datetime.timedelta(hours=2)
    arc = {k: v for k, v in arc.items() if lim <= datetime.datetime.fromisoformat(v["d"]) <= poi}
    traduci(arc, {f["id"]: f["lingua"] for f in fonti})
    util.scrivi_json(file_archivio, arc)
    util.scrivi_json(file_cache, cache)
    return arc, stato_fonti, sum(1 for s in stato_fonti.values() if s == "ok")


def traduci(arc, lingue):
    """Mette in arc[link]["it"] il titolo italiano delle notizie estere. Se la traduzione non va, restano senza."""
    da_fare = {}
    for a in arc.values():
        lingua = lingue.get(a["f"], "it")
        if lingua != "it" and not a.get("it"):
            da_fare.setdefault(lingua, []).append(a)
    if not da_fare:
        return
    t0, n = time.time(), 0
    try:
        from .argos import Argos
        motore = Argos()
        for lingua, notizie in da_fare.items():
            if not motore.puo(lingua):
                continue
            for a, it in zip(notizie, motore.traduci(lingua, [a["t"] for a in notizie])):
                a["it"] = it
                n += 1
    except Exception as e:
        util.log(f"traduzione non riuscita: {type(e).__name__}: {str(e)[:120]}")
    if n:
        util.log(f"titoli tradotti: {n} in {time.time() - t0:.0f} s")


def voci(fonti, arc, adesso, ore):
    per_id = {s["id"]: s for s in fonti}
    lim = adesso - datetime.timedelta(hours=ore)
    out = []
    for link, a in arc.items():
        s = per_id.get(a["f"])
        d = datetime.datetime.fromisoformat(a["d"])
        if not s or d < lim or d > adesso + datetime.timedelta(hours=1):
            continue
        it = a.get("it") if s["lingua"] != "it" else None
        out.append({"fonte_id": s["id"], "nome": s["nome"], "paese": s["paese"], "tipo": s["tipo"], "gruppo": s["gruppo"], "peso": s["peso"],
                    "lingua": s["lingua"], "regione": s.get("regione"), "orientamento": s.get("orientamento"), "mezzo": s.get("mezzo"),
                    "titolo": a["t"], "titolo_it": it, "titolo_c": it or a["t"], "link": link, "data": d, "riassunto": a["r"] or ""})
    return out
