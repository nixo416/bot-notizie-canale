"""Raggruppa le notizie sullo stesso fatto: tf-idf su parole del titolo (e un po' del riassunto),
confronto con il centroide del gruppo. Con la traduzione dei titoli funziona anche tra lingue diverse."""
import re, math, unicodedata
from collections import defaultdict

STOP = set("""the and for with from that this have has will are was were but not you your its their they them his her she our
about after before into over under than then who what when where why how can could would should may might more most new says said say
dei del della delle degli dal dalla dalle nel nella nelle negli sul sulla sulle per con tra fra che chi non una uno gli sono
come anche dopo prima ancora ecco cosa quando dove perche questo questa questi queste suo sua suoi sue loro era erano stato stata
les des une dans pour avec sur par est sont qui que aux ses leur nous vous
der die das und mit von den dem ein eine ist sind nicht auch bei aus nach fur uber
los las del por con una para que como mas sus
video foto live ultime notizie news breaking live ultimora oggi ieri""".split())
_tok = re.compile(r"[a-z0-9]+")


def token(testo):
    t = unicodedata.normalize("NFKD", testo.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    out = []
    for w in _tok.findall(t):
        if w in STOP:
            continue
        if w.isdigit():
            if len(w) >= 2:
                out.append(w)
        elif len(w) >= 3:
            out.append(w[:6])
    return out


def raggruppa(voci, soglia=0.42, peso_riass=0.3):
    """voci: dict con 'titolo' (originale), opzionale 'titolo_it' (traduzione), 'riassunto', 'data'.
    Ogni notizia ha DUE rappresentazioni: parole dell'originale e parole della traduzione italiana.
    Il confronto con un gruppo usa la migliore delle due: cosi' inglese-inglese si riconosce dalle parole originali
    e italiano-inglese da quelle tradotte. Ritorna lista di gruppi (liste di indici)."""
    N = len(voci)
    to = [set(token(v["titolo"])) for v in voci]
    tt = [set(token(v["titolo_it"])) if v.get("titolo_it") else to[i] for i, v in enumerate(voci)]
    ris = [set(token(v.get("riassunto", "")[:200])) - to[i] for i, v in enumerate(voci)]
    df = defaultdict(int)
    for i in range(N):
        for t in to[i] | tt[i]:
            df[t] += 1
    idf = lambda t: math.log((N + 1) / (df.get(t, 0) + 1)) + 1
    vo, vt = [], []
    for i in range(N):
        d = {t: idf(t) for t in to[i]}
        for t in ris[i]:
            d[t] = idf(t) * peso_riass
        vo.append(d)
        if tt[i] is to[i]:
            vt.append(d)
        else:
            vt.append({t: idf(t) for t in tt[i]})
    ordine = sorted(range(N), key=lambda i: voci[i]["data"])
    co, ct, no, nt, membri, indice = [], [], [], [], [], defaultdict(set)
    tetto = max(30, int(N * 0.15))

    def coseno(v, cen, ncen):
        if not v:
            return 0.0
        nv = math.sqrt(sum(x * x for x in v.values()))
        return sum(x * cen.get(t, 0) for t, x in v.items()) / (nv * math.sqrt(ncen) + 1e-9) if ncen else 0.0

    for i in ordine:
        if not vo[i] and not vt[i]:
            continue
        chiavi = to[i] | tt[i]
        cand = set()
        for t in chiavi:
            if df[t] <= tetto:
                cand |= indice[t]
        mig, migs = None, soglia
        for c in cand:
            best = 0.0
            for toks, v, cen, ncen in ((to[i], vo[i], co[c], no[c]), (tt[i], vt[i], ct[c], nt[c])):
                comuni = [t for t in toks if t in cen]
                if len(comuni) < 2 and not any(t.isdigit() for t in comuni):
                    if not (len(comuni) == 1 and len(toks) <= 3 and df[comuni[0]] <= 6):
                        continue
                best = max(best, coseno(v, cen, ncen))
            if best > migs:
                mig, migs = c, best
        if mig is None:
            co.append(dict(vo[i])); ct.append(dict(vt[i]))
            no.append(sum(x * x for x in vo[i].values())); nt.append(sum(x * x for x in vt[i].values()))
            membri.append([i]); mig = len(co) - 1
        else:
            for cen, v, nn in ((co, vo[i], no), (ct, vt[i], nt)):
                cc = cen[mig]
                for t, x in v.items():
                    cc[t] = cc.get(t, 0) + x
                nn[mig] = sum(x * x for x in cc.values())
            membri[mig].append(i)
        for t in chiavi:
            indice[t].add(mig)
    return membri
