"""Client Telegram (solo libreria standard). Token e canale vengono dai GitHub Secrets e non sono mai scritti nel registro."""
import json, os, re, time, urllib.request, urllib.error

API = "https://api.telegram.org/bot{}/{}"


class ErroreTelegram(Exception):
    pass


def token():
    t = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if re.fullmatch(r"\d+:[A-Za-z0-9_-]{30,}", t):
        return t
    raise ErroreTelegram("segreto TELEGRAM_BOT_TOKEN mancante o non valido")


def _pulisci(testo, t):
    return str(testo).replace(t, "***") if t else str(testo)


def chiama(metodo, dati=None, tentativi=2):
    t = token()
    corpo, tipo = json.dumps(dati or {}).encode(), "application/json"
    for n in range(tentativi):
        req = urllib.request.Request(API.format(t, metodo), corpo, {"Content-Type": tipo, "User-Agent": "bot.notizie-telegram/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                risp = json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                risp = json.loads(e.read())
            except Exception:
                raise ErroreTelegram(f"{metodo}: HTTP {e.code}")
            if e.code == 429 and n + 1 < tentativi:
                time.sleep(min(int(risp.get("parameters", {}).get("retry_after", 5)), 30) + 1)
                continue
        except Exception as e:
            if n + 1 < tentativi:
                time.sleep(3)
                continue
            raise ErroreTelegram(_pulisci(f"{metodo}: rete non raggiungibile ({type(e).__name__})", t))
        if not risp.get("ok"):
            raise ErroreTelegram(_pulisci(f"{metodo}: {risp.get('description', 'errore')}", t))
        return risp["result"]
    raise ErroreTelegram(f"{metodo}: troppi tentativi")


def canale():
    c = os.environ.get("TELEGRAM_CHANNEL", "").strip()
    if not c:
        raise ErroreTelegram("segreto TELEGRAM_CHANNEL mancante")
    return c


def invia(testo, html=True, silenzioso=False):
    """Pubblica un messaggio nel canale. Nessuna anteprima del link (niente foto dei giornali). Ritorna message_id."""
    d = {"chat_id": canale(), "text": testo, "link_preview_options": {"is_disabled": True}, "disable_notification": bool(silenzioso)}
    if html:
        d["parse_mode"] = "HTML"
    return chiama("sendMessage", d)["message_id"]
