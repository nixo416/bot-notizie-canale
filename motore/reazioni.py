"""Conteggi delle reazioni del canale. Li legge SOLO il cloud (un solo lettore di getUpdates): anche a PC acceso e a
pubblicazione spenta. Telegram li tiene 24 ore e manda ogni volta il totale del messaggio. Salvati in stato/reazioni.json."""
from . import telegram as tg, util

FILE = util.DATI / "reazioni.json"


def _chiave(tipo):
    return tipo.get("emoji") or ("⭐" if tipo.get("type") == "paid" else "personalizzata")


def _nostro(chat, canale):
    return canale.lower() in (str(chat.get("id")), "@" + str(chat.get("username", "")).lower())


def applica(dati, aggiornamenti, canale):
    """Inserisce gli aggiornamenti di Telegram nei conteggi. Ritorna quanti messaggi sono cambiati."""
    cambiati = 0
    for u in aggiornamenti:
        dati["offset"] = max(dati["offset"], u["update_id"] + 1)
        m = u.get("message_reaction_count")
        if not m or not _nostro(m.get("chat", {}), canale):
            continue
        k = str(m["message_id"])
        if m["date"] < dati["post"].get(k, {}).get("data", 0):
            continue
        dati["post"][k] = {"data": m["date"], "emoji": {_chiave(r["type"]): r["total_count"] for r in m["reactions"] if r["total_count"]}}
        cambiati += 1
    return cambiati


def leggi():
    dati = util.leggi_json(FILE, {"offset": 0, "post": {}})
    prima, cambiati = dati["offset"], 0
    for _ in range(20):
        nuovi = tg.chiama("getUpdates", {"offset": dati["offset"], "limit": 100, "timeout": 0, "allowed_updates": ["message_reaction_count"]})
        cambiati += applica(dati, nuovi, tg.canale())
        if len(nuovi) < 100:   # chiedere ancora confermerebbe questi prima di averli salvati
            break
    if dati["offset"] != prima:
        util.scrivi_json(FILE, dati)
    util.log(f"reazioni: {cambiati} post aggiornati, {len(dati['post'])} con conteggi")
