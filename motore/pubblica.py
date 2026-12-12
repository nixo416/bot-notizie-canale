"""Un giro di pubblicazione sul canale: raccolta delle fonti italiane, ultim'ora, notizia normale (2 ore dopo l'ultimo post).
Se una notizia non supera i controlli di redazione.py non esce. Se il modello non e' disponibile non esce niente."""
import datetime, re
from concurrent.futures import ThreadPoolExecutor

from . import util, dedup, groq, classifica, pc, redazione as R, telegram as tg
from .cluster import raggruppa, token
from .feed import leggi_feed
from .punteggio import Valutatore, NON_CONTANO, _re_lista
from .rete import Rete

UTC = datetime.timezone.utc
STORICO = util.DATI / "telegram_post.json"
STATO = util.DATI / "stato.json"
FONTI = util.DATI / "fonti.json"
ARCHIVIO = util.CACHE / "archivio.json"
CACHE_FEED = util.CACHE / "feed.json"


# ------------------------------------------------------------------ raccolta
def raccogli(cfg):
    """Scarica i feed (robots.txt rispettato, fonte bloccata = saltata) e tiene le notizie delle ultime ore."""
    rc = cfg["rete"]
    cache = util.leggi_json(CACHE_FEED, {"cond": {}, "robots": {}})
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

    with ThreadPoolExecutor(rc["parallelo"]) as ex:
        ris = list(ex.map(uno, cfg["fonti"]))
    arc = util.leggi_json(ARCHIVIO, {})
    stato_fonti = {}
    for f, stato, errore, voci in ris:
        buona = stato in ("ok", "invariata")
        stato_fonti[f["id"]] = "ok" if buona else f"{stato} {errore}"[:80].strip()
        for v in voci:
            if v["data"] and v["titolo"] and v["link"]:
                arc[v["link"]] = {"f": f["id"], "t": v["titolo"], "r": v["riassunto"], "d": v["data"].isoformat()}
    limite = datetime.datetime.now(UTC) - datetime.timedelta(hours=cfg["telegram"]["finestra_ore"] + 1)
    arc = {k: v for k, v in arc.items() if datetime.datetime.fromisoformat(v["d"]) >= limite}
    util.scrivi_json(ARCHIVIO, arc)
    util.scrivi_json(CACHE_FEED, cache)
    buone = sum(1 for s in stato_fonti.values() if s == "ok")
    util.log(f"fonti: {buone} su {len(cfg['fonti'])} funzionano, {len(arc)} notizie in archivio")
    for i, s in stato_fonti.items():
        if s != "ok":
            util.log(f"fonte saltata: {i}: {s}")
    return arc, stato_fonti, buone


def voci_da(cfg, arc, adesso, ore):
    fonti = {s["id"]: s for s in cfg["fonti"]}
    lim = adesso - datetime.timedelta(hours=ore)
    voci = []
    for link, a in arc.items():
        s = fonti.get(a["f"])
        d = datetime.datetime.fromisoformat(a["d"])
        if not s or d < lim or d > adesso + datetime.timedelta(hours=1):
            continue
        voci.append({"fonte_id": s["id"], "nome": s["nome"], "paese": s["paese"], "tipo": s["tipo"], "gruppo": s["gruppo"], "peso": s["peso"],
                     "lingua": s["lingua"], "regione": s.get("regione"), "orientamento": s.get("orientamento"), "mezzo": s.get("mezzo"),
                     "titolo": a["t"], "titolo_c": a["t"], "link": link, "data": d, "riassunto": a["r"] or ""})
    return voci


