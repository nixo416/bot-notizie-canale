"""Traduzione locale con i modelli Argos (CTranslate2 + SentencePiece). Nessuna rete, nessuna chiave.
Lingua X -> italiano: X->en->it (l'inglese fa da ponte); per l'inglese solo en->it."""
import os, re
import codecs
import ctranslate2, sentencepiece  # ImportError se non si usa il venv

from . import lingue


class Argos:
    def __init__(self):
        self.base = lingue.cartella()
        self._m = {}

    def ha(self, da, a):
        return (self.base / f"{da}_{a}" / "model").exists()

    def puo(self, lingua):
        if lingua == "it":
            return True
        return self.ha("en", "it") and (lingua == "en" or self.ha(lingua, "en"))

    def _carica(self, da, a):
        k = (da, a)
        if k not in self._m:
            d = self.base / f"{da}_{a}"
            f = d / "sentencepiece.model"
            if f.exists():
                sp = sentencepiece.SentencePieceProcessor(model_file=str(f))
            else:  # pacchetti con BPE classico (es. es->en): serve subword-nmt
                from subword_nmt.apply_bpe import BPE
                sp = BPE(codecs.open(str(d / "bpe.model"), encoding="utf-8"))
            tr = ctranslate2.Translator(str(d / "model"), device="cpu", compute_type="auto",
                                        inter_threads=1, intra_threads=max(2, (os.cpu_count() or 4) - 1))
            self._m[k] = (sp, tr)
        return self._m[k]

    def _passo(self, da, a, testi):
        sp, tr = self._carica(da, a)
        bpe = not hasattr(sp, "encode")
        tok = [sp.process_line(t).split(" ") if bpe else sp.encode(t, out_type=str) for t in testi]
        ris = tr.translate_batch(tok, beam_size=2, max_batch_size=48, batch_type="examples", max_decoding_length=200)
        if bpe:
            return [" ".join(r.hypotheses[0]).replace("@@ ", "").strip() for r in ris]
        return [sp.decode(r.hypotheses[0]).strip() for r in ris]

    def traduci(self, lingua, testi):
        """Lista di testi brevi (una frase ciascuno) -> lista in italiano."""
        if not testi:
            return []
        t = testi
        if lingua != "en":
            t = self._passo(lingua, "en", t)
        return self._passo("en", "it", t)

    def traduci_testo(self, lingua, testo):
        """Testo di piu' frasi: traduce frase per frase."""
        frasi = [f for f in re.split(r"(?<=[.!?])\s+", testo.strip()) if f]
        return " ".join(self.traduci(lingua, frasi))
