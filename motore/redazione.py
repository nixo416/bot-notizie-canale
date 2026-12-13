"""Scrive i post per Telegram e li controlla. Non pubblica niente. Stesso file su PC e cloud (cambia solo il blocco "modello").
Flusso: scrivi -> frasi riempitive tolte -> controlli automatici (numeri, date, copia, lunghezza) -> UN controllo finale del
modello contro le fonti originali -> se serve si corregge una volta -> se l'errore resta, la notizia si scarta.
Un dettaglio secondario non confermato si toglie (la frase), il post esce lo stesso."""
import datetime, html, re

# >>> modello
from . import groq

SCRITTORE = None  # per le prove: forza il modello che scrive


def _chiedi(sistema, utente, schema, temperatura=0.1):
    ruolo = "scrittura" if sistema == SCRITTURA else "argomento" if sistema in (ARGOMENTO, DOPPIONE) else "controllo"
    return groq.chiedi(ruolo, sistema, utente, schema, temperatura, SCRITTORE if ruolo == "scrittura" else None)
# <<< modello


TENTATIVI = 2   # scrittura e una sola correzione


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
14. Niente consigli (di salute, di spesa o di investimento) e niente previsioni sui prezzi.
15. Le FONTI possono essere in lingue diverse. Scrivi in italiano naturale, senza calchi. In particolare: "call/calls" sono telefonate (non incontri);
"business" di un governo dimissionario e' "resta in carica per gli affari correnti" (mai "gestire gli affari"); "current affairs" e' l'attualita';
si "esorta a manifestare" (non "si esortano le proteste"); si "smentisce o ridimensiona una voce" (non "si sminuiscono i piani");
"sono scesi in piazza" (mai "hanno sceso"); un invito, un rifiuto e una partecipazione in video restano distinti.
16. I fatti centrali (chi, che cosa, numeri) devono essere in almeno 2 fonti di testate diverse. Un dettaglio che sta in una sola fonte si lascia fuori.
17. Se un numero e' cambiato nel tempo, usa il piu' recente confermato da almeno 2 testate; se non c'e', non scrivere quel numero.
18. Con il gerundio attento al soggetto: "la polizia ha usato gli idranti, ferendo cinque agenti" dice che la polizia ha ferito i suoi agenti. Scrivi "cinque agenti sono rimasti feriti"."""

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
        lingua = f", lingua {f['lingua']}" if f.get("lingua", "it") != "it" else ""
        riga = f"FONTE {i} ({f['fonte']}{lingua}{nota})\nTitolo: {f['titolo']}\nSommario: {f['riassunto'][:500]}"
        quando = sorted(giorni_permessi([f])) if per_scrivere else []
        if quando:
            riga += "\nGiorni scritti in questa fonte: " + ", ".join(_intero(x) for x in quando)
        blocchi.append(riga)
    return "\n\n".join(blocchi)


def _intero(x):
    return x + "ì" if x in _SETTIMANA[:5] else x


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


# nomi di giorni e mesi nelle altre lingue delle fonti, portati in italiano prima di cercarli
_GIORNI_ALTRI = (("monday|lundi|lunes|montag|segunda-feira", "lunedì"), ("tuesday|mardi|martes|dienstag|terça-feira", "martedì"),
                 ("wednesday|mercredi|miércoles|miercoles|mittwoch|quarta-feira", "mercoledì"), ("thursday|jeudi|jueves|donnerstag|quinta-feira", "giovedì"),
                 ("friday|vendredi|viernes|freitag|sexta-feira", "venerdì"), ("saturday|samedi|sábado|samstag|sonnabend", "sabato"),
                 ("sunday|dimanche|domingo|sonntag", "domenica"), ("yesterday|hier|ayer|gestern|ontem", "ieri"), ("today|tonight|aujourd'hui|hoy|heute|hoje|overnight", "oggi"))
_MESI_ALTRI = ("january|jan|janvier|enero|januar|janeiro", "february|feb|février|febrero|februar|fevereiro", "march|mar|mars|marzo|märz|março",
               "april|apr|avril|abril", "may|mai|mayo|maio", "june|jun|juin|junio|juni|junho", "july|jul|juillet|julio|juli|julho",
               "august|aug|août|agosto", "september|sept|sep|septembre|septiembre|setembro", "october|oct|octobre|octubre|oktober|outubro",
               "november|nov|novembre|noviembre|novembro", "december|dec|décembre|diciembre|dezember|dezembro")


def italianizza(testo):
    t = testo.lower()
    for i, forme in enumerate(_MESI_ALTRI):
        m = _MESI[i]
        t = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th|er|\.|º)?\s+(?:de\s+)?(?:" + forme + r")\b\.?", r"\1 " + m, t)
        if i != 4:   # "may" e' anche un verbo: davanti al numero solo per gli altri mesi
            t = re.sub(r"\b(?:" + forme + r")\b\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", r"\1 " + m, t)
        else:
            t = re.sub(r"\bmay\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\s+(?:people|be|have))", r"\1 " + m, t)
    for forme, it in _GIORNI_ALTRI:
        t = re.sub(r"(?<!\w)(?:" + forme + r")(?!\w)", it, t)
    return t


def giorni_permessi(fonti):
    """Solo cio' che le fonti scrivono; "ieri" e "oggi" si traducono con la data di pubblicazione."""
    ok = set()
    for f in fonti:
        testo = italianizza(f["titolo"] + " " + f["riassunto"])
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