# ------------------------------------------------------------------ scelta
def testate_indipendenti(vs):
    """Testate davvero diverse: una per gruppo editoriale; chi ripete lo stesso testo (agenzia ripresa tale e quale) conta una volta sola."""
    per_gruppo = {}
    for v in sorted((v for v in vs if v["tipo"] not in NON_CONTANO), key=lambda v: -v["peso"]):
        per_gruppo.setdefault(v["gruppo"], v)
    reps = list(per_gruppo.values())
    tok = [set(token(v["titolo"] + " " + v["riassunto"][:250])) for v in reps]
    padre = list(range(len(reps)))

    def r(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x
    for i in range(len(reps)):
        for j in range(i + 1, len(reps)):
            if classifica.jacc(tok[i], tok[j]) >= 0.75:
                padre[r(j)] = r(i)
    capi = {r(i) for i in range(len(reps))}
    return len(capi), [reps[i] for i in sorted(capi)]


def _gruppi(cfg, voci):
    cl = cfg["clustering"]
    gruppi = [[voci[i] for i in g] for g in raggruppa(voci, cl["soglia"], cl["peso_riassunto"])] if voci else []
    return _unisci(gruppi, cfg["breaking"]["unisci_se_firma_simile"])


def _unisci(gruppi, soglia):
    """Unisce i gruppi che parlano evidentemente dello stesso fatto (titoli scritti in modo diverso)."""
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


GENERICHE = {"morti", "morto", "almeno", "feriti", "guerra", "nuovo", "govern", "presid", "minist"}


def _voce_fonte(v):
    return {"fonte": v["nome"], "titolo": v["titolo"], "riassunto": v["riassunto"], "lingua": "it", "link": v["link"],
            "data": v["data"].astimezone()}


def correlate(c, voci):
    """Le notizie del gruppo piu' quelle vicine per argomento (le piu' recenti), per confrontare i numeri."""
    chiave = set(c["firma"]) - GENERICHE
    links = set(c["links"])
    vicine = [v for v in voci if v["link"] in links or len(chiave & set(token(v["titolo"] + " " + v["riassunto"][:200]))) >= 2]
    return [_voce_fonte(v) | {"riassunto": v["riassunto"][:300]} for v in sorted(vicine, key=lambda v: v["data"], reverse=True)[:10]]


def giorno_del_fatto(c):
    """Testo del giorno se la prima notizia non e' di oggi, altrimenti None."""
    prima = min(v["data"] for v in c["vs"]).astimezone()
    return R.giorno(prima) if prima.date() < util.ora().date() else None


def _candidata(vs, n, punteggio):
    return {"vs": vs, "n": n, "punteggio": punteggio, "it": [v for v in vs if v["tipo"] not in NON_CONTANO],
            "firma": dedup.firma(vs), "links": [v["link"] for v in vs][:40]}


def candidati(cfg, arc, adesso, min_testate):
    """Notizie normali: le migliori delle ultime ore con abbastanza testate indipendenti."""
    t = cfg["telegram"]
    val = Valutatore(cfg, "ultime_24h")
    esc = _re_lista(t["parole_escluse"])
    out = []
    for vs in _gruppi(cfg, voci_da(cfg, arc, adesso, t["finestra_ore"])):
        n, _ = testate_indipendenti(vs)
        if n < min_testate or (esc and esc.search(" ".join(v["titolo"] for v in vs[:8]))):
            continue
        r = val.valuta(vs, adesso)
        if r:
            out.append(_candidata(vs, n, r["punteggio"]))
    out.sort(key=lambda c: (-c["punteggio"], -c["n"]))
    return out


def ultimora(cfg, arc, adesso):
    """Ultim'ora: almeno N testate italiane entro M minuti, fatto fresco, parola di allerta, almeno 2 testi indipendenti."""
    b, t = cfg["breaking"], cfg["telegram"]
    val = Valutatore(cfg, "ultime_24h")
    rx_all, rx_esc = _re_lista(b["parole_allerta"]), _re_lista(b["parole_escluse"] + t["parole_escluse"])
    out = []
    for vs in _gruppi(cfg, voci_da(cfg, arc, adesso, b["finestra_ore"])):
        prima = {}
        for v in sorted((v for v in vs if v["tipo"] not in NON_CONTANO), key=lambda v: v["data"]):
            prima.setdefault(v["gruppo"], v["data"])
        date, k = sorted(prima.values()), b["testate"]
        if not any(date[i + k - 1] - date[i] <= datetime.timedelta(minutes=b["minuti"]) for i in range(len(date) - k + 1)):
            continue
        if adesso - min(v["data"] for v in vs) > datetime.timedelta(hours=b["fresca_ore"]):
            continue
        testo = " ".join(v["titolo"] + " " + v["riassunto"] for v in vs)
        if (rx_esc and rx_esc.search(" ".join(v["titolo"] for v in vs))) or not (rx_all and rx_all.search(testo)):
            continue
        n, _ = testate_indipendenti(vs)
        if n < t["min_testate_breaking"]:
            continue
        r = val.valuta(vs, adesso)
        if r:
            out.append(_candidata(vs, n, r["punteggio"]))
    out.sort(key=lambda c: (-c["punteggio"], -c["n"]))
    return out


def fonti_per_scrivere(c):
    """Fino a 3 testate diverse, ciascuna con la sua notizia piu' recente."""
    visti, scelte = set(), []
    for v in sorted(c["it"], key=lambda v: (v["data"], v["peso"]), reverse=True):
        k = R.nome_testata(v["nome"])
        if k not in visti:
            visti.add(k)
            scelte.append(v)
        if len(scelte) >= 3:
            break
    return scelte


def storico_cloud():
    return util.leggi_json(STORICO, [])


def storico():
    """Post del cloud piu' quelli del PC: per i doppioni, le fasce orarie e il massimo di ultim'ora."""
    miei = storico_cloud()
    visti = {p.get("message_id") for p in miei}
    return miei + [p for p in pc.post() if p.get("message_id") not in visti]


def gia_pubblicata(links, firma, titolo=""):
    lim = (util.ora() - datetime.timedelta(days=4)).isoformat()
    for p in storico():
        if p.get("tipo") == "prova" or p["quando"] < lim:
            continue
        if set(links) & set(p.get("links", [])) or classifica.jacc(firma, p.get("firma", [])) >= 0.4:
            return True
        if titolo and classifica.jacc(token(titolo), token(p["titolo"])) >= 0.5:
            return True
    return False


def stesso_fatto(titolo, riassunto):
    """Ultimo controllo contro i doppioni: il modello confronta il post nuovo con quelli delle ultime 48 ore."""
    lim = (util.ora() - datetime.timedelta(hours=48)).isoformat()
    vecchi = [p["titolo"] for p in storico() if p.get("tipo") != "prova" and p["quando"] >= lim]
    if not vecchi:
        return False
    try:
        doppio = R.gia_raccontata(titolo, riassunto, vecchi[-30:])
    except groq.RispostaNonValida:
        doppio = True  # nel dubbio non si pubblica
    if doppio:
        util.log(f"scartata, stesso fatto di un post gia' uscito: «{titolo[:70]}»")
    return doppio


# ------------------------------------------------------------------ scrittura e invio
def scrivi(cfg, c, voci, categorie=True):
    """Argomento + scrittura + controlli. Ritorna (esito, risultato|motivo, fonti)."""
    fonti = fonti_per_scrivere(c)
    if not fonti or sum(len(v["riassunto"]) + len(v["titolo"]) for v in fonti) < 120:
        return False, "fonti troppo povere (solo titoli)", fonti
    fr = [_voce_fonte(v) for v in fonti]
    try:
        if categorie:
            cat = R.argomento(fr)
            if cat not in cfg["telegram"]["argomenti_ammessi"]:
                return False, f"argomento: {cat}", fonti
        r = R.redigi(fr, correlate(c, voci), giorno_del_fatto(c))
        r["categoria"] = cat if categorie else None
    except (groq.RispostaNonValida, R.DatiNonChiari) as e:
        return False, str(e), fonti
    return r["pubblicabile"], (r if r["pubblicabile"] else "; ".join(r["errori"])[:300]), fonti


def testo_post(r, fonti, breaking=False):
    return R.componi_post(r["titolo"], r["riassunto"], [(v["nome"], v["link"]) for v in fonti], breaking=breaking,
                          categoria=r.get("categoria"), paesi=r.get("paesi"))


def pubblica(cfg, tipo, c, r, fonti, prova, extra=None):
    testo = testo_post(r, fonti, tipo == "breaking")
    if prova:
        print("\n" + testo + "\n", flush=True)
        return
    if pc.attivo(cfg["telegram"]["pc_fermo_minuti"]) or gia_pubblicata(c["links"], c["firma"], r["titolo"]):
        util.log("il PC e' tornato o ha gia' pubblicato: il cloud si ferma")
        return
    if tipo == "normale" and in_pausa(cfg["telegram"]):
        util.log("e' appena uscito un altro post: il cloud aspetta")
        return
    mid = tg.invia(testo, silenzioso=silenzioso(cfg["telegram"], util.ora()))
    s = storico_cloud()
    s.append({"id": f"tg-{int(util.ora().timestamp())}-{mid}", "message_id": mid, "tipo": tipo, "quando": util.ora().isoformat(timespec="seconds"),
              "titolo": r["titolo"], "riassunto": r["riassunto"], "fonti": [(v["nome"], v["link"]) for v in fonti],
              "links": c["links"], "firma": c["firma"], "html": testo, "categoria": r.get("categoria"), "stato": "pubblicato", "correzioni": [], **(extra or {})})
    util.scrivi_json(STORICO, s[-400:])
    util.log(f"pubblicata {tipo}: «{r['titolo'][:70]}»")


def fai_ultimora(cfg, st, arc, prova):
    t = cfg["telegram"]
    gia = sum(1 for x in storico() if x["tipo"] == "breaking" and x["quando"][:10] == util.oggi())
    lista = ultimora(cfg, arc, datetime.datetime.now(UTC))
    util.log(f"ultim'ora: {len(lista)} fatti con i requisiti, {gia} gia' usciti oggi")
    for c in lista[:2]:
        if gia >= t["max_breaking_giorno"]:
            return
        if gia_pubblicata(c["links"], c["firma"]) or any(classifica.jacc(c["firma"], x) >= 0.5 for x in st["provati"].get(util.oggi() + "-breaking", [])):
            continue
        ok, r, fonti = scrivi(cfg, c, voci_da(cfg, arc, datetime.datetime.now(UTC), t["finestra_ore"]))
        st["provati"].setdefault(util.oggi() + "-breaking", []).append(c["firma"])
        util.log(f"ultim'ora «{c['vs'][0]['titolo'][:70]}» ({c['n']} testate): {'ok' if ok else r}")
        if ok and not gia_pubblicata(c["links"], c["firma"], r["titolo"]) and not stesso_fatto(r["titolo"], r["riassunto"]):
            pubblica(cfg, "breaking", c, r, fonti, prova, {"testate": c["n"]})
            gia += 1


def silenzioso(t, adesso):
    """Notifica sonora solo dalle suono_dalle alle suono_alle (ora italiana), per tutte le notizie."""
    return not t["suono_dalle"] <= adesso.hour < t["suono_alle"]


def in_pausa(t):
    """Vero se dall'ultimo post (di chiunque, ultim'ora comprese) sono passati meno di pausa_minuti."""
    tempi = [datetime.datetime.fromisoformat(x["quando"]) for x in storico() if x.get("tipo") != "prova"]
    return bool(tempi) and (util.ora() - max(tempi)).total_seconds() < t["pausa_minuti"] * 60


def scartate_recenti(t, st):
    """Le notizie scartate da poco non si riscrivono a ogni controllo: si riprovano dopo riprova_minuti."""
    lim = util.ora() - datetime.timedelta(minutes=t["riprova_minuti"])
    st["scartate"] = [x for x in st.get("scartate", []) if datetime.datetime.fromisoformat(x[0]) > lim]
    return st["scartate"]


def fai_normale(cfg, st, arc, prova):
    t = cfg["telegram"]
    if not prova and in_pausa(t):
        return
    scartate = scartate_recenti(t, st)
    cand = candidati(cfg, arc, datetime.datetime.now(UTC), t["min_testate"])
    util.log(f"normale: {len(cand)} candidate con almeno {t['min_testate']} testate")
    fatti = 0
    for c in cand:
        if fatti >= t["max_generazioni_per_giro"]:
            break
        if any(classifica.jacc(c["firma"], x[1]) >= 0.5 for x in scartate) or gia_pubblicata(c["links"], c["firma"]):
            continue
        ok, r, fonti = scrivi(cfg, c, voci_da(cfg, arc, datetime.datetime.now(UTC), t["finestra_ore"]))
        fatti += 1
        scartate.append([util.ora().isoformat(timespec="seconds"), c["firma"]])
        util.log(f"- {c['vs'][0]['titolo'][:80]} ({c['n']} testate, punteggio {c['punteggio']}): {'ok' if ok else r}")
        if ok and not gia_pubblicata(c["links"], c["firma"], r["titolo"]) and not stesso_fatto(r["titolo"], r["riassunto"]):
            pubblica(cfg, "normale", c, r, fonti, prova, {"punteggio": c["punteggio"], "testate": c["n"]})
            return
    util.log("nessuna notizia valida in questo giro: non pubblico nulla")


def cinque(cfg, arc):
    """Cinque post di prova, scritti da ciascuno dei modelli a confronto, con gli stessi controlli. Non pubblica."""
    adesso = datetime.datetime.now(UTC)
    scelti = []
    for soglia in (cfg["telegram"]["min_testate"], 2):
        for c in candidati(cfg, arc, adesso, soglia):
            if len(scelti) < 8 and not any(classifica.jacc(c["firma"], x["firma"]) >= 0.4 for x in scelti):
                scelti.append(c)
    mostrati = 0
    for c in scelti:
        if mostrati >= 5:
            break
        fonti = fonti_per_scrivere(c)
        fr = [{"fonte": v["nome"], "titolo": v["titolo"], "riassunto": v["riassunto"]} for v in fonti]
        cat = R.argomento(fr)
        if cat not in cfg["telegram"]["argomenti_ammessi"]:
            continue
        mostrati += 1
        print(f"\n===== Notizia {mostrati}: {c['vs'][0]['titolo']} ({c['n']} testate indipendenti) =====", flush=True)
        for modello in cfg["groq"]["confronto"]:
            R.SCRITTORE = modello
            ok, r, fonti = scrivi(cfg, c, voci_da(cfg, arc, adesso, cfg["telegram"]["finestra_ore"]), categorie=False)
            print(f"\n--- scritto da {modello}: " + ("SUPERA i controlli" if ok else f"SCARTATO ({r})"))
            if ok:
                r["categoria"] = cat
                print(testo_post(r, fonti), flush=True)
    R.SCRITTORE = None
    util.log(f"post di prova: {mostrati}; {groq.consumi()}")


# ------------------------------------------------------------------ giro
def controlla_telegram():
    """Solo lettura, per le prove: il token funziona e il bot puo' scrivere nel canale? Non stampa nomi ne' chiavi."""
    try:
        me = tg.chiama("getMe")
        ruolo = tg.chiama("getChatMember", {"chat_id": tg.canale(), "user_id": me["id"]})["status"]
        util.log(f"collegamento a Telegram: {'ok' if ruolo in ('administrator', 'creator') else 'il bot NON e amministratore del canale'}")
    except tg.ErroreTelegram as e:
        util.log(f"collegamento a Telegram: NON funziona ({e})")


def stato():
    s = util.leggi_json(STATO, {})
    for k in ("provati", "quota", "avvisi"):
        s.setdefault(k, {})
    return s


def salva_stato(s):
    ieri = (util.ora() - datetime.timedelta(days=3)).strftime("%Y-%m-%d")
    s.pop("slot_fatti", None)
    for k in ("provati", "avvisi"):
        s[k] = {a: b for a, b in s[k].items() if a[:10] >= ieri or a == "prova"}
    s["provati"].pop("prova", None)
    util.scrivi_json(STATO, s)


def esame(cfg):
    """Casi costruiti a mano per controllare le regole sul testo. Non pubblica."""
    for caso in util.leggi_json(util.BASE / "casi.json", []):
        voci = []
        for i, v in enumerate(caso["notizie"]):
            voci.append({"nome": v["fonte"], "titolo": v["titolo"], "riassunto": v["riassunto"], "link": f"https://example.org/{i}", "peso": 0.8,
                         "tipo": "nazionale", "data": util.ora() - datetime.timedelta(hours=v["ore_fa"])})
        c = {"vs": voci, "it": voci, "n": len(voci), "firma": dedup.firma([{"titolo_c": v["titolo"]} for v in voci]), "links": [v["link"] for v in voci]}
        ok, r, fonti = scrivi(cfg, c, voci, categorie=caso.get("categoria", False))
        print(f"\n=== CASO: {caso['nome']}\n    atteso: {caso['atteso']}", flush=True)
        print(testo_post(r, fonti) if ok else f"SCARTATO ({r})", flush=True)
    util.log(groq.consumi())


def giro(modo="giro", pausa_breaking=False):
    """modo: giro (pubblica), prova (mostra cosa uscirebbe), cinque (cinque post a confronto), esame (casi costruiti),
    controllo (fonti e Telegram, senza modello). Ritorna il codice di uscita."""
    cfg = util.config()
    prova = modo != "giro"
    st = stato()
    q = util.leggi_json(util.CACHE / "quota.json", {})   # le prove contano solo qui
    groq.carica(q if q.get("giorno") else st["quota"])
    errore = None
    minuti = cfg["telegram"]["pc_fermo_minuti"]
    if modo == "giro" and pc.attivo(minuti):
        util.log("il PC e' attivo: pubblica lui, il cloud non fa nulla")
        return 0
    if modo != "giro":
        util.log(f"segno del PC: {'attivo' if pc.attivo(minuti) else 'assente o vecchio'}, {len(pc.post())} post")
    if modo == "esame":
        try:
            esame(cfg)
        except groq.ModelloNonDisponibile as e:
            util.log(f"PROBLEMA: {e}")
            return 1
        finally:
            util.scrivi_json(util.CACHE / "quota.json", dict(groq.conteggio))
        return 0
    if prova:
        controlla_telegram()
    try:
        arc, stato_fonti, buone = raccogli(cfg)
        if not buone:
            errore = "nessuna fonte leggibile"
        if modo == "controllo":
            util.log(f"candidate ora: {len(candidati(cfg, arc, datetime.datetime.now(UTC), cfg['telegram']['min_testate']))}; nessun testo scritto, nulla pubblicato")
        elif modo == "cinque":
            cinque(cfg, arc)
        else:
            if not pausa_breaking:
                fai_ultimora(cfg, st, arc, prova)
            fai_normale(cfg, st, arc, prova)
        if not prova:
            util.scrivi_json(FONTI, stato_fonti)
    except groq.ModelloNonDisponibile as e:
        errore = f"modello non disponibile, non pubblico: {e}"
    except tg.ErroreTelegram as e:
        errore = f"Telegram: {e}"
    finally:
        st["quota"] = dict(groq.conteggio)
        util.scrivi_json(util.CACHE / "quota.json", st["quota"])
        if modo == "giro":
            salva_stato(st)
    if errore:
        util.log("PROBLEMA: " + errore)
        # un solo avviso (email di GitHub) al giorno per lo stesso problema
        chiave = util.oggi() + " " + re.sub(r"\d+", "#", errore)
        if not prova and chiave in st["avvisi"]:
            return 0
        if not prova:
            st["avvisi"][chiave] = True
            salva_stato(st)
        return 1
    return 0
