"""Scrive i post per Telegram con un modello su Groq e li controlla. Non pubblica niente.
Flusso: scrivi -> controlli automatici (numeri, copia, lunghezza) -> rilettura dei fatti -> rilettura dell'italiano.
Se qualcosa non torna si riscrive (con l'elenco degli errori); se non torna ancora, la notizia si scarta."""
import datetime, html, re

from . import groq

TENTATIVI = 3
SCRITTORE = None  # per le prove: forza il modello che scrive


def _chiedi(sistema, utente, schema, temperatura=0.1):
    ruolo = "scrittura" if sistema in (SCRITTURA, CORRETTORE) else "scrittura" if sistema == COERENZA else "argomento" if sistema in (ARGOMENTO, DOPPIONE) else "controllo"
    return groq.chiedi(ruolo, sistema, utente, schema, temperatura, SCRITTORE if ruolo == "scrittura" else None)


def _oggetto(**campi):
    return {"type": "object", "properties": campi, "required": list(campi), "additionalProperties": False}


S = {"type": "string"}

# ------------------------------------------------------------------ scrittura
SCRITTURA = """Sei un redattore di un'agenzia di stampa italiana. Ricevi uno o piu' testi (titolo e sommario) sullo stesso fatto, in qualsiasi lingua.
Leggi TUTTO, capisci il fatto, poi scrivilo in italiano con parole tue. Non tradurre frase per frase e non ricalcare il titolo originale.

Compila in quest'ordine:
- chi: chi compie l'azione principale (con il suo ruolo)
- cosa: che cosa ha fatto, e a chi
- perche: il motivo o il contesto, SOLO se e' scritto nei testi; altrimenti lascia vuoto
- titolo: una frase di massimo 90 caratteri, con soggetto e verbo, da cui si capisce chi ha fatto cosa anche senza leggere altro
  Nel titolo non usare cognomi poco noti da soli: scrivi il ruolo ("L'aggressore dello scrittore ...", "Il ministro dell'Agricoltura ...")
- riassunto: 3 o 4 frasi, circa 60-80 parole. Che cosa e' successo, dove, chi lo dice e il contesto, scritto nei testi, che serve a capire perche' conta.
  Se i testi danno poco, bastano 45-65 parole o anche due frasi: meglio corto che gonfiato. Ogni frase deve dire un fatto scritto nei testi:
  non allungare mai con cose inventate o che sai gia' tu, opinioni, previsioni, commenti sulle fonti o sui media o frasi che ripetono il gia' detto
- paesi: codici di due lettere (IT, US, RU...) dei Paesi protagonisti del fatto, il principale per primo, massimo 2; lista vuota se non e' chiaro

Regole:
1. Solo informazioni scritte nei testi. Non aggiungere cause, cifre, ruoli o conseguenze. Se il perche' non c'e', non inventarlo.
2. Ogni persona, gruppo o sigla che nomini va presentata con il ruolo scritto nei testi. Se i testi non dicono chi e', non nominarla.
3. Numeri, date e luoghi identici. Le negazioni restano negazioni.
4. Un'ipotesi resta un'ipotesi (condizionale, "secondo la polizia", "secondo fonti"). Una dichiarazione resta attribuita a chi l'ha fatta.
5. Non confondere chi fa l'azione con chi la subisce.
6. Italiano corretto e naturale, con le parole che userebbe un giornale italiano. Per esempio: un governo "ottiene la fiducia" (non "viene eletto"); una pena "si sconta" (non "si serve"); di piu' morti si dice "le vittime sono quattro, secondo la polizia" (non "confermato il decesso").
7. Controlla gli accordi di genere e di singolare e plurale.
8. Niente virgolettati inventati, niente toni da clickbait. Se un testo finisce troncato, non completare la frase.
9. Ogni frase deve dare un'informazione. Vietate le frasi vuote ("non sono stati forniti dettagli", "le indagini sono in corso" se e' l'unica cosa che dice, "la notizia e' in aggiornamento").
10. Se i testi danno numeri diversi per la stessa cosa, usa quello piu' recente (guarda da quante ore e' uscita ogni fonte) e confermato. Se si parla di piu' episodi, mezzi o luoghi, non attribuire a uno solo il totale.
11. Date e giorni: scrivili SOLO se sono scritti nel titolo o nel sommario delle fonti. La data in cui una fonte e' stata pubblicata NON e' la data del fatto. Non usare "oggi" o "ieri": se le fonti dicono "ieri" o "oggi", scrivi il giorno corrispondente (per esempio "venerdi' 11 dicembre").
12. Un post, un fatto: racconta un solo fatto. Se i testi parlano anche di altri fatti (un altro attacco, un'altra decisione, un altro incontro), lasciali fuori.
13. Non citare nel testo i giornali o le agenzie delle FONTI (ANSA, Sky TG24...): sono elencati sotto il post. "Chi lo dice" e' l'autorita' o la persona (polizia, governo, medici).
14. Niente consigli (di salute, di spesa o di investimento) e niente previsioni sui prezzi."""

