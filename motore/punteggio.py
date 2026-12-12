"""Punteggio 'viralita'' di un gruppo di notizie sullo stesso fatto, con indipendenza delle fonti."""
import re, datetime

NON_CONTANO = ("statale", "think_tank")  # mostrati a parte, non fanno 'numero di testate'
JUNK = re.compile(r"\b(oroscopo|superenalotto|lotto|10elotto|meteo|previsioni del tempo|offerte|sconti|coupon|quiz|horoscope|crossword|newsletter|podcast)\b", re.I)
RE_NUM = re.compile(r"\d{2,}|\d+[.,]\d+|%|€|\$|£")
RE_PAROLE = re.compile(r"\b(record|primo|prima|first|historic|storico|miliard\w*|billion|milion\w*|million|morti|vittime|killed|dead|died|deaths|president\w*|premier|ministr\w*|papa|pope)\b", re.I)
RE_RECORD = re.compile(r"\b(record|primato|massimo|massimi|highest|high|peak|picco|worst|peggior\w*)\b", re.I)
MACRO = {"sinistra": "sinistra", "centro-sinistra": "sinistra", "centro": "centro", "pubblico": "centro", "cattolico": "centro",
         "centro-destra": "destra", "destra": "destra"}


def _re_lista(parole):
    if not parole:
        return None
    pezzi = []
    for w in parole:
        e = re.escape(w.lower())
        pezzi.append(r"\b" + e + (r"\w*" if len(w) >= 5 else r"\b"))
    return re.compile("|".join(pezzi), re.I)


def trova(rx, testo):
    return {m.group(0).lower() for m in rx.finditer(testo)} if rx else set()


class Valutatore:
    def __init__(self, cfg, nome_fmt):
        self.cfg = cfg
        self.f = cfg["formati"][nome_fmt]
        self.nome = nome_fmt
        self.rx_tema = _re_lista(self.f.get("parole_tema"))
        self.rx_pol = _re_lista(self.f.get("parole_politica"))
        self.rx_neg = _re_lista(self.f.get("parole_negative"))
        self.rx_esc = _re_lista(self.f.get("parole_escluse"))
        self.rx_ctx = _re_lista(self.f.get("contesti_negativi_record"))
        self.blocco = {p: b for b, paesi in cfg.get("blocchi", {}).items() for p in paesi}

    def valuta(self, voci, adesso):
        f = self.f
        contano = [v for v in voci if v["tipo"] not in NON_CONTANO]
        ind = {}
        for v in sorted(contano, key=lambda v: -v["peso"]):
            ind.setdefault(v["gruppo"], v)
        n_ind = len(ind)
        if n_ind < f.get("min_testate_indipendenti", 1):
            return None
        rap = max(voci, key=lambda v: (v["lingua"] == "it", v["tipo"] not in NON_CONTANO, v["peso"]))
        titolo = rap.get("titolo_it") or rap["titolo"]
        testo = titolo + " " + " ".join((v.get("titolo_it") or v["titolo"]) for v in voci[:6])
        if JUNK.search(titolo) or (self.rx_esc and self.rx_esc.search(titolo)):
            return None
        tema = trova(self.rx_tema, testo + " " + rap.get("riassunto", ""))
        if self.nome == "italia_settimana" and f.get("escludi_politica_partitica", True):
            if trova(self.rx_pol, titolo) and not tema - trova(self.rx_pol, titolo):
                return None
        if self.nome == "buone_notizie":
            titoli_g = [(v.get("titolo_it") or v["titolo"]) for v in voci]
            neg = [bool(trova(self.rx_neg, t)) for t in titoli_g]
            if neg[voci.index(rap)] or sum(neg) * 2 >= len(neg):
                return None  # esito negativo
            for t in titoli_g:  # 'record/primo/massimo' in contesto negativo (emissioni record, record di casi...)
                if RE_RECORD.search(t) and trova(self.rx_ctx, t):
                    return None
            if not RE_NUM.search(titolo) and not tema:
                return None  # notizia vaga
        paesi = {v["paese"] for v in ind.values()}
        ult = max(v["data"] for v in voci)
        eta_h = (adesso - ult).total_seconds() / 3600
        fresch = max(0.0, 1 - eta_h / f["finestra_ore"])
        fonti = sum(v["peso"] for v in ind.values()) / n_ind
        num = set(m.lower() for m in RE_NUM.findall(titolo)) | trova(RE_PAROLE, titolo)
        c = {
            "testate": min(n_ind, 10) / 10,
            "paesi": min(len(paesi), 5) / 5,
            "freschezza": fresch,
            "fonti": fonti,
            "numeri": min(1.0, len(num) / 2),
            "tema": min(1.0, len(tema) / 2),
        }
        it_gr = {v["gruppo"] for v in contano if v["paese"] == "IT"}
        c["bonus_italia"] = min(len(it_gr), 3) / 3
        bl = {self.blocco.get(v["paese"], "altro") for v in voci}
        c["bonus_blocchi"] = min(len(bl) - 1, 3) / 3
        orient = {MACRO[v["orientamento"]] for v in voci if v.get("orientamento") in MACRO}
        c["bonus_orientamenti"] = max(0, len(orient) - 1) / 2
        reg = {v["regione"] for v in voci if v.get("regione")}
        c["bonus_regioni"] = min(len(reg), 4) / 4
        cl = set()
        for v in contano:
            if v["tipo"] == "agenzia": cl.add("agenzia")
            elif v.get("mezzo") == "tv": cl.add("tv")
            elif v["tipo"] == "regionale": cl.add("regionale")
            else: cl.add("quotidiano")
        c["bonus_tipi"] = max(0, len(cl) - 1) / 3
        pesi = f["pesi"]
        tot = sum(pesi.values()) or 1
        punti = round(100 * sum(pesi.get(k, 0) * c.get(k, 0) for k in pesi) / tot, 1)
        motivo = [f"coperta da {n_ind} testat{'a' if n_ind == 1 else 'e'} indipendent{'e' if n_ind == 1 else 'i'}"
                  + (f" in {len(paesi)} paesi" if len(paesi) > 1 else "")]
        if num:
            motivo.append("cifre/record nel titolo (" + ", ".join(sorted(num)[:3]) + ")")
        if self.nome == "ultime_24h":
            if it_gr: motivo.append(f"ripresa anche da {len(it_gr)} fonti italiane")
            if len(bl) > 1: motivo.append("blocchi diversi: " + ", ".join(sorted(bl)))
        if self.nome == "italia_settimana":
            if len(orient) > 1: motivo.append("linee editoriali diverse")
            if len(reg) > 1: motivo.append(f"anche da {len(reg)} regioni")
        if tema and self.nome != "buone_notizie":
            motivo.append("tema forte")
        if self.nome == "buone_notizie" and (num or tema):
            motivo.append("risultato concreto")
        return {"punteggio": punti, "motivo": ", ".join(motivo), "n_indipendenti": n_ind, "n_paesi": len(paesi),
                "componenti": {k: round(v, 2) for k, v in c.items()}, "rappresentante": voci.index(rap)}