# Frasi che non aggiungono un fatto: si tolgono, il post resta
RIEMPITIVE = re.compile(
    r"non (sono|è|e') (ancora )?(stat[oaie] )?(forniti|fornite|rilasciati|resi noti|rese note|comunicati|comunicate|disponibili|not[ie])\b"
    r"|non (ci sono|si hanno|si conoscono)[^.]{0,30}(dettagli|informazioni)|(notizia|situazione) (è )?in (continuo )?aggiornamento"
    r"|(è stato|è stata) riportat[oa] nel contesto|\ble fonti (indicano|riportano|confermano|riferiscono|concordano)|testimonianze dei media|fonti giornalistiche"
    r"|i dati provengono|(diverse|varie|numerose) (fonti|testate)|testate (nazionali|internazionali)|\b(la|le) (notizia|vicenda|manifestazion\w+|proteste?) (è|e') stat[oa] (documentat|ripres|riportat)"
    r"|cifre riportate|hanno fornito i dati|secondo (i|quanto riportato dai) media\b|hanno (quindi )?espresso posizioni (opposte|diverse|contrastanti)"
    r"|ha (ri)?acceso il dibattito|resta(no)? da (vedere|chiarire) (gli|le|i) (sviluppi|conseguenze)", re.I)

# Errori di italiano e di senso gia' visti: si fermano senza chiedere al modello
IMPROPRIE = (
    (r"(governo|esecutivo)[^.]{0,40}\b(e'|è|stato|viene|venne) elett|\belett[oa] (un|il) (nuovo )?(governo|esecutivo)", "un governo non viene eletto: ottiene la fiducia"),
    (r"confermat[oa] (il decesso|i decessi)", "non si 'conferma il decesso': scrivi quante sono le vittime e chi lo dice"),
    (r"\bserv(ire|irà|e|irebbe) [^.]{0,30}\b(anni|mesi) (di )?(prigione|carcere)", "una pena si sconta, non si 'serve'"),
    (r"\binclusi le\b|\binclusi la\b|\bincluse il\b", "accordo sbagliato (incluse le / inclusa la)"),
    (r"\b(ha|hanno) sces[oaie] in (piazza|strada)", "si dice 'sono scesi in piazza' (ausiliare essere)"),
    (r"\besort\w+ (le |la |alle |alla )?(dimostrazion|protest|manifestazion)", "'esortare le proteste' non e' italiano: 'ha esortato a manifestare'"),
    (r"\bsminu\w+ (i |il |l')?(pian[oi]|progett\w+) (di|d')", "si ridimensionano o smentiscono le VOCI di un piano, non si 'sminuiscono i piani'"),
    (r"\bgesti(re|sce|scono|rà|ranno) (solo |soltanto )?(gli )?affari\b(?! (esteri|interni|europei))", "un governo dimissionario 'resta in carica per gli affari correnti', non 'gestisce gli affari'"),
    (r"polizia[^.]{0,140}\bferendo\b[^.]{0,30}\bagenti", "cosi' la polizia ferisce i suoi agenti: scrivi che gli agenti sono rimasti feriti"),
    (r"(inizialmente|in un primo momento)[^.]{0,60}\d|\d[^.]{0,40}(inizialmente|in un primo momento)|per poi salire|prime stime",
     "non raccontare il bilancio superato: scrivi solo il dato piu' aggiornato"),
)