_SCHEMA_POST = _oggetto(chi=S, cosa=S, perche=S, titolo=S, riassunto=S, paesi={"type": "array", "items": S})


GIORNI = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")
MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")


def giorno(d):
    return f"{GIORNI[d.weekday()]} {d.day} {MESI[d.month - 1]}"


def testo_fonti(fonti, per_scrivere=False):
    """per_scrivere: a chi scrive non si da' la data di pubblicazione (la scambierebbe per la data del fatto),
    ma solo quante ore fa e' uscita e i giorni che la fonte stessa nomina."""
    adesso = datetime.datetime.now().astimezone()
    blocchi = []
    for i, f in enumerate(fonti, 1):
        d, nota = f.get("data"), ""
        if d and per_scrivere:
            ore = max(0, int((adesso - d.astimezone()).total_seconds() // 3600))
            nota = f", uscita {ore} ore fa"
        elif d:
            nota = f", pubblicata {giorno(d)} alle {d:%H:%M}"
        riga = f"FONTE {i} ({f['fonte']}{nota})\nTitolo: {f['titolo']}\nSommario: {f['riassunto'][:700]}"
        quando = sorted(giorni_permessi([f])) if per_scrivere else []
        if quando:
            riga += "\nGiorni scritti in questa fonte: " + ", ".join(_intero(x) for x in quando)
        blocchi.append(riga)
    return "\n\n".join(blocchi)


def _intero(x):
    return x + "ì" if x in _SETTIMANA[:5] else x


CORRETTORE = """Sei il correttore di bozze di un giornale italiano. Ricevi titolo e riassunto di una notizia.
Rileggi parola per parola e correggi:
- accordi di genere e numero tra articoli, nomi, aggettivi e participi
- parole usate col significato sbagliato (una "pena" si sconta, un "mandato" si esercita)
- calchi da altre lingue e giri di frase che un italiano non direbbe
Non cambiare i fatti, i numeri, i nomi, il significato o il condizionale. Non aggiungere informazioni. Se una frase e' gia' corretta lasciala identica."""

# ------------------------------------------------------------------ controlli automatici
_PAROLE_NUM = {}
for _n, _forme in enumerate((
        "", "", "due two deux zwei dos dois", "tre three trois drei tres três", "quattro four quatre vier cuatro quatro",
        "cinque five cinq fünf cinco", "sei six sechs seis", "sette seven sept sieben siete sete", "otto eight huit acht ocho oito",
        "nove nine neuf neun nueve", "dieci ten dix zehn diez dez", "undici eleven onze elf once", "dodici twelve douze zwölf doce doze")):
    for _p in _forme.split():
        _PAROLE_NUM[_p] = str(_n)


def numeri(testo):
    """Numeri di un testo, in forma confrontabile (3,4 = 3.4; 12,000 = 12.000; 'quattro' = 4)."""
    out = set()
    for m in re.findall(r"\d+(?:[.,  ]\d+)*", testo):
        pezzi = re.split(r"[.,  ]", m)
        if len(pezzi) > 1 and all(len(p) == 3 for p in pezzi[1:]):
            out.add("".join(pezzi))
        else:
            out.add(".".join(pezzi))
    out |= {_PAROLE_NUM[w] for w in re.findall(r"\w+", testo.lower()) if w in _PAROLE_NUM}
    return out


def _parole(t):
    return re.findall(r"\w+", t.lower())


_SETTIMANA = ("luned", "marted", "mercoled", "gioved", "venerd", "sabato", "domenica")
_MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")
_RE_GIORNO = r"\b(luned|marted|mercoled|gioved|venerd|sabato\b|domenica\b)"
_RE_DATA = r"\b(\d{1,2})\s*[°º]?\s+(" + "|".join(_MESI) + r")\b(\s+\d{4})?"


def giorni_scritti(testo):
    """Giorni della settimana e date ("11 dicembre") che compaiono in un testo."""
    t = testo.lower()
    return set(re.findall(_RE_GIORNO, t)) | {f"{int(g)} {m}" for g, m, _ in re.findall(_RE_DATA, t)}


def giorni_permessi(fonti):
    """Solo cio' che le fonti scrivono; "ieri" e "oggi" si traducono con la data di pubblicazione."""
    ok = set()
    for f in fonti:
        testo = (f["titolo"] + " " + f["riassunto"]).lower()
        scritti = giorni_scritti(testo)
        ok |= scritti
        d = f.get("data")
        if not d:
            continue
        giorni = []
        if re.search(r"\bieri\b", testo):
            giorni.append(d - datetime.timedelta(days=1))
        if re.search(r"\b(oggi|stamattina|stamane|stanotte|stasera|questa mattina|questa notte|nella notte)\b", testo):
            giorni.append(d)
        for i, nome in enumerate(_SETTIMANA):
            if nome in scritti:
                giorni.append(d - datetime.timedelta(days=(d.weekday() - i) % 7))
        for x in scritti:
            if x[0].isdigit():
                g, m = x.split()
                try:
                    giorni.append(d.replace(month=_MESI.index(m) + 1, day=int(g)))
                except ValueError:
                    pass
        for g in giorni:
            ok |= {_SETTIMANA[g.weekday()], f"{g.day} {_MESI[g.month - 1]}"}
    return ok


def controlli_automatici(fonti, titolo, riassunto):
    errori = []
    origine = " ".join(f["titolo"] + " " + f["riassunto"] for f in fonti)
    scritto = titolo + " " + riassunto
    senza_date = re.sub(_RE_DATA, " ", scritto, flags=re.I)
    cifre = {n for n in numeri(" ".join(re.findall(r"\d[\d.,  ]*", senza_date)))}
    nuovi = sorted(cifre - numeri(origine + " " + " ".join(f.get("fonte", "") for f in fonti)))
    if nuovi:
        errori.append("numeri che non sono nella fonte: " + ", ".join(nuovi))
    inventati = sorted(giorni_scritti(scritto) - giorni_permessi(fonti))
    if inventati:
        errori.append("giorno o data che le fonti non scrivono (toglilo): " + ", ".join(inventati))
    bilanci = {a or b for a, b in re.findall(r"(\d+)\s+(?:persone\s+)?(?:morti|vittime|uccis)|(?:morti|vittime)[^.\d]{0,50}?(\d+)(?!\s+(?:anni|mezzi|feriti))", scritto, re.I)}
    if len(bilanci) > 1:
        errori.append("due bilanci diversi (" + ", ".join(sorted(bilanci)) + "): scrivi solo il dato piu' aggiornato, nel titolo e nel testo")
    o = _parole(origine)
    pezzi = {tuple(o[i:i + 12]) for i in range(len(o) - 11)}
    r = _parole(riassunto)
    if any(tuple(r[i:i + 12]) in pezzi for i in range(len(r) - 11)):
        errori.append("il riassunto copia una frase della fonte: riscrivila con parole tue")
    if len(titolo) > 110:
        errori.append("titolo troppo lungo")
    if len(riassunto) > 650 or len(riassunto.split()) > 90:
        errori.append("riassunto troppo lungo (massimo 80 parole)")
    if len(riassunto) < 60:
        errori.append("riassunto troppo corto o incompleto")
    return errori


# ------------------------------------------------------------------ riletture
# Domande si'/no su errori precisi: chiedere genericamente "trova gli errori" fa inventare pignolerie al modello.
FATTI = """Sei un verificatore di notizie. Confronta il POST italiano con le FONTI e rispondi alle domande.
Il post e' un riassunto: tralasciare dettagli o usare sinonimi va bene.
Per ogni domanda scrivi prima 'nota' (una frase che confronta fonti e post) e poi 'errore' (true solo se l'errore c'e' davvero).
- ruoli: nel titolo o nel riassunto chi compie l'azione e chi la subisce sono scambiati, oppure dal solo titolo non si capisce a chi succede la cosa?
- inventato: il post afferma un fatto, una causa o un ruolo che nelle fonti non c'e'?
- dati: un numero, una data, un nome o un luogo e' diverso da quello delle fonti?
- certezza: una negazione e' sparita, oppure un'ipotesi o un'accusa e' diventata un fatto certo?
- riempitivo: c'e' una frase che non aggiunge un fatto (ripete cose gia' dette, commenta le fonti o i media, tira conclusioni) o che non sta in nessuna fonte? Controlla frase per frase.
- due_fatti: il riassunto racconta anche un secondo fatto, diverso da quello del titolo? (il contesto o le conseguenze dello stesso fatto NON contano)"""

ITALIANO = """Sei il correttore di bozze di un giornale italiano. Leggi il POST e rispondi alle domande.
Per ogni domanda scrivi prima 'nota' (cita le parole sbagliate, se ci sono) e poi 'errore' (true solo se l'errore c'e' davvero; lo stile non conta).
- grammatica: c'e' un errore di grammatica, per esempio un accordo sbagliato di genere o di singolare/plurale?
- lessico: c'e' una parola usata col significato sbagliato o un calco che un giornale italiano non scriverebbe mai?
- comprensione: c'e' una frase incompleta o senza senso?"""

_DOMANDA = _oggetto(nota=S, errore={"type": "boolean"})
_SCHEMA_FATTI = _oggetto(ruoli=_DOMANDA, inventato=_DOMANDA, dati=_DOMANDA, certezza=_DOMANDA, riempitivo=_DOMANDA, due_fatti=_DOMANDA)
_SCHEMA_ITALIANO = _oggetto(grammatica=_DOMANDA, lessico=_DOMANDA, comprensione=_DOMANDA)

# Sbagli gia' visti: si fermano senza chiedere al modello
IMPROPRIE = (
    (r"(governo|esecutivo)[^.]{0,40}\b(e'|è|stato|viene|venne) elett|\belett[oa] (un|il) (nuovo )?(governo|esecutivo)", "un governo non viene eletto: ottiene la fiducia"),
    (r"confermat[oa] (il decesso|i decessi)", "non si 'conferma il decesso': scrivi quante sono le vittime e chi lo dice"),
    (r"\bserv(ire|irà|e|irebbe) [^.]{0,30}\b(anni|mesi) (di )?(prigione|carcere)", "una pena si sconta, non si 'serve'"),
    (r"\binclusi le\b|\binclusi la\b|\bincluse il\b", "accordo sbagliato (incluse le / inclusa la)"),
    (r"non (sono|è|e') (ancora )?(stat[oaie] )?(forniti|fornite|rilasciati|resi noti|rese note|comunicati|comunicate|disponibili|not[ie])\b"
     r"|non (ci sono|si hanno|si conoscono)[^.]{0,30}(dettagli|informazioni)|(notizia|situazione) (è )?in (continuo )?aggiornamento"
     r"|(è stato|è stata) riportat[oa] nel contesto", "frase vuota che non dice nulla: toglila"),
    (r"\ble fonti (indicano|riportano|confermano|riferiscono|concordano)|testimonianze dei media|fonti giornalistiche|i dati provengono|(diverse|varie) fonti|cifre riportate|hanno fornito i dati|agenzie (di stampa )?(ANSA|Sky|TGCom)|secondo (i|quanto riportato dai) media\b|ha gestito l'emergenza",
     "frase riempitiva sulle fonti o sui media: toglila"),
    (r"(inizialmente|in un primo momento)[^.]{0,60}\d|\d[^.]{0,40}(inizialmente|in un primo momento)|per poi salire|prime stime",
     "non raccontare il bilancio superato: scrivi solo il dato piu' aggiornato"),
)


NOMI = """Leggi il POST ed elenca le persone, i gruppi armati, i partiti e le sigle poco note che vi compaiono.
Non elencare Stati, citta', regioni, grandi testate o istituzioni notissime (Ue, Onu, Nato, Fbi).
Per ognuno scrivi 'nome' e 'ruolo': la descrizione che il POST stesso da' di quella persona o gruppo (per esempio "primo ministro", "scrittore", "gruppo armato"), oppure stringa vuota se il POST non la da'. Non inventare e non usare ruoli che nel POST non ci sono."""
_SCHEMA_NOMI = _oggetto(persone={"type": "array", "items": _oggetto(nome=S, ruolo=S)})
RUOLI = (r"\b(premier|ministr\w*|president\w*|leader|general\w*|scrittor\w*|giudic\w*|senator\w*|deputat\w*|cancellier\w*|re|regina|papa|ambasciator\w*|portavoce|"
         r"sindac\w*|governator\w*|comandant\w*|capo|segretari\w*|ex|candidat\w*|attivist\w*|imputat\w*|aggressor\w*|sospettat\w*|gruppo|movimento|partito|"
         r"miliziani|milizia|organizzazione|azienda|societ\w*|banca|colosso|ceo|direttor\w*|ufficial\w*|militar\w*|soldat\w*|vittima|giornalist\w*|medic\w*|"
         r"dottor\w*|professor\w*|arcivescov\w*|cardinal\w*|vescov\w*|principe|re|imprenditor\w*|miliardari\w*|attor\w*|cantant\w*|calciator\w*|allenator\w*)\b")
NOTI = {"trump", "putin", "zelensky", "zelenskyy", "zelensky", "netanyahu", "macron", "meloni", "mattarella", "biden", "xi", "erdogan", "papa", "hamas",
        "hezbollah", "nato", "onu", "ue", "fbi", "cia", "kremlino", "von", "leyen", "merz", "starmer", "schlein", "salvini", "tajani", "crosetto", "orban"}


def nomi_senza_ruolo(titolo, riassunto):
    """Il modello elenca persone e ruoli; il codice verifica che il ruolo sia davvero scritto nel post."""
    post = (titolo + " " + riassunto).lower()
    errori = []
    for x in _chiedi(NOMI, f"POST\nTitolo: {titolo}\nRiassunto: {riassunto}", _SCHEMA_NOMI, 0.0)["persone"]:
        nome = x["nome"].strip()
        if not nome or nome.lower() in post.replace(".", "") and False:
            continue
        parti = {w for w in re.findall(r"\w+", nome.lower())}
        if parti & NOTI:
            continue
        vicino = any(re.search(RUOLI, post[max(0, m.start() - 45):m.end() + 45]) for m in re.finditer(re.escape(nome.lower()), post)) or \
            any(re.search(RUOLI, post[max(0, m.start() - 45):m.end() + 45]) for w in re.findall(r"\w{4,}", nome.lower()) for m in re.finditer(w, post))
        ruolo_ok = vicino or (bool(x["ruolo"].strip()) and any(len(w) >= 4 and w in post for w in re.findall(r"\w+", x["ruolo"].lower())))
        if not ruolo_ok:
            errori.append(f"{nome}: nel post non si dice chi e' (scrivi il ruolo, per esempio «il premier {nome}»)")
    return errori


def rileggi(fonti, titolo, riassunto):
    post = f"POST\nTitolo: {titolo}\nRiassunto: {riassunto}"
    errori = [msg for rx, msg in IMPROPRIE if re.search(rx, titolo + ". " + riassunto, re.I)]
    origine = " ".join(f["titolo"] + " " + f["riassunto"] for f in fonti)
    scritto = titolo + ". " + riassunto
    if re.search(r"fiducia|confidence", origine, re.I) and re.search(r"\belett[oaie]\b", scritto, re.I):
        errori.append("non scrivere 'eletto': scrivi che ha ottenuto la fiducia del Parlamento (per esempio «X ottiene la fiducia della Knesset e diventa premier»)")
    for sistema, utente, schema in ((FATTI, testo_fonti(fonti) + "\n\n" + post, _SCHEMA_FATTI), (ITALIANO, post, _SCHEMA_ITALIANO)):
        ris = _chiedi(sistema, utente, schema, 0.0)
        errori += [f"{k}: {v['nota']}" for k, v in ris.items() if v["errore"] and v["nota"].strip()]
    return errori + nomi_senza_ruolo(titolo, riassunto)


def eufonica(t):
    """"e esplosione" -> "ed esplosione"."""
    return re.sub(r"\b([Ee]) (?!ed\b)(?=[eèéEÈÉ]\w|è\b)", r"\1d ", t)


COERENZA = """Ricevi un POST e un elenco di NOTIZIE con data e ora. Alcune parlano dello stesso fatto del post, altre no: ignora quelle che parlano d'altro.
Confronta i dati delle notizie sullo stesso fatto e compila:
- nota: quali numeri o episodi diversi compaiono (vittime, feriti, cifre, mezzi colpiti, luoghi) e quale dato e' il piu' recente
- due_versioni: true se il POST stesso riporta due cifre diverse per la stessa cosa (per esempio "per la polizia i morti sono 12, per altri 40"): un post cosi' non va pubblicato
- errore: true se il post usa un numero superato o non confermato, se attribuisce a un solo episodio il totale di piu' episodi (o il contrario), o se tace un episodio che cambia il bilancio
- chiaro: false se le notizie si contraddicono e non si capisce quale sia il dato piu' aggiornato e confermato. Esempio: nella stessa ora una fonte dice 12 morti e un'altra 40, senza aggiornamenti successivi: chiaro = false
Se tutte le notizie sullo stesso fatto concordano col post: due_versioni false, errore false, chiaro true."""
_SCHEMA_COERENZA = _oggetto(nota=S, due_versioni={"type": "boolean"}, errore={"type": "boolean"}, chiaro={"type": "boolean"})


class DatiNonChiari(Exception):
    pass


def coerenza(correlate, titolo, riassunto):
    r = _chiedi(COERENZA, "NOTIZIE\n" + testo_fonti(correlate) + f"\n\nPOST\nTitolo: {titolo}\nRiassunto: {riassunto}", _SCHEMA_COERENZA, 0.0)
    if not r["chiaro"] or r.get("due_versioni"):
        raise DatiNonChiari("dati discordanti e non chiari: " + r["nota"])
    return ["dati da correggere: " + r["nota"]] if r["errore"] else []


def manca_quando(giorno_fatto, riassunto, fonti):
    """Se il fatto e' di un giorno precedente e le fonti dicono quale, il post deve dirlo."""
    if not giorno_fatto or not (giorni_scritti(giorno_fatto) & giorni_permessi(fonti)) or giorni_scritti(riassunto):
        return []
    return [f"il fatto non e' di oggi: scrivi nel riassunto quando e' successo ({giorno_fatto})"]


def misura(fonti):
    """Quanto scrivere: chiedere 70 parole a fonti di 30 fa inventare riempitivi."""
    n = sum(len(f["riassunto"].split()) for f in fonti)
    frasi, parole = ("2 frasi", "25-40") if n < 60 else ("2 o 3 frasi", "35-55") if n < 120 else ("3 o 4 frasi", "60-80")
    return f"LUNGHEZZA del riassunto per queste fonti: {frasi}, {parole} parole. Se hai finito i fatti, fermati."


def redigi(fonti, correlate=None, giorno_fatto=None):
    """fonti: lista di {fonte, titolo, riassunto, data}. correlate: tutte le notizie sullo stesso tema, per confrontare i dati.
    giorno_fatto: testo del giorno se il fatto non e' di oggi. Ritorna {titolo, riassunto, pubblicabile, errori, tentativi}."""
    base = testo_fonti(fonti, per_scrivere=True) + "\n\n" + misura(fonti)
    if giorno_fatto and giorni_scritti(giorno_fatto) & giorni_permessi(fonti):
        base += f"\n\nATTENZIONE: il fatto non e' di oggi ma di {giorno_fatto}: scrivi nel riassunto quando e' successo."
    richiesta = base
    for t in range(1, TENTATIVI + 1):
        p = _chiedi(SCRITTURA, richiesta, _SCHEMA_POST, 0.1 if t == 1 else 0.3)
        c = _chiedi(CORRETTORE, f"Titolo: {p['titolo']}\nRiassunto: {p['riassunto']}", _oggetto(titolo=S, riassunto=S), 0.0)
        titolo, riassunto = eufonica(c["titolo"].strip().rstrip(".")), eufonica(c["riassunto"].strip())
        errori = controlli_automatici(fonti, titolo, riassunto) + manca_quando(giorno_fatto, riassunto, fonti)
        errori = errori or rileggi(fonti, titolo, riassunto) or coerenza(correlate or fonti, titolo, riassunto)
        if not errori:
            break
        richiesta = (base + f"\n\nLa tua versione precedente era:\nTitolo: {titolo}\nRiassunto: {riassunto}\n"
                     "Un revisore ha trovato questi problemi, correggili:\n- " + "\n- ".join(errori[:6]))
    return {"titolo": titolo, "riassunto": riassunto, "paesi": p.get("paesi", []), "pubblicabile": not errori, "errori": errori, "tentativi": t}


# ------------------------------------------------------------------ post
def nome_testata(nome):
    return re.sub(r"\s+(Top news|Mondo|Esteri|Estero|italiano|World|International|Ausland|Politica|Economia|Cronaca)$", "", nome).strip()


CATEGORIE = {"geopolitica": "🌍 GEOPOLITICA", "politica": "🏛️ POLITICA", "economia": "💶 ECONOMIA E FINANZA",
             "grande_fatto": "⚠️ CRONACA", "salute": "🩺 SALUTE", "scienza_tech": "🔬 SCIENZA E TECH"}
# bandiera solo se il Paese e' davvero nominato nel testo: codice -> inizio delle parole che lo indicano
PAESI = {"IT": "italia|roma\\b|italian", "US": "stati uniti|usa\\b|americ|washington|trump", "RU": "russ|mosca|putin|cremlino",
         "UA": "ucrain|kiev|zelensk", "IL": "israel|netanyahu|gerusalemme", "PS": "palestin|gaza|cisgiordania|hamas", "IR": "iran|teheran",
         "CN": "cina\\b|cines|pechino", "FR": "franci|frances|parigi|macron", "DE": "german|tedesc|berlino", "GB": "regno unito|britannic|londra",
         "ES": "spagn|madrid|catalan|barcellona", "PT": "portog|lisbona", "BE": "belgio|belga|belgi", "NL": "olanda|olandes|paesi bassi",
         "CH": "svizzer", "AT": "austria", "PL": "polon|polacc|varsavia", "HU": "ungher|budapest", "RO": "romen|bucarest", "RS": "serbi|belgrado",
         "GR": "greci|greco\\b|atene", "TR": "turch|turco\\b|ankara|erdogan", "SE": "svezia|svedes", "NO": "norveg", "FI": "finland|finlandes",
         "DK": "danimarca|danes", "IE": "irland", "CZ": "repubblica ceca|ceco\\b|praga", "SK": "slovacc", "SI": "sloven", "HR": "croaz|croat",
         "BA": "bosni", "AL": "alban", "BG": "bulgar", "LT": "lituan", "LV": "letton", "EE": "estoni", "BY": "bieloruss", "MD": "moldav",
         "GE": "georgia\\b|georgian", "AM": "armeni", "AZ": "azerbaig|azer", "LB": "liban|beirut", "SY": "siria|damasco", "IQ": "iraq|iracheno|baghdad",
         "JO": "giordania\\b|giordano\\b", "SA": "saudi", "YE": "yemen|houthi", "AE": "emirati|dubai", "QA": "qatar", "EG": "egitt|egizian|il cairo",
         "LY": "libia|libic", "TN": "tunisi", "DZ": "algeri", "MA": "marocc", "SD": "sudan", "ET": "etiopi", "SO": "somali", "NG": "nigeri",
         "ZA": "sudafric", "CD": "congo", "ML": "mali\\b|maliano", "NE": "niger\\b", "AF": "afghan|kabul", "PK": "pakistan", "IN": "india\\b|indian",
         "BD": "bangladesh", "MM": "myanmar|birman", "TH": "thailand|tailand", "VN": "vietnam", "PH": "filippin", "ID": "indonesi", "JP": "giappon|tokyo",
         "KR": "corea del sud|sudcorean|seul", "KP": "corea del nord|nordcorean|pyongyang", "TW": "taiwan", "AU": "australi", "NZ": "nuova zelanda",
         "CA": "canad", "MX": "messic", "CU": "cuba", "VE": "venezuel|caracas", "CO": "colombi", "BR": "brasil", "AR": "argentin", "CL": "cile\\b|cilen",
         "PE": "peru|perù", "HT": "haiti", "PA": "panama", "VA": "vaticano|papa\\b|santa sede"}


def bandiere(codici, testo):
    t, out = testo.lower(), []
    for c in codici or []:
        c = str(c).strip().upper()
        if c in PAESI and c not in out and re.search(r"\b(?:" + PAESI[c] + ")", t):
            out.append(c)
    return "".join("".join(chr(0x1F1E6 + ord(x) - 65) for x in c) for c in out[:2])


def componi_post(titolo, riassunto, fonti, breaking=False, categoria=None, paesi=None):
    """HTML per Telegram (parse_mode=HTML). fonti: lista di (testata, link) usate per scrivere il post:
    il nome e' cliccabile, l'indirizzo non si vede."""
    e = lambda t: html.escape(t, quote=False)
    visti = {}
    for nome, link in fonti:
        visti.setdefault(nome_testata(nome), link)
    elenco = " · ".join(f'<a href="{html.escape(link)}">{e(nome)}</a>' for nome, link in visti.items())
    etichetta = " ".join(x for x in (CATEGORIE.get(categoria, ""), bandiere(paesi, titolo + " " + riassunto)) if x)
    testa = " · ".join(x for x in ("🔥 ULTIM'ORA" if breaking else "", etichetta) if x)
    righe = ([testa, ""] if testa else []) + [f"<b>{e(titolo)}</b>", "", e(riassunto), "", "📰 " + elenco, "",
             "Hai trovato interessante questa notizia?", "👍 Sì · 👎 No"]
    if breaking:
        righe += ["", "⚠️ Notizia appena uscita: in aggiornamento, c'è una piccola possibilità che sia imprecisa o falsa."]
    return "\n".join(righe)


def accettabile(fascia, n_indipendenti):
    """Notizie normali: ottime e buone sempre; mediocri solo se riprese da almeno 2 testate."""
    return fascia in ("ottima", "buona") or (fascia == "mediocre" and n_indipendenti >= 2)


# ------------------------------------------------------------------ argomento
ARGOMENTO = """Classifica questa notizia in UNA categoria:
- geopolitica: guerre, diplomazia, rapporti tra Stati, sanzioni, terrorismo, sicurezza internazionale
- politica: governi, elezioni, parlamenti, leggi, partiti, istituzioni (Italia o estero)
- economia: mercati, imprese, lavoro, prezzi, banche, criptovalute, commercio, bilanci pubblici
- grande_fatto: SOLO un disastro, una strage, un incidente con molte vittime o la morte di una figura di primo piano
- salute: notizia rilevante di sanita' o medicina (epidemie, farmaci approvati, sanita' pubblica)
- scienza_tech: scoperta o missione scientifica, tecnologia di grande rilievo
- sport
- spettacolo_gossip: cinema, musica, tv, videogiochi, personaggi famosi
- cronaca_locale: cronaca nera o giudiziaria che riguarda una o poche persone comuni (rissa, accoltellamento, aggressione a scuola, omicidio, incidente, morte di un bambino, arresto), anche se ne parlano molte testate
- offerte_oroscopi: offerte, sconti, oroscopi, lotterie, meteo ordinario, consigli (salute, dieta, investimenti), recensioni di prodotti, previsioni sui prezzi
- altro
Poi compila poche_persone_comuni: true se il fatto e' un reato, un incidente o una morte che riguarda una o poche persone non famose."""
_SCHEMA_ARG = _oggetto(categoria={"type": "string", "enum": ["geopolitica", "politica", "economia", "grande_fatto", "salute", "scienza_tech",
                                                              "sport", "spettacolo_gossip", "cronaca_locale", "offerte_oroscopi", "altro"]},
                       poche_persone_comuni={"type": "boolean"})


DOPPIONE = """Ricevi una NOTIZIA NUOVA e un elenco di titoli GIA' PUBBLICATI. Rispondi doppione = true se la notizia nuova parla dello stesso fatto
di uno dei titoli in elenco, anche detto con altre parole o con numeri aggiornati. Due fatti diversi nello stesso Paese o sulla stessa persona non sono doppioni."""
_SCHEMA_DOPPIONE = _oggetto(doppione={"type": "boolean"})


def gia_raccontata(titolo, riassunto, pubblicati):
    utente = f"NOTIZIA NUOVA\n{titolo}\n{riassunto}\n\nGIA' PUBBLICATI\n- " + "\n- ".join(pubblicati)
    return _chiedi(DOPPIONE, utente, _SCHEMA_DOPPIONE, 0.0)["doppione"]


def argomento(fonti):
    r = _chiedi(ARGOMENTO, testo_fonti(fonti), _SCHEMA_ARG, 0.0)
    if r["categoria"] == "grande_fatto" and r["poche_persone_comuni"]:
        return "cronaca_locale"
    return r["categoria"]

