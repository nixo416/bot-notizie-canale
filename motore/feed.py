"""Lettura di feed RSS/Atom/RDF: titolo, data, link, breve riassunto."""
import re, html, datetime
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

MESI_IT = {"gen": "Jan", "feb": "Feb", "mar": "Mar", "apr": "Apr", "mag": "May", "giu": "Jun",
           "lug": "Jul", "ago": "Aug", "set": "Sep", "ott": "Oct", "nov": "Nov", "dic": "Dec"}
GIORNI_IT = {"lun": "Mon", "mar": "Tue", "mer": "Wed", "gio": "Thu", "ven": "Fri", "sab": "Sat", "dom": "Sun"}
_tag = re.compile(r"<[^>]+>")
_sp = re.compile(r"\s+")
_ctl = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def pulisci(t, n=None):
    t = html.unescape(_tag.sub(" ", t or ""))
    t = _sp.sub(" ", t).strip()
    if n and len(t) > n:
        t = t[:n].rsplit(" ", 1)[0] + "…"
    return t


def _data(s):
    if not s:
        return None
    s = s.strip()
    d = None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        pass
    if d is None:
        try:
            d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            m = re.match(r"(?:(\w{3}),\s*)?(\d{1,2})\s+(\w{3})\s+(\d{4})\s+(\d\d:\d\d(?::\d\d)?)\s*(\w+|[+-]\d{4})?", s)
            if m:
                g, dd, mm, yy, hh, tz = m.groups()
                mm = MESI_IT.get(mm.lower(), mm)
                try:
                    d = datetime.datetime.strptime(f"{dd} {mm} {yy} {hh}", "%d %b %Y %H:%M:%S" if hh.count(":") == 2 else "%d %b %Y %H:%M")
                    d = d.replace(tzinfo=datetime.timezone.utc)
                except Exception:
                    d = None
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d.astimezone(datetime.timezone.utc)


def _loc(e):
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def leggi_feed(corpo):
    """Ritorna lista di dict {titolo, link, data(datetime utc), riassunto}. Solleva ValueError se non e' un feed."""
    if b"<!ENTITY" in corpo[:5000].upper() or b"<!ENTITY" in corpo[:5000]:
        raise ValueError("entita' XML non ammesse")
    try:
        radice = ET.fromstring(corpo)
    except ET.ParseError:
        try:
            radice = ET.fromstring(_ctl.sub("", corpo.decode("utf-8", "replace")).encode("utf-8"))
        except ET.ParseError as e:
            raise ValueError("XML non valido")
    voci = [e for e in radice.iter() if _loc(e) in ("item", "entry")]
    if not voci:
        raise ValueError("nessuna voce")
    out = []
    for v in voci:
        c = {}
        for f in v:
            n = _loc(f)
            if n == "link":
                if f.get("href"):
                    if f.get("rel", "alternate") == "alternate" or "link" not in c:
                        c["link"] = f.get("href")
                elif f.text and f.text.strip():
                    c["link"] = f.text.strip()
            elif n in ("title", "description", "summary", "encoded", "content") and n not in c:
                c[n] = f.text or ""
            elif n in ("pubDate", "date", "published", "updated", "issued") and n not in c:
                c[n] = f.text or ""
        d = _data(c.get("pubDate") or c.get("published") or c.get("date") or c.get("updated") or c.get("issued"))
        titolo = pulisci(c.get("title"))
        riass = pulisci(c.get("description") or c.get("summary") or c.get("encoded") or c.get("content"), 500)
        if riass.lower() == titolo.lower():
            riass = ""
        out.append({"titolo": titolo, "link": c.get("link", ""), "data": d, "riassunto": riass})
    return out
