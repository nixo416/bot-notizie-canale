"""Funzioni di base: percorsi, JSON atomico, registro a schermo, configurazione."""
import json, os, datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATI = Path(os.environ.get("STATO_DIR") or BASE / "stato")    # storico (ramo "stato" del repository)
CACHE = Path(os.environ.get("CACHE_DIR") or BASE / "cache")   # notizie delle ultime ore (cache di Actions, non pubblicata)
CONFIG = BASE / "config.json"


def leggi_json(p, default=None):
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def scrivi_json(p, dati):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def config():
    return leggi_json(CONFIG, {})


def ora():
    return datetime.datetime.now().astimezone()


def oggi():
    return ora().strftime("%Y-%m-%d")


def log(msg):
    """Il registro di Actions e' pubblico: non passare mai chiavi o segreti."""
    print(f"{ora().strftime('%H:%M:%S')} {msg}", flush=True)
