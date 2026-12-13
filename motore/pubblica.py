"""Un giro di pubblicazione sul canale: raccolta di tutte le fonti, ultim'ora, notizia normale (2 ore dopo l'ultimo post).
Se una notizia non supera i controlli di redazione.py non esce. Se il modello non e' disponibile non esce niente."""
import datetime, re, time

from . import util, dedup, groq, classifica, pc, raccolta, scelta as S, redazione as R, telegram as tg
from .cluster import token

UTC = datetime.timezone.utc
STORICO = util.DATI / "telegram_post.json"
STATO = util.DATI / "stato.json"
FONTI = util.DATI / "fonti.json"
REGISTRO = util.DATI / "registro.txt"
AVVIO = [0.0]
ARCHIVIO = util.CACHE / "archivio.json"
CACHE_FEED = util.CACHE / "feed.json"


def giorno_del_fatto(c):
    """Testo del giorno se la prima notizia non e' di oggi, altrimenti None."""
    prima = min(v["data"] for v in c["vs"]).astimezone()
    return R.giorno(prima) if prima.date() < util.ora().date() else None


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
def argomento(st, c, fr):
    """Il tema di una notizia si chiede una volta sola: si ricorda per non consumare richieste."""
    lim = (util.ora() - datetime.timedelta(hours=24)).isoformat()
    st["argomenti"] = [x for x in st.get("argomenti", []) if x[0] >= lim][-200:]
    for _, firma, cat in st["argomenti"]:
        if classifica.jacc(c["firma"], firma) >= 0.6:
            return cat
    cat = R.argomento(fr[:3])
    st["argomenti"].append([util.ora().isoformat(timespec="seconds"), c["firma"], cat])
    return cat


def scrivi(cfg, st, c, voci, categorie=True):
    """Argomento + scrittura + controlli. Ritorna (esito, risultato|motivo, fonti)."""
    fonti = S.fonti_per_scrivere(c["vs"])
    if not fonti or sum(len(v["riassunto"]) + len(v["titolo"]) for v in fonti) < 120:
        return False, "fonti troppo povere (solo titoli)", fonti
    fr = S.fonti_r(fonti)
    try:
        cat = None
        if categorie:
            cat = argomento(st, c, fr)
            if cat not in cfg["telegram"]["argomenti_ammessi"]:
                return False, f"argomento: {cat}", fonti
        r = R.redigi(fr, S.correlate(c, voci), giorno_del_fatto(c))
        r["categoria"] = cat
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
        return False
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
    return True


def fai_ultimora(cfg, st, arc, prova, diario):
    t, b = cfg["telegram"], cfg["breaking"]
    gia = sum(1 for x in storico() if x["tipo"] == "breaking" and x["quando"][:10] == util.oggi())
    if gia >= t["max_breaking_giorno"]:
        return
    adesso = datetime.datetime.now(UTC)
    lista = S.ultimora(cfg, raccolta.voci(cfg["fonti"], arc, adesso, b["finestra_ore"]), adesso,
                       b["testate"], b["minuti"], b["fresca_ore"], b["parole_allerta"], b["parole_escluse"])
    if lista:
        util.log(f"ultim'ora: {len(lista)} fatti con i requisiti, {gia} gia' usciti oggi")
    for c in lista[:2]:
        if gia >= t["max_breaking_giorno"]:
            return
        provati = st["provati"].setdefault(util.oggi() + "-breaking", [])
        if gia_pubblicata(c["links"], c["firma"]) or any(classifica.jacc(c["firma"], x) >= 0.5 for x in provati):
            continue
        ok, r, fonti = scrivi(cfg, st, c, raccolta.voci(cfg["fonti"], arc, adesso, t["finestra_ore"]))
        provati.append(c["firma"])
        util.log(f"ultim'ora «{c['vs'][0]['titolo_c'][:70]}» ({c['n']} testate): {'ok' if ok else r}")
        diario.append("ultim'ora " + ("ok" if ok else f"scartata [{str(r)[:80]}]"))
        if ok and not gia_pubblicata(c["links"], c["firma"], r["titolo"]) and not stesso_fatto(r["titolo"], r["riassunto"]):
            if pubblica(cfg, "breaking", c, r, fonti, prova, {"testate": c["n"]}):
                diario.append(f"PUBBLICATA ultim'ora «{r['titolo'][:70]}»")
            gia += 1


def ore_dall_ultimo():
    tempi = [datetime.datetime.fromisoformat(x["quando"]) for x in storico() if x.get("tipo") != "prova"]
    return (util.ora() - max(tempi)).total_seconds() / 3600 if tempi else 99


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


