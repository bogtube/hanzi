#!/usr/bin/env python3
"""汉字 – Chinesisch-Lern-App (Server).

SQLite-Datenbank /data/hanzi.db ist die Hauptquelle für Vokabeln, Kurse, Hausaufgaben, Statistik.
Anki (Laptop) wird per /api/anki/* in beide Richtungen abgeglichen.

Seiten:   /            Web-App (Handy/PC)          /?popup=1   kleines Popup (Windows/Edge)
          /vita        PS-Vita-Version ohne JS
Hintergrund-Jobs (ein Worker-Thread): Audio (edge-tts), deutsche Bedeutung (Ollama qwen2.5),
          Vokabeln aus Hausaufgaben-Fotos/PDFs lesen (Ollama qwen2.5vl).
"""
import base64, gzip, hashlib, html, io, json, os, queue, random, re, sqlite3, subprocess, sys, threading, time, uuid
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote, unquote
import urllib.request

os.environ["HANZI_SERVER"] = "1"
sys.path.insert(0, "/app")
import hanzi as H                          # gleiche Pinyin-Prüfung wie das Linux-Popup

DATA = Path(os.environ.get("HANZI_DATA", "/data"))
DB = DATA / "hanzi.db"
AUDIO = DATA / "audio"
DATEIEN = DATA / "dateien"
STATIC = Path("/app/static")
OLLAMA = os.environ.get("OLLAMA", "http://localhost:11434")
TEXT_MODELL = os.environ.get("TEXT_MODELL", "qwen2.5:7b")
BILD_MODELL = os.environ.get("BILD_MODELL", "qwen2.5vl:7b")
STIMME = "zh-CN-XiaoxiaoNeural"
MAX_UPLOAD = 40 * 1024 * 1024
for d in (AUDIO, DATEIEN):
    d.mkdir(parents=True, exist_ok=True)

# ================================================================== Datenbank

SCHEMA = """
create table if not exists kurse(
  id integer primary key, datum text unique not null, thema text default '', notizen text default '');
create table if not exists vokabeln(
  id integer primary key, hanzi text unique not null, pinyin text default '', de text default '',
  de_ki integer default 0, quiz integer default 1, quelle text default 'app', in_anki integer default 0,
  kurs_id integer references kurse(id) on delete set null, notiz text default '',
  erstellt integer, geaendert integer);
create table if not exists ergebnisse(
  id integer primary key, vok_id integer not null references vokabeln(id) on delete cascade,
  richtig integer not null, zeit integer not null, geraet text default '');
create index if not exists ix_erg_vok on ergebnisse(vok_id);
create table if not exists hausaufgaben(
  id integer primary key, kurs_id integer references kurse(id) on delete set null, titel text not null,
  notiz text default '', status text default 'offen', faellig text, erstellt integer);
create table if not exists dateien(
  id integer primary key, ha_id integer not null references hausaufgaben(id) on delete cascade,
  name text, datei text, typ text, ki_status text default 'wartet', ki_text text default '', erstellt integer);
create table if not exists vorschlaege(
  id integer primary key, datei_id integer not null references dateien(id) on delete cascade,
  hanzi text, pinyin text, de text, status text default 'offen');
"""
_lokal = threading.local()


