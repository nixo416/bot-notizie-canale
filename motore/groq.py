"""Chiamate al modello su Groq (piano gratuito). La chiave si legge solo da GROQ_API_KEY e non viene mai stampata.
Si rispettano i limiti: pausa tra le richieste, conteggio giornaliero per modello, retry-after sui 429."""
import json, os, time, urllib.request, urllib.error

from . import util

URL = "https://api.groq.com/openai/v1/chat/completions"
UA = "bot.notizie/1.0"
conteggio = {}  # {"giorno": "...", "<modello>": n}: salvato nello stato dal giro
token_usati = {}
_ultima = {}


class ModelloNonDisponibile(Exception):
    """Quota finita o servizio che non risponde: non si pubblica e si avvisa."""


class RispostaNonValida(Exception):
    """Il modello non ha dato una risposta utilizzabile per questa notizia: la si scarta."""


def carica(salvato):
    conteggio.clear()
    if salvato.get("giorno") == _giorno():
        conteggio.update(salvato)
    conteggio["giorno"] = _giorno()


def _giorno():
    return time.strftime("%Y-%m-%d", time.gmtime())  # la quota giornaliera di Groq si conta a parte dal fuso di Roma


def consumi():
    """Richieste e token usati in questo giro (le richieste comprendono quelle gia' fatte oggi)."""
    return "consumi Groq: " + "; ".join(f"{m.split('/')[-1]}: {conteggio.get(m, 0)} richieste, {token_usati.get(m, 0)} token" for m in sorted((set(conteggio) | set(token_usati)) - {"giorno"}))


def chiedi(ruolo, sistema, utente, schema, temperatura=0.1, modello=None):
    g = util.config()["groq"]
    modello = modello or g["modelli"][ruolo]
    chiave = os.environ.get("GROQ_API_KEY", "").strip()
    if not chiave:
        raise ModelloNonDisponibile("GROQ_API_KEY mancante")
    if conteggio.get(modello, 0) >= g["richieste_giorno"]:
        raise ModelloNonDisponibile(f"quota giornaliera finita per {modello}")
    corpo = {"model": modello, "temperature": temperatura, "max_completion_tokens": g["max_token_risposta"],
             "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": utente}],
             "response_format": {"type": "json_schema", "json_schema": {"name": "risposta", "strict": True, "schema": schema}}}
    if modello.startswith("openai/gpt-oss"):
        corpo.update(reasoning_effort="low", include_reasoning=False)
    elif modello.startswith("qwen/"):
        corpo["reasoning_effort"] = "none"
    dati = json.dumps(corpo).encode()
    errore = ""
    for tentativo in range(1, 5):
        attesa = _ultima.get(modello, 0) + 60 / g["richieste_minuto"] - time.time()
        if attesa > 0:
            time.sleep(attesa)
        _ultima[modello] = time.time()
        conteggio[modello] = conteggio.get(modello, 0) + 1
        req = urllib.request.Request(URL, dati, {"Content-Type": "application/json", "Authorization": "Bearer " + chiave, "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                risposta = json.loads(r.read())
            token_usati[modello] = token_usati.get(modello, 0) + risposta.get("usage", {}).get("total_tokens", 0)
            scelta = risposta["choices"][0]
            return json.loads(scelta["message"]["content"])
        except urllib.error.HTTPError as e:
            testo = e.read().decode("utf-8", "replace")[:300]
            errore = f"HTTP {e.code}"
            if e.code == 429:
                pausa = float(e.headers.get("retry-after") or 60)
                if pausa > 90 or tentativo == 4:
                    raise ModelloNonDisponibile(f"limite raggiunto per {modello} (riprovare tra {int(pausa)} s)")
                time.sleep(pausa + 1)
            elif e.code == 400 and "json" in testo.lower():
                if tentativo >= 2:
                    raise RispostaNonValida("il modello non ha rispettato il formato")
            elif e.code >= 500:
                time.sleep(5 * tentativo)
            else:
                raise ModelloNonDisponibile(f"Groq rifiuta la richiesta per {modello}: HTTP {e.code} (chiave o modello da controllare)")
        except (ValueError, KeyError, TypeError):
            raise RispostaNonValida("risposta del modello illeggibile")
        except OSError as e:
            errore = type(e).__name__
            time.sleep(5 * tentativo)
    raise ModelloNonDisponibile(f"Groq non risponde ({errore})")
