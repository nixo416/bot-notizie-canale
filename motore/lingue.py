"""Pacchetti lingua per la traduzione locale (modelli Argos Translate, gratuiti, offline dopo il download).
Installazione: bot lingue aggiungi fr de es ...  (scarica <lingua>->en e, se manca, en->it)."""
import json, urllib.request, zipfile, tempfile, shutil, os
from pathlib import Path

from . import util
from .rete import UA

INDICE = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"


def cartella():
    c = util.config()["traduzione"].get("cartella_modelli", "modelli_traduzione")
    return util.BASE / c


def installate():
    d = cartella()
    return sorted(p.name for p in d.iterdir() if (p / "model").exists()) if d.exists() else []


def _get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60)


def scarica_coppia(da, a, p=print):
    dest = cartella() / f"{da}_{a}"
    if (dest / "model").exists():
        p(f"  {da}->{a}: gia' installato")
        return True
    indice = json.load(_get(INDICE))
    pac = [x for x in indice if x["from_code"] == da and x["to_code"] == a]
    if not pac:
        p(f"  {da}->{a}: nessun pacchetto disponibile nell'indice Argos")
        return False
    url = [l for l in pac[-1]["links"] if l.startswith("http")][0]
    p(f"  {da}->{a}: scarico {url}")
    with tempfile.TemporaryDirectory() as tmp:
        zf = Path(tmp) / "pacchetto.zip"
        with _get(url) as r, open(zf, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        with zipfile.ZipFile(zf) as z:
            z.extractall(tmp)
        radice = [p_ for p_ in Path(tmp).iterdir() if p_.is_dir() and (p_ / "model").exists()]
        if not radice:
            p("  pacchetto non valido")
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(radice[0]), str(dest))
        shutil.rmtree(dest / "stanza", ignore_errors=True)  # non serve: risparmia spazio
    p(f"  {da}->{a}: installato")
    return True


def aggiungi(codici, p=print):
    ok = True
    for c in codici:
        if c != "en":
            ok &= scarica_coppia(c, "en", p)
    ok &= scarica_coppia("en", "it", p)
    return ok