def frasi(testo):
    return [x for x in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ú«\"'])", testo.strip()) if x]


def togli_riempitive(riassunto):
    f = frasi(riassunto)
    buone = [x for x in f if not RIEMPITIVE.search(x)]
    return " ".join(buone) if buone and len(" ".join(buone)) >= 60 else riassunto


def _cifre(testo):
    """Solo i numeri scritti in cifre: "i due leader" non e' un dato da confermare."""
    senza_date = re.sub(_RE_DATA, " ", testo, flags=re.I)
    return numeri(" ".join(re.findall(r"\d[\d.,  ]*", senza_date)))


def controlli_automatici(fonti, tutte, titolo, riassunto):
    """Errori certi. Ognuno e' (messaggio, frasi del riassunto colpevoli o None se il problema non e' di una frase sola)."""
    errori = []
    f = frasi(riassunto)
    scritto = titolo + " " + riassunto

    def dove(cond):
        if cond(titolo):
            return None
        return [x for x in f if cond(x)] or None

    per_testata = {}
    for v in list(fonti) + list(tutte or []):
        per_testata.setdefault(nome_testata(v.get("fonte", "")), set()).update(numeri(v["titolo"] + " " + v["riassunto"] + " " + v.get("fonte", "")))
    conferme = lambda n: sum(1 for s in per_testata.values() if n in s)
    servono = min(2, len(per_testata))
    for n in sorted(_cifre(scritto)):
        c = conferme(n)
        if c == 0:
            errori.append((f"numero che non e' nelle fonti: {n}", dove(lambda x: n in _cifre(x))))
        elif c < servono:
            errori.append((f"numero scritto da una sola testata, non confermato: {n} (toglilo)", dove(lambda x: n in _cifre(x))))
    permessi = giorni_permessi(fonti)
    for g in sorted(giorni_scritti(scritto) - permessi):
        errori.append((f"giorno o data che le fonti non scrivono (toglilo): {g}", dove(lambda x: g in giorni_scritti(x))))
    for rx, msg in IMPROPRIE:
        if re.search(rx, titolo + ". " + riassunto, re.I):
            errori.append((msg, dove(lambda x: re.search(rx, x, re.I))))
    origine = " ".join(v["titolo"] + " " + v["riassunto"] for v in fonti)
    if re.search(r"fiducia|confidence", origine, re.I) and re.search(r"\belett[oaie]\b", scritto, re.I):
        errori.append(("non scrivere 'eletto': ha ottenuto la fiducia del Parlamento", dove(lambda x: re.search(r"\belett[oaie]\b", x, re.I))))
    o = _parole(origine)
    pezzi = {tuple(o[i:i + 12]) for i in range(len(o) - 11)}
    r = _parole(riassunto)
    if any(tuple(r[i:i + 12]) in pezzi for i in range(len(r) - 11)):
        errori.append(("il riassunto copia una frase della fonte: riscrivila con parole tue", None))
    if len(titolo) > 110:
        errori.append(("titolo troppo lungo", None))
    if len(riassunto) > 650 or len(riassunto.split()) > 90:
        errori.append(("riassunto troppo lungo (massimo 80 parole)", None))
    if len(riassunto) < 60:
        errori.append(("riassunto troppo corto o incompleto", None))
    return errori


def senza_frasi(riassunto, da_togliere):
    """Il riassunto senza quelle frasi, oppure None se non resterebbe abbastanza."""
    resto = " ".join(x for x in frasi(riassunto) if x not in da_togliere)
    return resto if len(resto) >= 60 else None