def db():
    if not hasattr(_lokal, "con"):
        con = sqlite3.connect(DB, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("pragma foreign_keys = on")
        con.execute("pragma journal_mode = wal")
        _lokal.con = con
    return _lokal.con


def q(sql, args=(), eins=False):
    cur = db().execute(sql, args)
    rows = [dict(r) for r in cur.fetchall()]
    return (rows[0] if rows else None) if eins else rows


def x(sql, args=()):
    con = db()
    cur = con.execute(sql, args)
    con.commit()
    return cur.lastrowid


def migrieren():
    db().executescript(SCHEMA)
    if q("select count(*) n from vokabeln", eins=True)["n"]:
        return
    alt = DATA / "vokabeln.json"           # Daten der ersten Version übernehmen
    if alt.exists():
        now = int(time.time())
        for v in json.loads(alt.read_text()):
            x("insert or ignore into vokabeln(hanzi,pinyin,de,quiz,quelle,in_anki,erstellt,geaendert) values(?,?,?,?,?,?,?,?)",
              (v["hanzi"], v.get("pinyin", ""), v.get("de") or "", 1 if v.get("quiz") else 0, "anki", 1, now, now))
    st = DATA / "statistik.json"
    if st.exists():
        for h, e in json.loads(st.read_text()).items():
            v = q("select id from vokabeln where hanzi=?", (h,), True)
            if v:
                for ok, n in ((1, e.get("richtig", 0)), (0, e.get("falsch", 0))):
                    for _ in range(n):
                        x("insert into ergebnisse(vok_id,richtig,zeit,geraet) values(?,?,?,?)",
                          (v["id"], ok, e.get("zuletzt", 0), "import"))

# ================================================================== Wörterbuch (CC-CEDICT)

TONMARKEN = {"a": "āáǎà", "e": "ēéěè", "i": "īíǐì", "o": "ōóǒò", "u": "ūúǔù", "ü": "ǖǘǚǜ"}
CEDICT = {}


def silbe(s):
    m = re.match(r"^([a-zü]+)([1-5])$", s.lower().replace("u:", "ü"))
    if not m:
        return s.replace("u:", "ü")
    b, t = m.group(1), int(m.group(2))
    if t == 5:
        return b
    if "a" in b:
        i = b.index("a")
    elif "e" in b:
        i = b.index("e")
    elif "ou" in b:
        i = b.index("o")
    else:
        vok = [k for k, c in enumerate(b) if c in "aeiouü"]
        if not vok:
            return b
        i = vok[-1]
    return b[:i] + TONMARKEN[b[i]][t - 1] + b[i + 1:]


def cedict_laden():
    try:
        with gzip.open("/opt/cedict.txt.gz", "rt", encoding="utf-8") as f:
            for z in f:
                m = re.match(r"^\S+ (\S+) \[([^\]]+)\] /(.+)/$", z.strip())
                if m:
                    CEDICT.setdefault(m.group(1), []).append((m.group(2), m.group(3)))
        print(f"CEDICT: {len(CEDICT)} Einträge")
    except Exception as e:
        print("CEDICT fehlt:", e)


def _eintrag(w):
    es = CEDICT.get(w)
    if not es:
        return None
    def rang(e):
        en = e[1].lower()
        return (e[0][:1].isupper(), "variant of" in en, "used in" in en, "surname" in en, "(name)" in en, -en.count("/"))
    es = sorted(es, key=rang)
    py, en = es[0]
    return "".join(silbe(s) for s in py.split()), "; ".join(en.split("/")[:3])


def nachschlagen(hanzi):
    """-> {pinyin, en}. Ganzes Wort, sonst längste Teilwörter (Satz -> Pinyin mit Leerzeichen)."""
    rein = re.sub(r"[.。…?？!！,，、\s]", "", hanzi.replace("...", ""))
    if not rein:
        return {"pinyin": "", "en": ""}
    lernen = sys.modules.get("lernen")
    if lernen and rein in lernen.POLYPHON:           # häufige Mehrfachlesarten (没 méi, 呢 ne, 吧 ba …)
        e = _eintrag(rein)
        return {"pinyin": lernen.POLYPHON[rein], "en": e[1] if e else ""}
    e = _eintrag(rein)
    if e:
        return {"pinyin": e[0], "en": e[1]}
    teile, i = [], 0
    while i < len(rein):
        for l in range(min(4, len(rein) - i), 0, -1):
            e = _eintrag(rein[i:i + l])
            if e or l == 1:
                teile.append((rein[i:i + l], e))
                i += l
                break
    py = " ".join(e[0] if e else w for w, e in teile)
    en = " | ".join(f"{w}: {e[1]}" for w, e in teile if e)
    return {"pinyin": py, "en": en}

# ================================================================== KI (Ollama)


def ollama(modell, prompt, bilder=None, timeout=900):
    body = {"model": modell, "prompt": prompt, "stream": False, "format": "json", "options": {"temperature": 0.1}}
    if bilder:
        body["images"] = bilder
    req = urllib.request.Request(OLLAMA + "/api/generate", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(json.loads(r.read())["response"])


def deutsch_ki(hanzi, pinyin, en):
    r = ollama(TEXT_MODELL, f"""Chinesisch: {hanzi} ({pinyin}). Englische Wörterbuch-Bedeutung: {en or '-'}.
Gib die deutsche Bedeutung für eine Anfänger-Karteikarte: kurz, höchstens 4 Wörter, mehrere Bedeutungen mit Komma.
Substantive groß, Verben/Adjektive klein. Antworte nur als JSON: {{"de": "..."}}""", timeout=180)
    de = str(r.get("de", "")).strip()
    return de.capitalize() if de.isupper() else de


BILD_PROMPT = """Das ist ein Foto oder Scan einer Chinesisch-Hausaufgabe (Anfängerkurs, vereinfachte Zeichen).
Lies ALLE chinesischen Wörter und kurzen Ausdrücke heraus, die man als Vokabel lernen kann.
Antworte nur als JSON: {"woerter": [{"hanzi": "...", "pinyin": "...", "de": "deutsche Bedeutung"}]}
Keine Duplikate, keine ganzen langen Sätze, nur echte chinesische Zeichen."""


def bilder_aus_datei(pfad, typ):
    from PIL import Image
    seiten = []
    if typ == "application/pdf" or pfad.suffix.lower() == ".pdf":
        tmp = Path("/tmp") / uuid.uuid4().hex
        subprocess.run(["pdftoppm", "-r", "130", "-png", "-l", "5", str(pfad), str(tmp)], check=True, timeout=120)
        seiten = sorted(Path("/tmp").glob(tmp.name + "*.png"))
    else:
        seiten = [pfad]
    out = []
    for s in seiten:
        im = Image.open(s)
        try:
            from PIL import ImageOps
            im = ImageOps.exif_transpose(im)
        except Exception:
            pass
        im = im.convert("RGB")
        im.thumbnail((1600, 1600))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=88)
        out.append(base64.b64encode(b.getvalue()).decode())
        if s != pfad:
            s.unlink()
    return out


def vorschau(pfad, typ):
    """Kleines Vorschaubild (JPEG) für die Liste."""
    try:
        from PIL import Image, ImageOps
        if typ == "application/pdf":
            tmp = Path("/tmp") / uuid.uuid4().hex
            subprocess.run(["pdftoppm", "-r", "40", "-png", "-f", "1", "-l", "1", str(pfad), str(tmp)], timeout=60)
            quelle = next(Path("/tmp").glob(tmp.name + "*.png"))
        else:
            quelle = pfad
        im = ImageOps.exif_transpose(Image.open(quelle)).convert("RGB")
        im.thumbnail((480, 480))
        im.save(DATEIEN / ("vs_" + pfad.stem + ".jpg"), "JPEG", quality=80)
        if quelle != pfad:
            quelle.unlink()
    except Exception as e:
        print("Vorschau:", e)

# ================================================================== Audio


def audio_name(hanzi):
    text = re.sub(r"\s*/\s*", "，", hanzi.replace("...", "").replace("…", "")).strip()
    return hashlib.sha1(f"{STIMME}:{text}".encode()).hexdigest()[:16] + ".mp3", text


def audio_erzeugen(hanzi):
    name, text = audio_name(hanzi)
    f = AUDIO / name
    if not f.exists():
        tmp = f.with_suffix(".tmp")
        subprocess.run(["edge-tts", "--voice", STIMME, "--rate=-15%", "--text", text, "--write-media", str(tmp)],
                       capture_output=True, timeout=60)
        if tmp.exists() and tmp.stat().st_size > 0:
            tmp.rename(f)

# ================================================================== Hintergrund-Worker

JOBS = queue.Queue()


def worker():
    while True:
        art, id_ = JOBS.get()
        try:
            if art == "audio":
                v = q("select hanzi from vokabeln where id=?", (id_,), True)
                if v:
                    audio_erzeugen(v["hanzi"])
            elif art == "de":
                v = q("select * from vokabeln where id=?", (id_,), True)
                if v and not v["de"]:
                    de = deutsch_ki(v["hanzi"], v["pinyin"], nachschlagen(v["hanzi"])["en"])
                    if de:
                        x("update vokabeln set de=?, de_ki=1, quiz=1, geaendert=? where id=? and de=''",
                          (de, int(time.time()), id_))
            elif art == "ki":
                datei_lesen(id_)
        except Exception as e:
            print("Job-Fehler", art, id_, e)
            if art == "ki":
                x("update dateien set ki_status=? where id=?", (f"fehler: {e}"[:200], id_))


def datei_lesen(did):
    d = q("select * from dateien where id=?", (did,), True)
    if not d:
        return
    x("update dateien set ki_status='liest' where id=?", (did,))
    woerter, roh = [], []
    for b in bilder_aus_datei(DATEIEN / d["datei"], d["typ"]):
        r = ollama(BILD_MODELL, BILD_PROMPT, [b])
        roh.append(r)
        woerter += r.get("woerter", []) if isinstance(r, dict) else []
    gesehen = set()
    x("delete from vorschlaege where datei_id=?", (did,))
    for w in woerter:
        hz = str(w.get("hanzi", "")).strip()
        if not re.search(r"[一-鿿]", hz) or hz in gesehen or len(hz) > 12:
            continue
        gesehen.add(hz)
        nl = nachschlagen(hz)
        vorhanden = q("select 1 from vokabeln where hanzi=?", (hz,), True)
        x("insert into vorschlaege(datei_id,hanzi,pinyin,de,status) values(?,?,?,?,?)",
          (did, hz, nl["pinyin"] or str(w.get("pinyin", "")), str(w.get("de", "")), "vorhanden" if vorhanden else "offen"))
    x("update dateien set ki_status='fertig', ki_text=? where id=?", (json.dumps(roh, ensure_ascii=False)[:20000], did))

# ================================================================== Vokabeln & Auswahl

VOK_SQL = """select v.*, k.datum kurs_datum,
  coalesce(sum(e.richtig),0) richtig, coalesce(sum(1-e.richtig),0) falsch, max(e.zeit) zuletzt
  from vokabeln v left join ergebnisse e on e.vok_id=v.id left join kurse k on k.id=v.kurs_id"""


def vok_liste(where="", args=()):
    rows = q(f"{VOK_SQL} {where} group by v.id order by v.erstellt desc, v.id desc", args)
    for r in rows:
        r["audio"] = audio_name(r["hanzi"])[0] if (AUDIO / audio_name(r["hanzi"])[0]).exists() else None
        r["quiz"] = bool(r["quiz"] and r["de"])
    return rows


def vok_neu(hanzi, pinyin="", de="", kurs_id=None, notiz="", quelle="app", in_anki=0):
    hanzi = hanzi.strip()
    if not hanzi:
        raise ValueError("hanzi fehlt")
    if not pinyin:
        pinyin = nachschlagen(hanzi)["pinyin"]
    now = int(time.time())
    vid = x("""insert into vokabeln(hanzi,pinyin,de,quiz,quelle,in_anki,kurs_id,notiz,erstellt,geaendert)
               values(?,?,?,?,?,?,?,?,?,?)""",
            (hanzi, pinyin, de, 1, quelle, in_anki, kurs_id, notiz, now, now))
    JOBS.put(("audio", vid))
    if not de:
        JOBS.put(("de", vid))
    return vid


def waehle(modus=None, kurs=None, schwach=False):
    where, args = [], []
    if kurs:
        where.append("v.kurs_id=?"); args.append(kurs)
    vs = vok_liste("where " + " and ".join(where) if where else "", args)
    if schwach:
        vs = [v for v in vs if v["falsch"] > 0 and v["falsch"] >= v["richtig"] / 2] or vs
    if not vs:
        return None
    if modus not in ("zeichen", "quiz"):
        modus = random.choice(["zeichen", "quiz"])
    quizbar = [v for v in vs if v["quiz"]]
    if modus == "quiz" and not quizbar:
        modus = "zeichen"
    pool, now = (quizbar if modus == "quiz" else vs), time.time()

    def gewicht(v):
        w = 1 + 2 * v["falsch"] - 0.3 * v["richtig"]
        if now - (v["zuletzt"] or 0) < 3 * 3600:
            w *= 0.2
        return max(w, 0.3)
    v = random.choices(pool, weights=[gewicht(v) for v in pool])[0]
    return {**v, "modus": modus}


def finde(hanzi=None, vid=None):
    rows = vok_liste("where v.hanzi=?", (hanzi,)) if hanzi else vok_liste("where v.id=?", (vid,))
    return rows[0] if rows else None


def ergebnis(vid, richtig, geraet=""):
    x("insert into ergebnisse(vok_id,richtig,zeit,geraet) values(?,?,?,?)", (vid, 1 if richtig else 0, int(time.time()), geraet))


def statistik_uebersicht():
    import datetime
    heute = datetime.date.today()
    tage = []
    for i in range(13, -1, -1):
        t = heute - datetime.timedelta(days=i)
        start = int(time.mktime(t.timetuple()))
        r = q("select count(*) n, coalesce(sum(richtig),0) ok from ergebnisse where zeit>=? and zeit<?",
              (start, start + 86400), True)
        tage.append({"tag": t.isoformat(), "n": r["n"], "ok": r["ok"]})
    streak = 0
    for t in reversed(tage):
        if t["n"]:
            streak += 1
        elif t["tag"] != heute.isoformat():
            break
    vs = vok_liste()
    gelernt = [v for v in vs if v["richtig"] >= 3 and v["richtig"] > 2 * v["falsch"]]
    schwach = sorted([v for v in vs if v["falsch"]], key=lambda v: (v["richtig"] - 2 * v["falsch"]))[:10]
    ges = q("select count(*) n, coalesce(sum(richtig),0) ok from ergebnisse", eins=True)
    return {"vokabeln": len(vs), "gelernt": len(gelernt), "streak": streak, "tage": tage,
            "antworten": ges["n"], "quote": round(100 * ges["ok"] / ges["n"]) if ges["n"] else 0,
            "schwach": [{k: v[k] for k in ("id", "hanzi", "pinyin", "de", "richtig", "falsch")} for v in schwach],
            "ha_offen": q("select count(*) n from hausaufgaben where status!='erledigt'", eins=True)["n"]}

# ================================================================== Vita (ohne JS)

VITA_CSS = """
body{background:#222;color:#bbb;font-family:monospace,sans-serif;margin:0;font-size:22px}
.bar{background:#222;border-bottom:1px solid #444;padding:4px 0}
.tag{background:#DD7230;color:#eee;padding:4px 10px}
.box{text-align:center;padding:16px}
.hz{font-size:150px;color:#eee;line-height:1.1}
.hz2{font-size:90px;color:#eee}
.de{font-size:44px;color:#eee}
.py{font-size:48px;color:#DD7230}
.k{display:inline-block;color:#bbb;border:1px solid #444;padding:12px 26px;margin:8px;text-decoration:none;font-size:26px}
.sel{background:#DD7230;color:#eee;border-color:#DD7230}
input[type=text]{font-size:36px;width:420px;background:#222;color:#eee;border:1px solid #DD7230;padding:8px}
input[type=submit]{font-size:26px;background:#DD7230;color:#eee;border:0;padding:12px 26px}
.erg{display:inline-block;padding:4px 14px;font-size:28px}
.hint{color:#666;font-size:18px}
"""


def vita_seite(inhalt, titel="was heißt das?"):
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>汉字</title>
<meta name="viewport" content="width=960"><style>{VITA_CSS}</style></head><body>
<div class="bar"><span class="tag">汉字</span> {html.escape(titel)}</div>
<div class="box">{inhalt}</div></body></html>"""


def audio_html(v):
    if not v.get("audio"):
        return ""
    src = "/audio/" + quote(v["audio"])
    return f'<audio src="{src}" controls></audio><br><a class="k" href="{src}">♪ anhören</a>'


def vita(path, qs):
    e = lambda s: html.escape(s or "")
    h = qs.get("h", [""])[0]
    if path == "/vita/loesung" and (v := finde(h)):
        return vita_seite(f"""<div class="hz2">{e(v['hanzi'])}</div><div class="py">{e(v['pinyin'])}</div>
<div>{e(v.get('de'))}</div><br>{audio_html(v)}<br>
<a class="k sel" href="/vita/bewerten?ok=1&h={quote(h)}">✓ wusste ich</a>
<a class="k" href="/vita/bewerten?ok=0&h={quote(h)}">✗ nicht gewusst</a>""")
    if path == "/vita/bewerten" and (v := finde(h)):
        ergebnis(v["id"], qs.get("ok", ["0"])[0] == "1", "vita")
        return None
    if path == "/vita/pruefen" and (v := finde(h)):
        r = H.pruefen(qs.get("a", [""])[0], v)
        ergebnis(v["id"], r == "richtig", "vita")
        txt, stil = {"richtig": ("richtig", "background:#DD7230;color:#eee"),
                     "ton": ("fast – töne prüfen", "background:#bbb;color:#222"),
                     "falsch": ("falsch", "background:#444;color:#eee")}[r]
        return vita_seite(f"""<div class="erg" style="{stil}">{txt}</div>
<div class="hz2">{e(v['hanzi'])}</div><div class="py">{e(v['pinyin'])}</div><div>{e(v.get('de'))}</div>
<br>{audio_html(v)}<br><a class="k sel" href="/vita?m=quiz">weiter →</a>""", "schreib auf chinesisch")
    v = waehle(qs.get("m", [None])[0])
    if not v:
        return vita_seite("Noch keine Vokabeln.")
    if v["modus"] == "zeichen":
        return vita_seite(f"""<div class="hz">{e(v['hanzi'])}</div><br>
<a class="k sel" href="/vita/loesung?h={quote(v['hanzi'])}">lösung</a>
<div class="hint"><a class="k" href="/vita?m=zeichen">nur zeichen</a><a class="k" href="/vita?m=quiz">nur quiz</a></div>""")
    return vita_seite(f"""<div class="de">{e(v['de'])}</div><br>
<form action="/vita/pruefen" method="get"><input type="hidden" name="h" value="{e(v['hanzi'])}">
<input type="text" name="a" autocomplete="off"> <input type="submit" value="ok"></form>
<div class="hint">ni3hao3 · nǐhǎo · 你好</div>""", "schreib auf chinesisch")

# ================================================================== HTTP-API

ROUTEN = []


def route(methode, muster, roh=False):
    def deko(fn):
        fn.roh = roh                      # roh=True: Body ist eine Datei, kein JSON
        ROUTEN.append((methode, re.compile("^" + muster + "$"), fn))
        return fn
    return deko


def _int(v):
    try:
        return int(v) if v not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


# --- Üben (auch für Popups, Linux-Tk, Vita) ---
@route("GET", "/api/vokabel")
def api_vokabel(r, qs, body):
    v = waehle(qs.get("modus", [None])[0], _int(qs.get("kurs", [None])[0]), qs.get("schwach", ["0"])[0] == "1")
    return v or {"fehler": "keine vokabeln"}


@route("POST", "/api/pruefen")
def api_pruefen(r, qs, d):
    v = finde(d.get("hanzi")) if d.get("hanzi") else finde(vid=d.get("id"))
    if not v:
        return 404, {"fehler": "unbekannt"}
    e = H.pruefen(d.get("antwort", ""), v)
    ergebnis(v["id"], e == "richtig", d.get("geraet", "web"))
    return {"ergebnis": e}


@route("POST", "/api/ergebnis")
def api_ergebnis(r, qs, d):
    v = finde(d.get("hanzi")) if d.get("hanzi") else finde(vid=d.get("id"))
    if v:
        ergebnis(v["id"], bool(d.get("richtig")), d.get("geraet", ""))
    return {"ok": bool(v)}


@route("POST", "/api/ergebnisse")
def api_ergebnisse(r, qs, d):
    for e in d.get("liste", []):
        if v := finde(e.get("hanzi")):
            ergebnis(v["id"], bool(e.get("richtig")), "linux")
    return {"ok": True}


@route("GET", "/api/statistik")
def api_statistik(r, qs, d):                        # Format fürs Linux-Popup
    return {v["hanzi"]: {"richtig": v["richtig"], "falsch": v["falsch"], "zuletzt": v["zuletzt"] or 0} for v in vok_liste()}


@route("GET", "/api/uebersicht")
def api_uebersicht(r, qs, d):
    return statistik_uebersicht()


# --- Vokabeln ---
@route("GET", "/api/vokabeln")
def api_vokabeln(r, qs, d):
    where, args = [], []
    if s := qs.get("q", [""])[0].strip():
        where.append("(v.hanzi like ? or v.pinyin like ? or v.de like ?)"); args += [f"%{s}%"] * 3
    if k := _int(qs.get("kurs", [None])[0]):
        where.append("v.kurs_id=?"); args.append(k)
    return vok_liste("where " + " and ".join(where) if where else "", args)


@route("GET", r"/api/vokabeln/(\d+)")
def api_vok_get(r, qs, d, vid):
    v = finde(vid=int(vid))
    if not v:
        return 404, {"fehler": "nicht gefunden"}
    v["verlauf"] = q("select richtig, zeit, geraet from ergebnisse where vok_id=? order by zeit desc limit 20", (vid,))
    return v


@route("POST", "/api/vokabeln")
def api_vok_neu(r, qs, d):
    if q("select 1 from vokabeln where hanzi=?", (d.get("hanzi", "").strip(),), True):
        return 409, {"fehler": "gibt es schon"}
    try:
        vid = vok_neu(d.get("hanzi", ""), d.get("pinyin", "").strip(), d.get("de", "").strip(),
                      _int(d.get("kurs_id")), d.get("notiz", ""))
    except ValueError as e:
        return 400, {"fehler": str(e)}
    return finde(vid=vid)


@route("PUT", r"/api/vokabeln/(\d+)")
def api_vok_put(r, qs, d, vid):
    alt = q("select * from vokabeln where id=?", (vid,), True)
    if not alt:
        return 404, {"fehler": "nicht gefunden"}
    f = {k: d[k] for k in ("hanzi", "pinyin", "de", "notiz", "quiz") if k in d}
    for k in ("kurs_id", "lektion_id"):
        if k in d:
            f[k] = _int(d[k])
    if "de" in f and f["de"] != alt["de"]:
        f["de_ki"] = 0
    if f:
        f["geaendert"] = int(time.time())
        x(f"update vokabeln set {', '.join(k + '=?' for k in f)} where id=?", (*f.values(), vid))
    if f.get("hanzi") and f["hanzi"] != alt["hanzi"]:
        JOBS.put(("audio", int(vid)))
    return finde(vid=int(vid))


@route("DELETE", r"/api/vokabeln/(\d+)")
def api_vok_del(r, qs, d, vid):
    x("delete from vokabeln where id=?", (vid,))
    return {"ok": True}


@route("GET", "/api/nachschlagen")
def api_nachschlagen(r, qs, d):
    return nachschlagen(qs.get("hanzi", [""])[0])


@route("POST", "/api/uebersetzen")
def api_uebersetzen(r, qs, d):
    hz = d.get("hanzi", "")
    nl = nachschlagen(hz)
    try:
        return {"de": deutsch_ki(hz, d.get("pinyin") or nl["pinyin"], nl["en"]), "en": nl["en"]}
    except Exception as e:
        return 502, {"fehler": f"KI nicht erreichbar: {e}"}


# --- Kurse ---
@route("GET", "/api/kurse")
def api_kurse(r, qs, d):
    return q("""select k.*, (select count(*) from vokabeln where kurs_id=k.id) n_vok,
                (select count(*) from hausaufgaben where kurs_id=k.id and status!='erledigt') n_ha_offen,
                (select count(*) from hausaufgaben where kurs_id=k.id) n_ha
                from kurse k order by datum desc""")


@route("POST", "/api/kurse")
def api_kurs_neu(r, qs, d):
    datum = d.get("datum", "")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", datum):
        return 400, {"fehler": "datum JJJJ-MM-TT"}
    k = q("select * from kurse where datum=?", (datum,), True)
    if k:
        return k
    kid = x("insert into kurse(datum,thema,notizen) values(?,?,?)", (datum, d.get("thema", ""), d.get("notizen", "")))
    return q("select * from kurse where id=?", (kid,), True)


@route("GET", r"/api/kurse/(\d+)")
def api_kurs(r, qs, d, kid):
    k = q("select * from kurse where id=?", (kid,), True)
    if not k:
        return 404, {"fehler": "nicht gefunden"}
    k["vokabeln"] = vok_liste("where v.kurs_id=?", (kid,))
    k["hausaufgaben"] = q("select * from hausaufgaben where kurs_id=? order by erstellt desc", (kid,))
    return k


@route("PUT", r"/api/kurse/(\d+)")
def api_kurs_put(r, qs, d, kid):
    f = {k: d[k] for k in ("datum", "thema", "notizen") if k in d}
    if f:
        x(f"update kurse set {', '.join(k + '=?' for k in f)} where id=?", (*f.values(), kid))
    return q("select * from kurse where id=?", (kid,), True)


@route("DELETE", r"/api/kurse/(\d+)")
def api_kurs_del(r, qs, d, kid):
    x("delete from kurse where id=?", (kid,))
    return {"ok": True}


# --- Hausaufgaben ---
HA_SQL = """select h.*, k.datum kurs_datum, (select count(*) from dateien where ha_id=h.id) n_dateien
            from hausaufgaben h left join kurse k on k.id=h.kurs_id"""


@route("GET", "/api/hausaufgaben")
def api_has(r, qs, d):
    return q(f"{HA_SQL} order by h.status='erledigt', coalesce(h.faellig,'9999'), h.erstellt desc")


@route("POST", "/api/hausaufgaben")
def api_ha_neu(r, qs, d):
    hid = x("insert into hausaufgaben(kurs_id,titel,notiz,status,faellig,erstellt) values(?,?,?,?,?,?)",
            (_int(d.get("kurs_id")), d.get("titel") or "Hausaufgabe", d.get("notiz", ""), "offen",
             d.get("faellig") or None, int(time.time())))
    return q(f"{HA_SQL} where h.id=?", (hid,), True)


@route("GET", r"/api/hausaufgaben/(\d+)")
def api_ha(r, qs, d, hid):
    h = q(f"{HA_SQL} where h.id=?", (hid,), True)
    if not h:
        return 404, {"fehler": "nicht gefunden"}
    h["dateien"] = q("select id,name,datei,typ,ki_status,erstellt from dateien where ha_id=? order by id", (hid,))
    for f in h["dateien"]:
        f["vorschau"] = ("vs_" + Path(f["datei"]).stem + ".jpg") if (DATEIEN / ("vs_" + Path(f["datei"]).stem + ".jpg")).exists() else None
        f["vorschlaege"] = q("select * from vorschlaege where datei_id=? order by id", (f["id"],))
    lernen = sys.modules.get("lernen")
    h["aufgaben"] = lernen.ha_aufgaben_liste(hid) if lernen else []
    return h


@route("PUT", r"/api/hausaufgaben/(\d+)")
def api_ha_put(r, qs, d, hid):
    f = {k: d[k] for k in ("titel", "notiz", "status", "faellig") if k in d}
    if "kurs_id" in d:
        f["kurs_id"] = _int(d["kurs_id"])
    if f:
        x(f"update hausaufgaben set {', '.join(k + '=?' for k in f)} where id=?", (*f.values(), hid))
    return api_ha(r, qs, d, hid)


@route("DELETE", r"/api/hausaufgaben/(\d+)")
def api_ha_del(r, qs, d, hid):
    for f in q("select datei from dateien where ha_id=?", (hid,)):
        _datei_weg(f["datei"])
    x("delete from hausaufgaben where id=?", (hid,))
    return {"ok": True}


def _datei_weg(name):
    for p in (DATEIEN / name, DATEIEN / ("vs_" + Path(name).stem + ".jpg")):
        p.unlink(missing_ok=True)


@route("POST", r"/api/hausaufgaben/(\d+)/dateien", roh=True)
def api_upload(r, qs, d, hid):
    if not q("select 1 from hausaufgaben where id=?", (hid,), True):
        return 404, {"fehler": "nicht gefunden"}
    name = unquote(r.headers.get("X-Dateiname", "datei"))
    typ = r.headers.get("Content-Type", "application/octet-stream").split(";")[0]
    erlaubt = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf"}
    if typ not in erlaubt:
        return 400, {"fehler": "nur Fotos (JPG/PNG/WebP) oder PDF"}
    datei = uuid.uuid4().hex + erlaubt[typ]
    (DATEIEN / datei).write_bytes(d)
    vorschau(DATEIEN / datei, typ)
    did = x("insert into dateien(ha_id,name,datei,typ,ki_status,erstellt) values(?,?,?,?,?,?)",
            (hid, name, datei, typ, "wartet", int(time.time())))
    if qs.get("ki", ["1"])[0] == "1":
        JOBS.put(("ki", did))
    else:
        x("update dateien set ki_status='aus' where id=?", (did,))
    return {"id": did}


@route("POST", r"/api/dateien/(\d+)/ki")
def api_ki_neu(r, qs, d, did):
    x("update dateien set ki_status='wartet' where id=?", (did,))
    JOBS.put(("ki", int(did)))
    return {"ok": True}


@route("DELETE", r"/api/dateien/(\d+)")
def api_datei_del(r, qs, d, did):
    f = q("select datei from dateien where id=?", (did,), True)
    if f:
        _datei_weg(f["datei"])
        x("delete from dateien where id=?", (did,))
    return {"ok": True}


@route("POST", "/api/vorschlaege/uebernehmen")
def api_vorschlaege(r, qs, d):
    n = 0
    for e in d.get("liste", []):
        vs = q("select * from vorschlaege where id=?", (e.get("id"),), True)
        if not vs or vs["status"] != "offen":
            continue
        hz = e.get("hanzi", vs["hanzi"]).strip()
        if not q("select 1 from vokabeln where hanzi=?", (hz,), True):
            vok_neu(hz, e.get("pinyin", vs["pinyin"]), e.get("de", vs["de"]), _int(d.get("kurs_id")), quelle="hausaufgabe")
            n += 1
        x("update vorschlaege set status='uebernommen' where id=?", (vs["id"],))
    for vid in d.get("verwerfen", []):
        x("update vorschlaege set status='verworfen' where id=? and status='offen'", (vid,))
    return {"neu": n}


# --- Anki-Abgleich (Laptop) ---
@route("POST", "/api/anki/import")
def api_anki_import(r, qs, d):
    neu = 0
    for k in d.get("karten", []):
        hz = (k.get("hanzi") or "").strip()
        if not hz:
            continue
        v = q("select * from vokabeln where hanzi=?", (hz,), True)
        if v:
            x("update vokabeln set in_anki=1, pinyin=case when pinyin='' then ? else pinyin end, "
              "de=case when de='' then ? else de end where id=?", (k.get("pinyin", ""), k.get("de") or "", v["id"]))
        else:
            vok_neu(hz, k.get("pinyin", ""), k.get("de") or "", quelle="anki", in_anki=1)
            neu += 1
    return {"neu": neu}


@route("GET", "/api/anki/export")
def api_anki_export(r, qs, d):
    return q("select id, hanzi, pinyin, de from vokabeln where in_anki=0 and pinyin!=''")


@route("POST", "/api/anki/markiert")
def api_anki_markiert(r, qs, d):
    for vid in d.get("ids", []):
        x("update vokabeln set in_anki=1 where id=?", (vid,))
    return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def senden(self, code, body, typ="text/html; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        h = {"Cache-Control": "no-store", **(extra or {})}
        for k, v in h.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, obj, code=200):
        self.senden(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def datei(self, pfad, typ, cache="max-age=86400"):
        if pfad.is_file():
            return self.senden(200, pfad.read_bytes(), typ, {"Cache-Control": cache})
        self.senden(404, "nicht gefunden", "text/plain; charset=utf-8")

    def api(self, methode):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        laenge = int(self.headers.get("Content-Length", 0) or 0)
        if laenge > MAX_UPLOAD:
            return self.json({"fehler": "Datei zu groß (max 40 MB)"}, 413)
        roh = self.rfile.read(laenge) if laenge else b""
        for m, muster, fn in ROUTEN:
            if m == methode and (treffer := muster.match(u.path)):
                if getattr(fn, "roh", False):
                    body = roh
                else:
                    try:
                        body = json.loads(roh) if roh else {}
                    except Exception:
                        return self.json({"fehler": "json"}, 400)
                try:
                    res = fn(self, qs, body, *treffer.groups())
                except Exception as e:
                    import traceback; traceback.print_exc()
                    return self.json({"fehler": str(e)}, 500)
                code, res = res if isinstance(res, tuple) else (200, res)
                return self.json(res, code)
        self.json({"fehler": "unbekannt"}, 404)

    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        qs = parse_qs(u.query)
        if p.startswith("/api/"):
            return self.api("GET")
        if p == "/":
            seite = "popup.html" if qs.get("popup", [""])[0] == "1" else "app.html"
            return self.datei(STATIC / seite, "text/html; charset=utf-8", "no-store")
        if p.startswith("/vita"):
            s = vita(p.rstrip("/") or "/vita", qs)
            if s is None:
                return self.senden(303, "", extra={"Location": "/vita"})
            return self.senden(200, s)
        if p.startswith("/audio/"):
            return self.datei(AUDIO / Path(p).name, "audio/mpeg")
        if p.startswith("/dateien/"):
            f = DATEIEN / Path(unquote(p)).name
            typ = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".pdf": "application/pdf"}.get(f.suffix, "application/octet-stream")
            return self.datei(f, typ)
        if p.startswith("/windows/"):
            return self.datei(STATIC / "windows" / Path(p).name, "text/plain; charset=utf-8", "no-store")
        if p.startswith("/hw/"):                       # Hanzi Writer + Strichdaten (lokal)
            f = Path("/opt/hw") / unquote(p[4:])
            if ".." not in p and f.is_file():
                return self.datei(f, "application/javascript" if f.suffix == ".js" else "application/json", "max-age=604800")
            return self.senden(404, "nicht gefunden", "text/plain; charset=utf-8")
        if p.startswith("/buch/"):                     # Buch-Scans
            f = DATEIEN.parent / "buch" / Path(unquote(p)).name
            typ = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".pdf": "application/pdf"}.get(f.suffix, "application/octet-stream")
            return self.datei(f, typ)
        if re.match(r"^/[a-z]+\.js$", p):              # zusätzliche Skripte (lernen.js)
            return self.datei(STATIC / p[1:], "application/javascript; charset=utf-8", "no-store")
        if p in ("/manifest.json", "/icon.svg"):
            return self.datei(STATIC / p[1:], "application/manifest+json" if p.endswith("json") else "image/svg+xml")
        self.senden(404, "nicht gefunden", "text/plain; charset=utf-8")

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        self.api("POST")

    def do_PUT(self):
        self.api("PUT")

    def do_DELETE(self):
        self.api("DELETE")


if __name__ == "__main__":
    migrieren()
    cedict_laden()
    import lernen                                     # Buch, Sätze, Übungstypen, Regelkarten
    lernen.start()
    threading.Thread(target=worker, daemon=True).start()
    for v in q("select id, hanzi from vokabeln"):          # fehlendes Audio nachholen
        if not (AUDIO / audio_name(v["hanzi"])[0]).exists():
            JOBS.put(("audio", v["id"]))
    for v in q("select id from vokabeln where de=''"):
        JOBS.put(("de", v["id"]))
    for f in q("select id from dateien where ki_status in ('wartet','liest')"):   # nach Neustart fortsetzen
        JOBS.put(("ki", f["id"]))
    print("汉字-Server läuft auf :8095")
    ThreadingHTTPServer(("0.0.0.0", 8095), Handler).serve_forever()
