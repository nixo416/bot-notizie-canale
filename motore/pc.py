"""Il PC ha la precedenza. Ogni pochi minuti lascia nel ramo "pc" un segno di vita e l'elenco dei suoi ultimi post:
finche' il segno e' recente il cloud non pubblica; in ogni caso non ripete quello che il PC ha gia' pubblicato."""
import datetime, json, subprocess

from . import util

_ultimo = {}


def leggi():
    """Rilegge il ramo "pc". Se non c'e' o non si legge, resta l'ultima lettura."""
    try:
        opz = dict(cwd=str(util.BASE), capture_output=True, text=True, encoding="utf-8", timeout=60)
        if subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", "pc"], **opz).returncode == 0:
            r = subprocess.run(["git", "show", "FETCH_HEAD:pc.json"], **opz)
            if r.returncode == 0:
                _ultimo.clear()
                _ultimo.update(json.loads(r.stdout))
    except (OSError, ValueError, subprocess.SubprocessError):
        util.log("segno del PC non leggibile")
    return _ultimo


def attivo(minuti, rileggi=True):
    d = leggi() if rileggi else _ultimo
    try:
        eta = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(d["segno"])
    except (KeyError, TypeError, ValueError):
        return False
    return eta < datetime.timedelta(minutes=minuti)


def post():
    return _ultimo.get("post", [])