# ------------------------------------------------------------------ controllo finale
CONTROLLO = """Sei il verificatore finale di una notizia. Confronta il POST italiano con le FONTI originali (anche in altre lingue) e con le ALTRE NOTIZIE sullo stesso fatto.
Per ogni domanda scrivi prima 'nota' (una frase che confronta fonti e post) e poi 'errore' (true SOLO se l'errore c'e' davvero; riassumere, omettere o usare sinonimi va bene).
- chi: chi compie l'azione e chi la subisce sono scambiati, o il fatto e' attribuito alla persona sbagliata? Attento ai gerundi ("la polizia ..., ferendo cinque agenti").
- invito: chi ha invitato, accettato, rifiutato o partecipa (di persona o in video) e' diverso da quello delle fonti?
- contatto: una telefonata e' diventata un incontro, o viceversa?
- certezza: un condizionale, un'ipotesi, una voce, un piano o un'accusa e' diventato un fatto, o una negazione e' sparita, o un incontro o un fatto annunciato per il futuro ("domani") e' presentato come gia' avvenuto o in corso?
- numeri: un numero, una data, un nome o un luogo del post e' diverso dalle fonti o le fonti non lo scrivono proprio (per esempio un Paese o una citta' aggiunti), oppure e' un dato SUPERATO (le notizie piu' recenti di almeno 2 testate ne danno un altro)?
- centrale: il fatto centrale (chi ha fatto cosa) e' confermato da meno di due testate diverse?
- italiano: c'e' un errore di grammatica o di ausiliare, un calco, una parola col significato sbagliato o una frase che un giornale italiano non scriverebbe?
- nomi: c'e' una persona poco nota o un gruppo nominato senza che il post dica chi e' (ruolo)?
Poi compila:
- frasi_da_togliere: i NUMERI delle frasi del riassunto che contengono un dettaglio secondario presente in una sola testata, oppure che non aggiungono un fatto (commenti, conclusioni, ripetizioni). Se l'errore e' solo in quel dettaglio, indica la frase qui e non segnare errore.
- non_chiaro: true se il numero delle vittime (o la cifra che e' il cuore della notizia) e' diverso tra le fonti e non si capisce quale sia il piu' recente e confermato, ANCHE se il post evita di scriverlo (per esempio nella stessa ora una fonte dice 12 morti e un'altra 40); oppure il post riporta due cifre diverse per la stessa cosa. I numeri secondari non contano, e un bilancio che sale con il passare delle ore e' chiaro: vale il piu' recente."""
_D = _oggetto(nota=S, errore={"type": "boolean"})
_SCHEMA_CONTROLLO = _oggetto(chi=_D, invito=_D, contatto=_D, certezza=_D, numeri=_D, centrale=_D, italiano=_D, nomi=_D,
                             frasi_da_togliere={"type": "array", "items": {"type": "integer"}}, non_chiaro={"type": "boolean"})


class DatiNonChiari(Exception):
    pass


def _altre(fonti, correlate):
    """Le altre notizie sullo stesso fatto, in breve e dalla piu' recente: servono per i numeri superati."""
    viste = {f["titolo"] for f in fonti}
    adesso = datetime.datetime.now().astimezone()
    righe = []
    for f in correlate or []:
        if f["titolo"] in viste:
            continue
        ore = f", {max(0, int((adesso - f['data'].astimezone()).total_seconds() // 3600))} ore fa" if f.get("data") else ""
        righe.append(f"- {f['fonte']}{ore}: {f['titolo']} {f['riassunto'][:140]}")
    return "\n".join(righe[:8])


def controllo_finale(fonti, correlate, titolo, riassunto):
    """Ritorna (errori, frasi da togliere)."""
    numerate = "\n".join(f"{i}. {x}" for i, x in enumerate(frasi(riassunto), 1))
    altre = _altre(fonti, correlate)
    utente = testo_fonti(fonti) + (f"\n\nALTRE NOTIZIE\n{altre}" if altre else "") + f"\n\nPOST\nTitolo: {titolo}\nRiassunto, frase per frase:\n{numerate}"
    r = _chiedi(CONTROLLO, utente, _SCHEMA_CONTROLLO, 0.0)
    if r["non_chiaro"]:
        raise DatiNonChiari("dati discordanti e non chiari: " + r["numeri"]["nota"])
    f = frasi(riassunto)
    togli = [f[i - 1] for i in r["frasi_da_togliere"] if 0 < i <= len(f)]
    errori = [f"{k}: {v['nota']}" for k, v in r.items() if isinstance(v, dict) and v["errore"] and v["nota"].strip()]
    return errori, togli


