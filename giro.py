"""Avvio: python giro.py giro|prova|cinque|esame.
Il giro automatico segue l'interruttore in stato/interruttori.json: pubblica = "on" | "controllo" (parte ma non pubblica) | "off"."""
import os, sys, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from motore import pubblica, util

if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "giro"
    if modo not in ("giro", "prova", "cinque", "esame"):
        sys.exit("uso: python giro.py giro|prova|cinque|esame")
    interruttori = util.leggi_json(util.DATI / "interruttori.json", {})
    if modo == "giro" and interruttori.get("pubblica") != "on":
        if interruttori.get("pubblica") != "controllo":
            util.log("pubblicazione spenta: nessuna richiesta")
            sys.exit(0)
        modo = "controllo"
    try:
        sys.exit(pubblica.giro(modo, bool(interruttori.get("pausa_breaking"))))
    except Exception:
        traceback.print_exc()
        sys.exit(1)
