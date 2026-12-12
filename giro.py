"""Avvio: python giro.py [giro|prova|cinque]. Interruttori dalle variabili PUBBLICA (on) e PAUSA_BREAKING (on)."""
import os, sys, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from motore import pubblica, util

if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "giro"
    if modo not in ("giro", "prova", "cinque"):
        sys.exit("uso: python giro.py [giro|prova|cinque]")
    if modo == "giro" and os.environ.get("PUBBLICA") != "on":
        util.log("pubblicazione spenta (variabile PUBBLICA diversa da on): nessuna richiesta")
        sys.exit(0)
    try:
        sys.exit(pubblica.giro(modo, os.environ.get("PAUSA_BREAKING") == "on"))
    except Exception:
        traceback.print_exc()
        sys.exit(1)