def fai_normale(cfg, st, arc, prova, diario):
    t = cfg["telegram"]
    if not prova and in_pausa(t):
        diario.append("in pausa")
        return
    scartate = scartate_recenti(t, st)
    adesso = datetime.datetime.now(UTC)
    ferma = ore_dall_ultimo() * 60 >= t["ferma_minuti"]
    voci = raccolta.voci(cfg["fonti"], arc, adesso, t["finestra_ore"])
    cand = S.candidati(cfg, voci, adesso, ferma)
    if not t.get("estere_attive"):
        cand = [c for c in cand if not c["solo_estera"]]
    n_est = sum(c["solo_estera"] for c in cand)
    util.log(f"normale: {len(cand)} candidate ({n_est} solo estere)" + (", bastano 2 testate per le italiane" if ferma else ""))
    diario.append(f"candidate {len(cand)} ({n_est} estere)")
    fatti = 0
    for c in cand:
        if fatti >= t["max_generazioni_per_giro"] or time.time() - AVVIO[0] > t["tempo_max_scrittura_s"]:
            break
        if any(classifica.jacc(c["firma"], x[1]) >= 0.5 for x in scartate) or gia_pubblicata(c["links"], c["firma"]):
            continue
        ok, r, fonti = scrivi(cfg, st, c, voci)
        scartate.append([util.ora().isoformat(timespec="seconds"), c["firma"]])
        util.log(f"- {c['vs'][0]['titolo_c'][:80]} ({c['n']} testate, punteggio {c['punteggio']}): {'ok' if ok else r}")
        if ok or not str(r).startswith("argomento"):
            fatti += 1   # un tema non ammesso non conta: si passa subito alla successiva
        diario.append(("ok " if ok else "scartata ") + c["vs"][0]["titolo_c"][:50] + ("" if ok else f" [{str(r)[:80]}]"))
        if ok and not gia_pubblicata(c["links"], c["firma"], r["titolo"]) and not stesso_fatto(r["titolo"], r["riassunto"]):
            if pubblica(cfg, "normale", c, r, fonti, prova, {"punteggio": c["punteggio"], "testate": c["n"]}):
                diario.append(f"PUBBLICATA «{r['titolo'][:70]}»")
            return
    util.log("nessuna notizia valida in questo giro: non pubblico nulla")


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
    """Casi costruiti a mano per controllare le regole sul testo. Non pubblica.
    Con "post": si controlla un testo gia' scritto, che deve essere intercettato (salvo "atteso_ok")."""
    giusti = totali = 0
    for caso in util.leggi_json(util.BASE / "casi.json", []):
        voci = []
        for i, v in enumerate(caso["notizie"]):
            voci.append({"nome": v["fonte"], "gruppo": v["fonte"], "titolo": v["titolo"], "titolo_c": v.get("titolo_it", v["titolo"]),
                         "riassunto": v["riassunto"], "link": f"https://example.org/{i}", "peso": 0.8, "lingua": v.get("lingua", "it"),
                         "tipo": "nazionale", "data": util.ora() - datetime.timedelta(hours=v["ore_fa"])})
        c = {"vs": voci, "n": len(voci), "firma": dedup.firma(voci), "links": [v["link"] for v in voci]}
        print(f"\n=== CASO: {caso['nome']}\n    atteso: {caso['atteso']}", flush=True)
        if "post" in caso:
            fr = S.fonti_r(voci)
            originale = caso["post"]["riassunto"]
            try:
                _, resto, errori = R.verifica(fr, S.correlate(c, voci), caso["post"]["titolo"], originale)
            except (R.DatiNonChiari, groq.RispostaNonValida) as e:
                resto, errori = originale, [str(e)]
            preso = bool(errori) or resto != originale
            bene = preso != bool(caso.get("atteso_ok"))
            totali += 1
            giusti += bene
            print(f"    {'BENE' if bene else 'MALE'}: " + ("; ".join(errori)[:400] if errori else f"passa: {resto}"), flush=True)
        else:
            ok, r, fonti = scrivi(cfg, {}, c, voci, categorie=caso.get("categoria", False))
            print(testo_post(r, fonti) if ok else f"SCARTATO ({r})", flush=True)
    util.log(f"controlli su testi gia' scritti: {giusti} giusti su {totali}; {groq.consumi()}")


def annota(diario):
    """Registro breve di ogni giro, nel ramo "stato" (le ultime 600 righe)."""
    try:
        righe = REGISTRO.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        righe = []
    righe.append(util.ora().strftime("%d/%m %H:%M") + " | " + " | ".join(diario))
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    REGISTRO.write_text("\n".join(righe[-600:]) + "\n", encoding="utf-8")


def giro(modo="giro", pausa_breaking=False):
    """modo: giro (pubblica), prova (mostra cosa uscirebbe), esame (casi costruiti), controllo (fonti e Telegram, senza modello)."""
    cfg = util.config()
    AVVIO[0] = time.time()
    prova = modo != "giro"
    st = stato()
    q = util.leggi_json(util.CACHE / "quota.json", {})   # le prove contano solo qui
    groq.carica(q if q.get("giorno") else st["quota"])
    errore, diario = None, [modo]
    minuti = cfg["telegram"]["pc_fermo_minuti"]
    if modo == "giro" and pc.attivo(minuti):
        util.log("il PC e' attivo: pubblica lui, il cloud non fa nulla")
        annota(diario + ["PC acceso: pubblica lui"])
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
        arc, stato_fonti, buone = raccolta.raccogli(cfg["fonti"], cfg["rete"], ARCHIVIO, CACHE_FEED, cfg["telegram"]["finestra_ore"] + 1)
        diario.append(f"fonti {buone}/{len(cfg['fonti'])}")
        util.log(f"fonti: {buone} su {len(cfg['fonti'])} funzionano, {len(arc)} notizie in archivio")
        for i, s in stato_fonti.items():
            if s != "ok":
                util.log(f"fonte saltata: {i}: {s}")
        if not buone:
            errore = "nessuna fonte leggibile"
        if modo == "controllo":
            adesso = datetime.datetime.now(UTC)
            voci = raccolta.voci(cfg["fonti"], arc, adesso, cfg["telegram"]["finestra_ore"])
            util.log(f"candidate ora: {len(S.candidati(cfg, voci, adesso))}; nessun testo scritto, nulla pubblicato")
        else:
            if not pausa_breaking:
                fai_ultimora(cfg, st, arc, prova, diario)
            fai_normale(cfg, st, arc, prova, diario)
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
    if modo == "giro":
        usate = " ".join(f"{m.split('/')[-1]}={groq.conteggio.get(m, 0)}" for m in sorted(groq.token_usati))
        annota(diario + ([usate] if usate else []) + ([f"PROBLEMA {errore[:120]}"] if errore else []) + [f"{time.time() - AVVIO[0]:.0f} s"])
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
