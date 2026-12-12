"""Accesso alla rete: User-Agent onesto, robots.txt, pausa per dominio.
Nessun aggiramento: 401/403/410/429 => la fonte viene saltata."""
import gzip, time, threading, urllib.request, urllib.error, urllib.robotparser
from urllib.parse import urlsplit

UA = "bot.notizie/1.0 (lettore RSS; rispetta robots.txt)"
MAX_BYTES = 4_000_000
BLOCCATI = (401, 403, 429)


class Rete:
    def __init__(self, timeout=15, pausa=1.0, robots_cache=None):
        self.robots_cache = robots_cache if robots_cache is not None else {}  # dominio -> {"t": ora, "testo": ...}: evita di rileggere robots.txt ad ogni controllo
        self.timeout = timeout
        self.pausa = pausa
        self._robots = {}
        self._rl = threading.Lock()
        self._dom = {}  # dominio -> (lock, ultimo)
        self._dl = threading.Lock()

    def _grezzo(self, url, timeout, cond=None):
        h = {"User-Agent": UA, "Accept-Encoding": "gzip",
             "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.5, */*;q=0.3"}
        if cond:  # richiesta condizionale: se il feed non e' cambiato il server risponde 304 senza corpo (meno carico per tutti)
            if cond.get("etag"):
                h["If-None-Match"] = cond["etag"]
            if cond.get("lm"):
                h["If-Modified-Since"] = cond["lm"]
        req = urllib.request.Request(url, headers=h)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            corpo = r.read(MAX_BYTES)
            if r.headers.get("Content-Encoding") == "gzip":
                corpo = gzip.decompress(corpo)
            return r.status, corpo, r.geturl(), {"etag": r.headers.get("ETag"), "lm": r.headers.get("Last-Modified")}

    def _pausa(self, dominio):
        with self._dl:
            blocco = self._dom.setdefault(dominio, [threading.Lock(), 0.0])
        with blocco[0]:
            attesa = blocco[1] + self.pausa - time.time()
            if attesa > 0:
                time.sleep(attesa)
            blocco[1] = time.time()

    def robots_ok(self, url):
        """True se consentito. None se robots.txt stesso e' bloccato (=> si salta)."""
        s = urlsplit(url)
        dom = s.scheme + "://" + s.netloc
        with self._rl:
            rp = self._robots.get(dom)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            c = self.robots_cache.get(dom)
            if c and time.time() - c["t"] < 86400:
                if c["testo"] is None:
                    rp = "bloccato"
                else:
                    rp.parse(c["testo"].splitlines())
            else:
                try:
                    self._pausa(s.netloc)
                    st, corpo, _, _h = self._grezzo(dom + "/robots.txt", self.timeout)
                    testo = corpo.decode("utf-8", "replace")
                    rp.parse(testo.splitlines())
                    self.robots_cache[dom] = {"t": time.time(), "testo": testo}
                except urllib.error.HTTPError as e:
                    if e.code in BLOCCATI:
                        rp = "bloccato"
                        self.robots_cache[dom] = {"t": time.time(), "testo": None}
                    else:  # 404 ecc.: nessun robots => consentito
                        rp.parse([])
                        self.robots_cache[dom] = {"t": time.time(), "testo": ""}
                except Exception:
                    rp.parse([])
            with self._rl:
                self._robots[dom] = rp
        if rp == "bloccato":
            return None
        return rp.can_fetch("bot.notizie", url) and rp.can_fetch("*", url)

    def scarica(self, url, cond=None):
        """Ritorna dict: stato (ok|robots|bloccata|morta|errore), http, corpo, secondi, url_finale."""
        t = time.time()
        r = {"stato": "errore", "http": None, "corpo": b"", "secondi": 0, "url_finale": url}
        try:
            ok = self.robots_ok(url)
            if ok is None:
                r.update(stato="bloccata", http=403, errore="robots.txt bloccato")
                return r
            if not ok:
                r.update(stato="robots", errore="vietato da robots.txt")
                return r
            self._pausa(urlsplit(url).netloc)
            t = time.time()
            st, corpo, fin, hdr = self._grezzo(url, self.timeout, cond)
            r.update(stato="ok", http=st, corpo=corpo, url_finale=fin, cond=hdr)
        except urllib.error.HTTPError as e:
            r["http"] = e.code
            if e.code == 304:
                r.update(stato="invariata", errore="")
                r["secondi"] = round(time.time() - t, 2)
                return r
            r["errore"] = f"HTTP {e.code}"
            r["stato"] = "bloccata" if e.code in BLOCCATI else "morta" if e.code in (404, 410) else "errore"
        except Exception as e:
            r["errore"] = type(e).__name__ + ": " + str(e)[:80]
        r["secondi"] = round(time.time() - t, 2)
        return r