def manca_quando(giorno_fatto, riassunto, fonti):
    """Se il fatto e' di un giorno precedente e le fonti dicono quale, il post deve dirlo."""
    if not giorno_fatto or not (giorni_scritti(giorno_fatto) & giorni_permessi(fonti)) or giorni_scritti(riassunto):
        return []
    return [f"il fatto non e' di oggi: scrivi nel riassunto quando e' successo ({giorno_fatto})"]


def misura(fonti):
    """Quanto scrivere: chiedere 70 parole a fonti di 30 fa inventare riempitivi."""
    n = sum(len(f["riassunto"].split()) for f in fonti)
    n_frasi, parole = ("2 frasi", "25-40") if n < 60 else ("2 o 3 frasi", "35-55") if n < 120 else ("3 o 4 frasi", "60-80")
    return f"LUNGHEZZA del riassunto per queste fonti: {n_frasi}, {parole} parole. Se hai finito i fatti, fermati."


def verifica(fonti, correlate, titolo, riassunto, giorno_fatto=None, ultimo=False):
    """Controlla un post gia' scritto. Ritorna (titolo, riassunto ripulito, errori).
    ultimo: seconda e ultima volta, le frasi con errori certi si tolgono invece di scartare il post."""
    riassunto = togli_riempitive(riassunto)
    auto = controlli_automatici(fonti, correlate, titolo, riassunto)
    if auto and ultimo and all(dove for _, dove in auto):
        resto = senza_frasi(riassunto, [x for _, dove in auto for x in dove])
        if resto:
            riassunto, auto = resto, controlli_automatici(fonti, correlate, titolo, resto)
    errori = [m for m, _ in auto] + manca_quando(giorno_fatto, riassunto, fonti)
    if errori:
        return titolo, riassunto, errori
    errori, togli = controllo_finale(fonti, correlate, titolo, riassunto)
    if togli:
        resto = senza_frasi(riassunto, togli)
        if resto:
            riassunto = resto
        elif not errori:
            errori = ["il riassunto e' fatto di dettagli non confermati: riscrivilo solo con i fatti presenti in almeno 2 testate"]
    return titolo, riassunto, errori


def redigi(fonti, correlate=None, giorno_fatto=None):
    """fonti: lista di {fonte, titolo, riassunto, data, lingua}. correlate: le altre notizie sullo stesso tema.
    giorno_fatto: testo del giorno se il fatto non e' di oggi. Ritorna {titolo, riassunto, pubblicabile, errori, tentativi}."""
    base = testo_fonti(fonti, per_scrivere=True) + "\n\n" + misura(fonti)
    if giorno_fatto and giorni_scritti(giorno_fatto) & giorni_permessi(fonti):
        base += f"\n\nATTENZIONE: il fatto non e' di oggi ma di {giorno_fatto}: scrivi nel riassunto quando e' successo."
    richiesta = base
    for t in range(1, TENTATIVI + 1):
        p = _chiedi(SCRITTURA, richiesta, _SCHEMA_POST, 0.1 if t == 1 else 0.3)
        titolo, riassunto, errori = verifica(fonti, correlate, eufonica(p["titolo"].strip().rstrip(".")), eufonica(p["riassunto"].strip()),
                                             giorno_fatto, t == TENTATIVI)
        if not errori:
            break
        richiesta = (base + f"\n\nLa tua versione precedente era:\nTitolo: {titolo}\nRiassunto: {riassunto}\n"
                     "Un revisore ha trovato questi problemi, correggili:\n- " + "\n- ".join(errori[:6]))
    return {"titolo": titolo, "riassunto": riassunto, "paesi": p.get("paesi", []), "pubblicabile": not errori, "errori": errori, "tentativi": t}


def eufonica(t):
    """"e esplosione" -> "ed esplosione"."""
    return re.sub(r"\b([Ee]) (?!ed\b)(?=[eèéEÈÉ]\w|è\b)", r"\1d ", t)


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

