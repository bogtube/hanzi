"""汉字 – Lern-Inhalte & Aufgaben: Buch-Lektionen, Tatoeba-Sätze, Übungstypen, Regelkarten.

Wird von app.py geladen (`import lernen; lernen.start()`) und nutzt dessen Helfer über `__main__`.
Aufgabentypen (GET /api/aufgabe?typ=...): ton, hoeren, schreiben, pinyin_zeichen, luecke, ordnen,
sandhi, zaehlwort, pinyinregel, grammatik, mix.
"""
import bz2, json, os, random, re, threading, time, unicodedata, uuid
from pathlib import Path
import __main__ as A

CJK = re.compile(r"[㐀-鿿]")
SATZZEICHEN = "。，？！、；：.,?!…·「」“”\"' "
BUCH = A.DATA / "buch"
BUCH.mkdir(parents=True, exist_ok=True)
HW = Path("/opt/hw")

SCHEMA = """
create table if not exists lektionen(
  id integer primary key, nr integer, titel text not null, seiten text default '',
  kurs_id integer references kurse(id) on delete set null, importiert integer, notiz text default '');
create table if not exists buchseiten(
  id integer primary key, lektion_id integer not null references lektionen(id) on delete cascade,
  datei text, name text, seite integer, erstellt integer);
create table if not exists saetze(
  id integer primary key, hanzi text not null, pinyin text default '', de text default '',
  quelle text not null, lektion_id integer references lektionen(id) on delete cascade,
  tatoeba_id integer, unbekannt integer default 99, n_woerter integer default 0);
create index if not exists ix_saetze on saetze(quelle, unbekannt);
create table if not exists dialoge(
  id integer primary key, lektion_id integer references lektionen(id) on delete cascade, titel text, nr integer);
create table if not exists dialogzeilen(
  id integer primary key, dialog_id integer not null references dialoge(id) on delete cascade,
  nr integer, sprecher text, hanzi text, pinyin text, de text);
create table if not exists grammatik(
  id integer primary key, lektion_id integer references lektionen(id) on delete cascade,
  titel text not null, erklaerung text default '', beispiele text default '[]', quelle text default 'buch', nr integer);
create table if not exists uebungen(
  id integer primary key, lektion_id integer references lektionen(id) on delete cascade,
  grammatik_id integer references grammatik(id) on delete cascade,
  typ text not null, daten text not null, quelle text default 'buch');
create table if not exists aufgaben_ergebnisse(
  id integer primary key, typ text, ref_id integer, vok_id integer, richtig integer, zeit integer);
create table if not exists tagesplan(
  datum text not null, schritt text not null, erledigt integer default 0, daten text default '{}', zeit integer,
  primary key(datum, schritt));
create table if not exists regel_fortschritt(
  grammatik_id integer primary key references grammatik(id) on delete cascade, geschafft integer default 0,
  richtig integer default 0, falsch integer default 0, zeit integer);
create table if not exists ha_aufgaben(
  id integer primary key, ha_id integer not null references hausaufgaben(id) on delete cascade, nr integer,
  titel text default '', typ text not null, daten text not null, antwort text, richtig integer, erledigt integer default 0, zeit integer);
"""


def migrieren():
    A.db().executescript(SCHEMA)
    spalten = {r["name"] for r in A.q("pragma table_info(vokabeln)")}
    if "lektion_id" not in spalten:
        A.x("alter table vokabeln add column lektion_id integer references lektionen(id) on delete set null")
    regeln_einspielen()

# ================================================================== Wörterbuch-Helfer


def _rang(e):
    en = e[1].lower()
    return (e[0][:1].isupper(), "variant of" in en, "used in" in en, "surname" in en, "(name)" in en, -en.count("/"))


def roh_pinyin(w):
    """'ni3 hao3' (CEDICT, beste Lesart) oder None."""
    es = A.CEDICT.get(w)
    return sorted(es, key=_rang)[0][0] if es else None


def bekannte():
    """-> (Wörter, Zeichen) aus der Vokabel-Datenbank."""
    woerter, zeichen = set(), set()
    for v in A.q("select hanzi from vokabeln"):
        for teil in v["hanzi"].replace("...", "").replace("…", "").split("/"):
            t = "".join(c for c in teil if CJK.match(c))
            if t:
                woerter.add(t)
                zeichen.update(t)
    return woerter, zeichen


def segmentieren(text, extra=()):
    """Längste Übereinstimmung (CEDICT + bekannte Wörter). Satzzeichen werden eigene Tokens."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if not CJK.match(c):
            j = i
            while j < n and not CJK.match(text[j]):
                j += 1
            tok = text[i:j].strip()
            if tok:
                out.append(tok)
            i = j
            continue
        if i + 2 < n and text[i + 1] in "不没" and text[i] == text[i + 2]:   # Verb-不-Verb: 好不好 -> 好 | 不 | 好
            out += [text[i], text[i + 1], text[i + 2]]
            i += 3
            continue
        gefunden = None
        for l in range(min(6, n - i), 1, -1):          # 1. bekannte Vokabeln (längste zuerst)
            w = text[i:i + l]
            if w in extra and all(CJK.match(ch) for ch in w):
                gefunden = w
                break
        if not gefunden:
            for l in range(min(5, n - i), 0, -1):      # 2. Wörterbuch (längste zuerst)
                w = text[i:i + l]
                if l == 1 or (all(CJK.match(ch) for ch in w) and w in A.CEDICT and w not in KEIN_WORT):
                    gefunden = w
                    break
        out.append(gefunden)
        i += len(gefunden)
    return out


# Wörterbuch-Einträge, die in normalen Sätzen fast immer falsch zusammengezogen würden
KEIN_WORT = {"这不", "那不", "我不", "你不", "他不", "她不", "一二", "这就", "那就", "我也", "你也", "也不", "都不",
             "是不", "的话", "有的", "我的", "你的", "他的", "她的", "好吃的", "这是", "那是", "就是", "不是", "不要", "不会", "不对", "不好",
             "好不好", "是不是", "对不对", "去不去", "要不要", "会不会", "有没有", "能不能", "可不可以", "想不想", "吃不吃"}
# häufige Mehrfachlesarten: im Satz übliche Lesart
POLYPHON = {"没": "méi", "了": "le", "的": "de", "得": "de", "着": "zhe", "都": "dōu", "还": "hái", "长": "cháng",
            "行": "xíng", "要": "yào", "会": "huì", "和": "hé", "为": "wèi", "那": "nà", "哪": "nǎ", "这": "zhè",
            "个": "gè", "吗": "ma", "呢": "ne", "吧": "ba", "大": "dà", "好": "hǎo", "中": "zhōng", "一": "yī",
            "不": "bù", "几": "jǐ", "少": "shǎo", "看": "kàn", "说": "shuō", "什么": "shénme", "东西": "dōngxi",
            "雨": "yǔ", "喝": "hē", "觉得": "juéde", "睡觉": "shuìjiào", "便宜": "piányi", "音乐": "yīnyuè", "银行": "yínháng", "快乐": "kuàilè"}
SATZZEICHEN_PY = {"。": ".", "，": ",", "？": "?", "！": "!", "、": ",", "；": ";", "：": ":", "…": "…", "“": '"', "”": '"'}


def _vok_pinyin():
    """Pinyin aus den eigenen Vokabeln (vom User geprüft) – hat Vorrang vor dem Wörterbuch."""
    m = {}
    for v in A.q("select hanzi, pinyin from vokabeln where pinyin!=''"):
        hz = [_cjk_only(x) for x in v["hanzi"].replace("...", "").split("/")]
        py = [x.replace("...", "").replace("…", "").strip(" ?.!") for x in v["pinyin"].split("/")]
        if len(hz) == len(py):
            for h, p in zip(hz, py):
                if h and p and " " not in p.strip():
                    m[h] = p.strip()                       # Großschreibung bleibt (Eigennamen: Zhōngguó)
    return m


def satz_pinyin(text, woerter=None, vok=None):
    """Pinyin für einen Satz: Wörter mit Leerzeichen, Satzzeichen angehängt, erster Buchstabe groß."""
    woerter = woerter if woerter is not None else bekannte()[0]
    vok = vok if vok is not None else _vok_pinyin()
    teile = []
    segs = segmentieren(text, woerter)
    for i, w in enumerate(segs):
        if w == "只" and i > 0 and (segs[i - 1][-1] in ZIFFERN or segs[i - 1][-1] in "这那几每"):
            teile.append("zhī")                        # Zählwort für Tiere
            continue
        if w in "不没" and 0 < i < len(segs) - 1 and segs[i - 1] == segs[i + 1] and CJK.match(segs[i - 1][0]):
            teile.append("bu")                         # Verb-不-Verb: neutraler Ton (吃不吃 chī bu chī)
            continue
        if not CJK.match(w[0]):
            p = "".join(SATZZEICHEN_PY.get(c, c) for c in w).strip()
            if teile and p:
                teile[-1] += p
            continue
        if w in vok:
            teile.append(vok[w])
        elif w in POLYPHON:
            teile.append(POLYPHON[w])
        else:
            st = silben_toene(w) if len(w) > 1 else None
            if st:
                teile.append(pinyin_aus(st, [t for _, t in st]))
            else:
                teile.append("".join(POLYPHON.get(c) or (A.silbe(roh_pinyin(c).split()[0]) if roh_pinyin(c) else c) for c in w))
    out = " ".join(teile)
    return out[:1].upper() + out[1:]


def ist_bekannt(w, woerter, zeichen):
    return w in woerter or all(c in zeichen for c in w)


def silben_toene(wort):
    """-> [(basis, ton), ...] je Zeichen, aus CEDICT; None wenn nicht eindeutig."""
    out = []
    for seg in segmentieren(wort):
        if not CJK.match(seg[0]):
            continue
        r = roh_pinyin(seg)
        if not r:
            return None
        sil = r.split()
        if len(sil) != len(seg):
            return None
        for s in sil:
            m = re.match(r"^([A-Za-zü:]+)([1-5])$", s)
            if not m:
                return None
            out.append((m.group(1).lower().replace("u:", "ü"), int(m.group(2))))
    return out or None


def pinyin_aus(silben, toene, trenner=""):
    teile = [A.silbe(b + str(t)) for (b, _), t in zip(silben, toene)]
    # Apostroph vor a/o/e im Wortinneren
    for i in range(1, len(teile)):
        if teile[i][:1] in "aāáǎàoōóǒòeēéěè":
            teile[i] = "'" + teile[i]
    return trenner.join(teile)

# ================================================================== Tonsandhi

ZIFFERN = set("零一二三四五六七八九十百千万两")


def sandhi(zeichen, toene):
    """Wendet die Sandhi-Regeln an (不, 一, 3+3). -> (neue Töne, gesetzte Regeln)"""
    t, regeln, n = list(toene), set(), len(toene)
    for i, c in enumerate(zeichen):
        nach = toene[i + 1] if i + 1 < n else None
        if c == "不" and t[i] == 4 and nach == 4:
            t[i] = 2; regeln.add("bu")
        if c == "一" and t[i] == 1 and nach is not None:
            vor = zeichen[i - 1] if i > 0 else ""
            if vor == "第" or vor in ZIFFERN or zeichen[i + 1] in ZIFFERN:
                continue
            t[i] = 2 if nach in (4, 5) else 4; regeln.add("yi")
    i = 0
    while i < n:
        if t[i] == 3:
            j = i
            while j + 1 < n and t[j + 1] == 3:
                j += 1
            for k in range(i, j):
                t[k] = 2; regeln.add("33")
            i = j + 1
        else:
            i += 1
    return t, regeln


REGEL_TITEL = {"33": "Tonsandhi: zwei 3. Töne", "bu": "Tonsandhi: 不 bù", "yi": "Tonsandhi: 一 yī"}
SANDHI_EXTRA = ["你好", "很好", "可以", "水果", "老虎", "也好", "我很好", "你很好", "小姐", "早点", "不是", "不要", "不对",
                "不去", "不会", "不客气", "一个", "一次", "一下", "一样", "一天", "一年", "一起", "一点", "一本", "一杯"]

# ================================================================== Tatoeba


def tatoeba_import():
    if A.q("select count(*) n from saetze where quelle='tatoeba'", eins=True)["n"]:
        return
    pfad = Path("/opt/tatoeba")
    if not (pfad / "cmn-deu_links.tsv.bz2").exists():
        print("Tatoeba-Dateien fehlen"); return
    trad_only = set()
    simp = set()
    try:
        import gzip
        with gzip.open("/opt/cedict.txt.gz", "rt", encoding="utf-8") as f:
            for z in f:
                if z.startswith("#"):
                    continue
                t, s = z.split(" ", 2)[:2]
                simp.update(s)
                trad_only.update(c for c in t if c not in s)
    except Exception as e:
        print("CEDICT für Tatoeba:", e)
    trad_only -= simp
    links = {}
    with bz2.open(pfad / "cmn-deu_links.tsv.bz2", "rt", encoding="utf-8") as f:
        for z in f:
            a, b = z.rstrip("\n").split("\t")[:2]
            links.setdefault(int(a), int(b))
    brauche_deu = set(links.values())
    deu = {}
    with bz2.open(pfad / "deu_sentences.tsv.bz2", "rt", encoding="utf-8") as f:
        for z in f:
            p = z.rstrip("\n").split("\t")
            if len(p) >= 3 and int(p[0]) in brauche_deu:
                deu[int(p[0])] = p[2]
    rows = []
    with bz2.open(pfad / "cmn_sentences.tsv.bz2", "rt", encoding="utf-8") as f:
        for z in f:
            p = z.rstrip("\n").split("\t")
            if len(p) < 3:
                continue
            sid, text = int(p[0]), p[2].strip()
            if sid not in links or links[sid] not in deu:
                continue
            if len(text) > 24 or any(c in trad_only for c in text) or not CJK.search(text) or re.search(r"[A-Za-z0-9０-９]", text):
                continue
            rows.append((text, "", deu[links[sid]], "tatoeba", sid))
    con = A.db()
    con.executemany("insert into saetze(hanzi,pinyin,de,quelle,tatoeba_id) values(?,?,?,?,?)", rows)
    con.commit()
    print(f"Tatoeba: {len(rows)} Satzpaare Chinesisch–Deutsch importiert")


_signatur = [None]


def saetze_bewerten(force=False):
    """Zählt pro Satz die Wörter, die noch nicht in den Vokabeln sind (nur bei Änderungen)."""
    sig = A.q("select count(*) n, max(geaendert) g, max(id) i from vokabeln", eins=True)
    sig = (sig["n"], sig["g"], sig["i"])
    if sig == _signatur[0] and not force:
        return
    _signatur[0] = sig
    woerter, zeichen = bekannte()
    upd = []
    for s in A.q("select id, hanzi from saetze"):
        seg = [w for w in segmentieren(s["hanzi"], woerter) if CJK.match(w[0])]
        unb = sum(1 for w in seg if not ist_bekannt(w, woerter, zeichen))
        upd.append((unb, len(seg), s["id"]))
    con = A.db()
    con.executemany("update saetze set unbekannt=?, n_woerter=? where id=?", upd)
    con.commit()
    _sandhi_pool.clear()


def pinyin_neu_berechnen():
    marker = A.DATA / ".satz-pinyin-v2"
    if marker.exists():
        return
    woerter, vok = bekannte()[0], _vok_pinyin()
    upd = [(satz_pinyin(s["hanzi"], woerter, vok), s["id"]) for s in A.q("select id, hanzi from saetze where quelle='tatoeba'")]
    con = A.db()
    con.executemany("update saetze set pinyin=? where id=?", upd)
    con.commit()
    marker.write_text(str(len(upd)))
    print(f"Satz-Pinyin neu berechnet: {len(upd)}")


def hintergrund():
    try:
        tatoeba_import()
        A.x("delete from saetze where quelle='tatoeba' and (hanzi glob '*[A-Za-z0-9]*')")
        pinyin_neu_berechnen()
    except Exception as e:
        print("Tatoeba-Import:", e)
    while True:
        try:
            saetze_bewerten()
        except Exception as e:
            print("Sätze bewerten:", e)
        time.sleep(120)


AUDIO_Q = []
_audio_lock = threading.Lock()


def audio(text):
    """Audio-Datei für beliebigen Text (erzeugt bei Bedarf, ~1 s)."""
    name = A.audio_name(text)[0]
    if not (A.AUDIO / name).exists():
        with _audio_lock:
            try:
                A.audio_erzeugen(text)
            except Exception as e:
                print("Audio:", e)
    return name if (A.AUDIO / name).exists() else None


def audio_vorab(texte):
    def los():
        for t in texte:
            audio(t)
    threading.Thread(target=los, daemon=True).start()


def start():
    migrieren()
    threading.Thread(target=hintergrund, daemon=True).start()
    zeichen_start()

# ================================================================== Hilfen für Aufgaben


def _vok_pool(lektion=None, kurs=None):
    vs = A.vok_liste()
    if lektion:
        vs = [v for v in vs if v.get("lektion_id") == lektion]
    if kurs:
        vs = [v for v in vs if v.get("kurs_id") == kurs]
    return vs


def _gewichtet(items, schluessel=lambda v: v):
    """Fehler-gewichtete Auswahl über die Vokabel-Statistik (wie waehle())."""
    now = time.time()
    def w(it):
        v = schluessel(it)
        if not isinstance(v, dict):
            return 1
        g = 1 + 2 * v.get("falsch", 0) - 0.3 * v.get("richtig", 0)
        if now - (v.get("zuletzt") or 0) < 1800:
            g *= 0.3
        return max(g, 0.3)
    return random.choices(items, weights=[w(i) for i in items])[0]


def _cjk_only(s):
    return "".join(c for c in s if CJK.match(c))


def _satz_pool(lektion=None, max_unbekannt=0, min_w=2, max_w=10):
    if lektion:
        rows = A.q("select * from saetze where lektion_id=? and n_woerter between ? and ?", (lektion, min_w, max_w))
        rows += [{"id": -z["id"], "hanzi": z["hanzi"], "pinyin": z["pinyin"], "de": z["de"], "quelle": "dialog"}
                 for z in A.q("""select z.* from dialogzeilen z join dialoge d on d.id=z.dialog_id
                                 where d.lektion_id=?""", (lektion,)) if 2 <= len(_cjk_only(z["hanzi"])) <= 16]
        return rows
    rows = A.q("select * from saetze where quelle='buch' and unbekannt<=? and n_woerter between ? and ?",
               (max_unbekannt + 1, min_w, max_w))
    rows += A.q("select * from saetze where quelle='tatoeba' and unbekannt<=? and n_woerter between ? and ? "
                "order by random() limit 200", (max_unbekannt, min_w, max_w))
    return rows


GRUPPEN = {
    "partikel": "吗 呢 吧 的 了 也 都 很 不 没 就 还".split(),
    "zaehlwort": "个 本 杯 口 只 张 件 辆 瓶 条 位 岁".split(),
    "frage": "什么 哪儿 谁 几 哪 怎么 多少 为什么 哪里".split(),
    "pronomen": "我 你 他 她 我们 你们 他们 它 您".split(),
    "verb": "是 有 看 吃 喝 买 去 来 找 说 学 叫 要 喜欢 在 做 住".split(),
    "ort": "这 那 这儿 那儿 哪儿 里 上 下".split(),
}


def _gruppe(w):
    for g, ws in GRUPPEN.items():
        if w in ws:
            return g
    return None


def _ablenker(richtig, kandidaten, n=3):
    pool = [k for k in dict.fromkeys(kandidaten) if k and k != richtig]
    random.shuffle(pool)
    return pool[:n]


def _mischen(richtig, falsche):
    opts = list(dict.fromkeys([richtig] + falsche))
    random.shuffle(opts)
    return opts


_zerlegung = {}
_komponente = {}
_haeufig = {}


def _zerlegung_laden():
    if not _haeufig:
        for s in A.q("select hanzi from saetze where quelle='tatoeba'"):
            for c in s["hanzi"]:
                if CJK.match(c):
                    _haeufig[c] = _haeufig.get(c, 0) + 1
    if _zerlegung:
        return
    try:
        for z in open("/opt/makemeahanzi.txt", encoding="utf-8"):
            d = json.loads(z)
            teile = {c for c in d.get("decomposition", "") if CJK.match(c)} | {d.get("radical") or ""}
            teile.discard("")
            teile.discard(d["character"])
            _zerlegung[d["character"]] = teile
            for t in teile:
                _komponente.setdefault(t, set()).add(d["character"])
    except Exception as e:
        print("makemeahanzi:", e)


def aehnliche(zeichen, n=6):
    """Häufige Zeichen, die einen Bestandteil mit `zeichen` teilen (他→她/地/也 …)."""
    _zerlegung_laden()
    kand = set()
    for t in _zerlegung.get(zeichen, set()):
        kand |= _komponente.get(t, set())
    kand |= _komponente.get(zeichen, set())
    kand.discard(zeichen)
    kand = [k for k in kand if _haeufig.get(k, 0) >= 3 and k in A.CEDICT]
    kand.sort(key=lambda k: -_haeufig.get(k, 0))
    return kand[:n]


def bedeutung(hz):
    """Deutsch aus den eigenen Vokabeln, sonst kurz aus dem (englischen) Wörterbuch."""
    v = A.q("select de from vokabeln where hanzi=? and de!=''", (hz,), True)
    if v:
        return v["de"]
    en = A.nachschlagen(hz)["en"].split(";")[0].strip()
    return f"(en) {en}" if en else ""


def _regel(titel):
    g = A.q("select id, titel from grammatik where titel=? order by quelle='regel' desc limit 1", (titel,), True)
    return g

# ================================================================== Aufgabentypen


def a_ton(lektion=None, kurs=None):
    pool = []
    for v in _vok_pool(lektion, kurs):
        hz = _cjk_only(v["hanzi"].split("/")[0])
        if not hz or len(hz) > 4:
            continue
        st = silben_toene(hz)
        if not st:
            continue
        toene = [t for _, t in st]
        if sandhi(list(hz), toene)[0] != toene:      # gehörte Töne ≠ Wörterbuch -> eigener Sandhi-Drill
            continue
        pool.append((v, hz, st))
    for u in A.q("select * from uebungen where typ='minimalpaar'" + (" and lektion_id=?" if lektion else ""),
                 (lektion,) if lektion else ()):
        for s in json.loads(u["daten"]).get("silben", []):
            st = silben_toene(s["hanzi"])
            if st and len(st) == 1:
                pool.append(({"id": None, "hanzi": s["hanzi"], "de": s.get("de", ""), "pinyin": s.get("pinyin", "")}, s["hanzi"], st))
    if not pool:
        return None
    v, hz, st = _gewichtet(pool, lambda p: p[0])
    return {"typ": "ton", "vok_id": v["id"], "ref_id": v["id"], "hanzi": hz, "de": v.get("de", ""),
            "pinyin": pinyin_aus(st, [t for _, t in st]), "silben": [{"zeichen": c, "ton": t} for c, (_, t) in zip(hz, st)],
            "audio": audio(hz)}


def a_hoeren(lektion=None, kurs=None):
    vs = [v for v in _vok_pool(lektion, kurs) if v["de"]]
    if len(vs) < 4:
        vs = [v for v in A.vok_liste() if v["de"]]
    if len(vs) < 4:
        return None
    satz = random.random() < 0.35
    if satz:
        ss = [s for s in _satz_pool(lektion, 0, 2, 7) if s["de"]]
        if len(ss) >= 4:
            s = random.choice(ss)
            falsch = random.sample([x for x in ss if x["hanzi"] != s["hanzi"]], 3)
            variante = random.choice(["wahl", "wahl", "diktat"])
            return {"typ": "hoeren", "variante": variante, "ref_id": s["id"], "vok_id": None, "audio": audio(s["hanzi"]),
                    "loesung": {"hanzi": s["hanzi"], "pinyin": s["pinyin"], "de": s["de"]},
                    "optionen": _mischen(s["hanzi"], [f["hanzi"] for f in falsch]),
                    "bedeutungen": {x["hanzi"]: x["de"] for x in [s] + falsch}}
    v = _gewichtet(vs)
    falsch = _ablenker(v["hanzi"], [x["hanzi"] for x in vs if len(x["hanzi"]) == len(v["hanzi"])] + [x["hanzi"] for x in vs])
    variante = random.choice(["wahl", "wahl", "bedeutung", "diktat"])
    return {"typ": "hoeren", "variante": variante, "ref_id": v["id"], "vok_id": v["id"], "audio": v["audio"] or audio(v["hanzi"]),
            "loesung": {"hanzi": v["hanzi"], "pinyin": v["pinyin"], "de": v["de"]},
            "optionen": _mischen(v["hanzi"], falsch),
            "bedeutungen": {x["hanzi"]: x["de"] for x in vs if x["hanzi"] in falsch + [v["hanzi"]]}}


def a_bedeutung(lektion=None, kurs=None):
    """Zeichen -> Bedeutung wählen, oder umgekehrt Deutsch -> Zeichen (nur Antippen)."""
    vs = [v for v in _vok_pool(lektion, kurs) if v["de"] and _cjk_only(v["hanzi"])]
    alle = [v for v in A.vok_liste() if v["de"] and _cjk_only(v["hanzi"])]
    if len(vs) < 1 or len(alle) < 4:
        return None
    v = _gewichtet(vs)
    andere = [x for x in alle if x["de"] != v["de"] and x["hanzi"] != v["hanzi"]]
    random.shuffle(andere)
    gleich_lang = [x for x in andere if len(_cjk_only(x["hanzi"])) == len(_cjk_only(v["hanzi"]))]
    falsch = (gleich_lang[:3] + andere)[:3]
    if random.random() < 0.6:
        return {"typ": "bedeutung", "richtung": "zh", "ref_id": v["id"], "vok_id": v["id"], "hanzi": v["hanzi"], "pinyin": v["pinyin"],
                "de": v["de"], "loesung": v["de"], "optionen": _mischen(v["de"], [x["de"] for x in falsch]), "audio": v["audio"] or audio(v["hanzi"])}
    return {"typ": "bedeutung", "richtung": "de", "ref_id": v["id"], "vok_id": v["id"], "hanzi": v["hanzi"], "pinyin": v["pinyin"],
            "de": v["de"], "loesung": v["hanzi"], "optionen": _mischen(v["hanzi"], [x["hanzi"] for x in falsch]), "audio": v["audio"] or audio(v["hanzi"])}


BLITZ = {"bedeutung": 5, "pinyin_zeichen": 3, "hoeren": 3, "luecke": 3, "baustein": 2, "ton": 2, "zaehlwort": 1, "sandhi": 1, "pinyinregel": 1}


def aufgabe_blitz(lektion=None, kurs=None):
    """Endlos-Training: nur Aufgaben, die man mit einem Tipp beantwortet."""
    namen = list(BLITZ)
    for _ in range(12):
        t = random.choices(namen, weights=[BLITZ[n] for n in namen])[0]
        a = TYPEN[t](lektion, kurs)
        if not a:
            continue
        if t == "ton" and len(a["silben"]) != 1:
            continue
        if t == "hoeren" and a.get("variante") == "diktat":
            a["variante"] = "wahl"
        if "optionen" in a and len(a["optionen"]) < 2:
            continue
        a["blitz"] = True
        return a
    return None


def a_schreiben(lektion=None, kurs=None):
    pool = []
    for v in _vok_pool(lektion, kurs):
        hz = _cjk_only(v["hanzi"].split("/")[0])
        if hz and len(hz) <= 3 and all((HW / "data" / f"{c}.json").exists() for c in hz):
            pool.append((v, hz))
    if not pool:
        return None
    v, hz = _gewichtet(pool, lambda p: p[0])
    return {"typ": "schreiben", "vok_id": v["id"], "ref_id": v["id"], "hanzi": hz, "zeichen": list(hz),
            "pinyin": v["pinyin"], "de": v["de"], "audio": v["audio"] or audio(hz)}


def a_pinyin_zeichen(lektion=None, kurs=None):
    vs = [v for v in _vok_pool(lektion, kurs) if _cjk_only(v["hanzi"])]
    alle = [v for v in A.vok_liste() if _cjk_only(v["hanzi"])]
    if not vs:
        return None
    v = _gewichtet(vs)
    hz = _cjk_only(v["hanzi"].split("/")[0])
    if len(hz) == 1:
        kand = aehnliche(hz) + [_cjk_only(x["hanzi"])[:1] for x in alle]
    else:   # ein Zeichen durch ein ähnlich aussehendes ersetzen + andere Wörter gleicher Länge
        kand = []
        for i, c in enumerate(hz):
            for a in aehnliche(c, 3):
                kand.append(hz[:i] + a + hz[i + 1:])
        random.shuffle(kand)
        kand = kand[:2] + [_cjk_only(x["hanzi"]) for x in alle if len(_cjk_only(x["hanzi"])) == len(hz)]
    falsch = _ablenker(hz, kand)
    return {"typ": "pinyin_zeichen", "vok_id": v["id"], "ref_id": v["id"], "pinyin": v["pinyin"], "de": v["de"],
            "loesung": hz, "optionen": _mischen(hz, falsch), "audio": v["audio"] or audio(hz)}


def _luecke_aus_satz(s, woerter, zeichen):
    seg = segmentieren(s["hanzi"], woerter)
    kand = [i for i, w in enumerate(seg) if CJK.match(w[0]) and ist_bekannt(w, woerter, zeichen)]
    if not kand:
        return None
    # bevorzugt Partikel/Zählwörter/Verben
    bevorzugt = [i for i in kand if _gruppe(seg[i])] or kand
    i = random.choice(bevorzugt)
    w = seg[i]
    g = _gruppe(w)
    kandidaten = [x for x in GRUPPEN[g] if x != w] if g else []
    kandidaten += [x for x in woerter if len(x) == len(w) and x != w]
    return {"vor": "".join(seg[:i]), "nach": "".join(seg[i + 1:]), "loesung": w,
            "optionen": _mischen(w, _ablenker(w, kandidaten[:12] if g else random.sample(kandidaten, min(12, len(kandidaten)))))}


def baustein_satz(d, wahl):
    """Satz + deutsche Bedeutung für eine Auswahl je Lücke (wahl: Liste von Options-Indizes)."""
    hz, de = d["muster"], d.get("de_muster", "")
    for i, l in enumerate(d["luecken"]):
        o = l["optionen"][wahl[i]]
        hz = hz.replace("{%d}" % (i + 1), o["hanzi"])
        de = de.replace("{%d}" % (i + 1), o.get("de", ""))
    return hz, de


def als_aufgabe(typ, d, ref_id=None, regel=None):
    """Gespeicherte Übung (Buch, Regelkarte, Hausaufgabe) -> Aufgabe fürs Frontend."""
    if typ == "luecke":
        vor, _, nach = d["satz"].partition("___")
        opts = [o for o in (d.get("optionen") or []) if o != d["loesung"]]
        voll = vor + d["loesung"] + nach
        return {"typ": "luecke", "ref_id": ref_id, "vok_id": None, "vor": vor, "nach": nach, "loesung": d["loesung"],
                "optionen": _mischen(d["loesung"], opts) if opts else [], "de": d.get("de", ""), "hanzi": voll,
                "pinyin": d.get("pinyin") or satz_pinyin(voll), "audio": audio(_cjk_only(voll)) if CJK.search(voll) else None, "regel": regel}
    if typ == "ordnen":
        woerter, _ = bekannte()
        teile = d.get("teile") or [w for w in segmentieren(d["hanzi"], woerter) if CJK.match(w[0])]
        gemischt = teile[:]
        for _ in range(10):
            random.shuffle(gemischt)
            if gemischt != teile:
                break
        return {"typ": "ordnen", "ref_id": ref_id, "vok_id": None, "kacheln": gemischt, "loesung": teile, "de": d.get("de", ""),
                "hanzi": d["hanzi"], "pinyin": d.get("pinyin") or satz_pinyin(d["hanzi"]), "audio": audio(d["hanzi"]), "regel": regel}
    if typ == "baustein":
        n = len(d["luecken"])
        wahl = [random.randrange(len(l["optionen"])) for l in d["luecken"]]
        frei = random.randrange(n)                    # diese Lücke wird gefragt
        voll, de = baustein_satz(d, wahl)
        teile = re.split(r"\{(\d+)\}", d["muster"])
        vor = nach = ""
        ziel = None
        for j, t in enumerate(teile):
            if j % 2 == 0:
                txt = t
            else:
                k = int(t) - 1
                txt = d["luecken"][k]["optionen"][wahl[k]]["hanzi"]
                if k == frei and ziel is None:     # erste Stelle wird gefragt, Wiederholungen bleiben als Hinweis stehen
                    ziel = txt
                    continue
            if ziel is None:
                vor += txt
            else:
                nach += txt
        opts = [o["hanzi"] for o in d["luecken"][frei]["optionen"] if o["hanzi"] != ziel]
        return {"typ": "baustein", "ref_id": ref_id, "vok_id": None, "frage": de, "vor": vor, "nach": nach, "loesung": ziel,
                "optionen": _mischen(ziel, random.sample(opts, min(3, len(opts)))), "hanzi": voll, "de": de,
                "pinyin": satz_pinyin(voll), "audio": audio(voll), "regel": regel}
    if typ == "pinyin":   # Zeichen -> Pinyin tippen (Hausaufgabe)
        return {"typ": "pinyin", "ref_id": ref_id, "vok_id": None, "frage": d.get("frage", "Schreib das Pinyin"), "hanzi": d["hanzi"],
                "pinyin": d["loesung"], "loesung": d["loesung"], "de": d.get("de", ""), "audio": audio(d["hanzi"]) if CJK.search(d["hanzi"]) else None}
    if typ == "frei":
        return {"typ": "frei", "ref_id": ref_id, "vok_id": None, "frage": d.get("aufgabe", ""), "hanzi": d.get("hanzi", ""),
                "hinweis": d.get("hinweis", ""), "musterloesung": d.get("musterloesung", ""), "pinyin": d.get("pinyin", ""), "de": d.get("de", "")}
    return None


def a_baustein(lektion=None, kurs=None, grammatik_id=None):
    us = A.q("select * from uebungen where typ='baustein'" + (" and lektion_id=?" if lektion else "") +
             (" and grammatik_id=?" if grammatik_id else ""), tuple(x for x in (lektion, grammatik_id) if x))
    if not us:
        return None
    u = random.choice(us)
    g = A.q("select id, titel from grammatik where id=?", (u["grammatik_id"],), True) if u["grammatik_id"] else None
    return als_aufgabe("baustein", json.loads(u["daten"]), u["id"], g)


def a_luecke(lektion=None, kurs=None, grammatik_id=None):
    buch = A.q("select * from uebungen where typ='luecke'" +
               (" and lektion_id=?" if lektion else "") + (" and grammatik_id=?" if grammatik_id else ""),
               tuple(x for x in (lektion, grammatik_id) if x))
    if buch and (grammatik_id or random.random() < 0.5):
        u = random.choice(buch)
        d = json.loads(u["daten"])
        vor, _, nach = d["satz"].partition("___")
        opts = d.get("optionen") or []
        if d["loesung"] not in opts:
            opts = opts + [d["loesung"]]
        voll = vor + d["loesung"] + nach
        g = A.q("select id, titel from grammatik where id=?", (u["grammatik_id"],), True) if u["grammatik_id"] else None
        return {"typ": "luecke", "ref_id": u["id"], "vok_id": None, "vor": vor, "nach": nach, "loesung": d["loesung"],
                "optionen": _mischen(d["loesung"], [o for o in opts if o != d["loesung"]]), "de": d.get("de", ""),
                "hanzi": voll, "pinyin": d.get("pinyin") or satz_pinyin(voll), "audio": audio(voll), "regel": g}
    if grammatik_id:
        return None
    woerter, zeichen = bekannte()
    ss = _satz_pool(lektion, 0, 3, 10)
    random.shuffle(ss)
    for s in ss[:20]:
        l = _luecke_aus_satz(s, woerter, zeichen)
        if l and len(l["optionen"]) >= 3:
            return {"typ": "luecke", "ref_id": s["id"], "vok_id": None, **l, "de": s["de"], "hanzi": s["hanzi"],
                    "pinyin": s["pinyin"], "audio": audio(s["hanzi"]), "quelle": s.get("quelle"),
                    "regel": _regel({"partikel": "Fragen mit 吗", "zaehlwort": "Zählwörter"}.get(_gruppe(l["loesung"]), ""))}
    return None


def a_ordnen(lektion=None, kurs=None, grammatik_id=None):
    buch = A.q("select * from uebungen where typ='ordnen'" +
               (" and lektion_id=?" if lektion else "") + (" and grammatik_id=?" if grammatik_id else ""),
               tuple(x for x in (lektion, grammatik_id) if x))
    woerter, _ = bekannte()
    if buch and (grammatik_id or random.random() < 0.4):
        u = random.choice(buch)
        d = json.loads(u["daten"])
        s = {"id": u["id"], "hanzi": d["hanzi"], "de": d.get("de", ""), "pinyin": d.get("pinyin", "")}
        teile = d.get("teile")
    else:
        if grammatik_id:
            return None
        ss = _satz_pool(lektion, 0, 3, 8)
        if not ss:
            return None
        s = random.choice(ss)
        teile = None
    if not teile:
        seg = segmentieren(s["hanzi"], woerter)
        while seg and not CJK.match(seg[-1][0]):
            seg.pop()
        teile = [w for w in seg if CJK.match(w[0]) or w in "，,"]
    if len(teile) < 3:
        return None
    gemischt = teile[:]
    for _ in range(10):
        random.shuffle(gemischt)
        if gemischt != teile:
            break
    return {"typ": "ordnen", "ref_id": s["id"], "vok_id": None, "kacheln": gemischt, "loesung": teile,
            "de": s["de"], "hanzi": s["hanzi"], "pinyin": s["pinyin"] or satz_pinyin(s["hanzi"]),
            "audio": audio(s["hanzi"])}


_sandhi_pool = []


def _sandhi_kandidaten():
    if _sandhi_pool:
        return _sandhi_pool
    woerter, _ = bekannte()
    texte = list(woerter) + SANDHI_EXTRA + [s["hanzi"] for s in _satz_pool(None, 0, 2, 5)]
    for t in dict.fromkeys(texte):
        hz = _cjk_only(t)
        if not hz or len(hz) > 8:
            continue
        st = silben_toene(hz)
        if not st:
            continue
        toene = [x for _, x in st]
        neu, regeln = sandhi(list(hz), toene)
        if regeln:
            _sandhi_pool.append((hz, st, toene, neu, regeln))
    return _sandhi_pool


def a_sandhi(lektion=None, kurs=None):
    pool = _sandhi_kandidaten()
    if not pool:
        return None
    hz, st, alt, neu, regeln = random.choice(pool)
    richtig = pinyin_aus(st, neu, " ")
    varianten = {pinyin_aus(st, alt, " ")}
    geaendert = [i for i in range(len(alt)) if alt[i] != neu[i]]
    for i in geaendert:
        for t in (1, 2, 3, 4):
            if t not in (alt[i], neu[i]):
                v = neu[:]; v[i] = t
                varianten.add(pinyin_aus(st, v, " "))
    varianten.discard(richtig)
    falsch = random.sample(sorted(varianten), min(3, len(varianten)))
    r = sorted(regeln)[0]
    return {"typ": "sandhi", "ref_id": None, "vok_id": None, "hanzi": hz, "de": bedeutung(hz),
            "woerterbuch": pinyin_aus(st, alt, " "), "loesung": richtig, "optionen": _mischen(richtig, falsch),
            "audio": audio(hz), "regel": _regel(REGEL_TITEL[r])}


ZAEHLWOERTER = [  # (Nomen, Pinyin, Deutsch, Zählwort)
    ("人", "rén", "Mensch", "个"), ("朋友", "péngyou", "Freund", "个"), ("苹果", "píngguǒ", "Apfel", "个"),
    ("学生", "xuésheng", "Schüler/Student", "个"), ("问题", "wèntí", "Frage", "个"), ("书", "shū", "Buch", "本"),
    ("词典", "cídiǎn", "Wörterbuch", "本"), ("茶", "chá", "Tee", "杯"), ("咖啡", "kāfēi", "Kaffee", "杯"),
    ("水", "shuǐ", "Wasser (Glas)", "杯"), ("猫", "māo", "Katze", "只"), ("狗", "gǒu", "Hund", "只"),
    ("纸", "zhǐ", "Papier", "张"), ("桌子", "zhuōzi", "Tisch", "张"), ("票", "piào", "Ticket", "张"),
    ("衣服", "yīfu", "Kleidungsstück", "件"), ("车", "chē", "Auto", "辆"), ("啤酒", "píjiǔ", "Bier (Flasche)", "瓶"),
    ("鱼", "yú", "Fisch", "条"), ("裤子", "kùzi", "Hose", "条"), ("老师", "lǎoshī", "Lehrer (höflich)", "位"),
]
ZAHLEN = [("一", 1), ("两", 2), ("三", 3), ("四", 4), ("五", 5), ("几", 0), ("这", 0), ("那", 0)]


def a_zaehlwort(lektion=None, kurs=None):
    buch = A.q("select * from uebungen where typ='zaehlwort'" + (" and lektion_id=?" if lektion else ""),
               (lektion,) if lektion else ())
    eintraege = [tuple(json.loads(u["daten"]).get(k) for k in ("nomen", "pinyin", "de", "zaehlwort")) for u in buch]
    nomen, py, de, zw = random.choice(eintraege + ZAEHLWOERTER)
    zahl = random.choice(ZAHLEN)[0]
    alle = sorted({z[3] for z in ZAEHLWOERTER})
    satz_vor = zahl
    return {"typ": "zaehlwort", "ref_id": None, "vok_id": None, "vor": satz_vor, "nach": nomen,
            "nomen": {"hanzi": nomen, "pinyin": py, "de": de}, "loesung": zw,
            "optionen": _mischen(zw, _ablenker(zw, alle)), "hanzi": satz_vor + zw + nomen,
            "pinyin": satz_pinyin(satz_vor + zw + nomen), "audio": audio(satz_vor + zw + nomen),
            "regel": _regel("Zählwörter")}


def _anlaut_regel(basis):
    """y/w-Schreibung -> zugrunde liegende Silbe ohne Anlaut (yue -> üe, wo -> uo, yin -> in)."""
    if basis.startswith("yu"):
        return "ü" + basis[2:]
    if basis.startswith("yi"):
        return basis[1:]
    if basis.startswith("y"):
        return "i" + basis[1:]
    if basis.startswith("wu"):
        return basis[1:]
    if basis.startswith("w"):
        return "u" + basis[1:]
    return None


APOSTROPH = [("西安", "Xī'ān", "Xi'an (Stadt)"), ("天安门", "Tiān'ānmén", "Tor des Himmlischen Friedens"),
             ("西欧", "Xī'ōu", "Westeuropa"), ("女儿", "nǚ'ér", "Tochter"), ("可爱", "kě'ài", "süß, niedlich"),
             ("晚安", "wǎn'ān", "gute Nacht"), ("平安", "píng'ān", "sicher, wohlbehalten"), ("海鸥", "hǎi'ōu", "Möwe")]


def a_pinyinregel(lektion=None, kurs=None):
    if random.random() < 0.3:
        hz, richtig, de = random.choice(APOSTROPH)
        ohne = richtig.replace("'", "")
        falsch = [ohne, richtig.replace("'", "-")]
        return {"typ": "pinyinregel", "ref_id": None, "vok_id": None, "hanzi": hz, "de": de,
                "frage": f"Wie schreibt man {hz} richtig in Pinyin?", "loesung": richtig, "optionen": _mischen(richtig, falsch),
                "hinweis": "Beginnt eine Silbe im Wortinneren mit a, o oder e, trennt ein Apostroph die Silben.",
                "audio": audio(hz), "regel": _regel("Pinyin: Apostroph")}
    pool = []
    woerter, zeichen = bekannte()
    for c in list(zeichen) + list("一五我玩云月牙也用音鹰外问为有要鱼远文万王位影样"):
        r = roh_pinyin(c)
        if not r or " " in r:
            continue
        m = re.match(r"^([a-zü:]+)([1-5])$", r.lower())
        if m and m.group(1)[0] in "yw":
            pool.append((c, m.group(1).replace("u:", "ü"), int(m.group(2))))
    if not pool:
        return None
    c, basis, ton = random.choice(pool)
    unter = _anlaut_regel(basis)
    if not unter:
        return None
    richtig = A.silbe(basis + str(ton))
    roh = A.silbe(unter + str(ton))
    falsch = {roh, A.silbe("y" + unter + str(ton)) if unter[0] in "iü" else A.silbe("w" + unter + str(ton))}
    if unter[0] == "ü":
        falsch.add(A.silbe("yü" + unter[1:] + str(ton)))
        falsch.add(A.silbe("w" + unter.replace("ü", "u") + str(ton)))
    falsch.discard(richtig)
    return {"typ": "pinyinregel", "ref_id": None, "vok_id": None, "hanzi": c, "de": bedeutung(c),
            "frage": f"Die Silbe {roh} hat keinen Anlaut. Wie wird sie geschrieben?", "loesung": richtig,
            "optionen": _mischen(richtig, sorted(falsch)[:3]), "audio": audio(c),
            "hinweis": {"ü": "ü am Silbenanfang wird yu geschrieben.", "i": "i am Silbenanfang: y davor (yi) bzw. i→y.",
                        "u": "u am Silbenanfang: w davor (wu) bzw. u→w."}[unter[0]],
            "regel": _regel("Pinyin: Silben ohne Anlaut (y und w)")}


def a_grammatik(lektion=None, kurs=None):
    typen = [a_luecke, a_ordnen]
    gs = A.q("select id from grammatik where id in (select grammatik_id from uebungen where grammatik_id is not null)" +
             (" and lektion_id=?" if lektion else ""), (lektion,) if lektion else ())
    if gs and random.random() < 0.6:
        gid = random.choice(gs)["id"]
        for f in random.sample(typen, 2):
            a = f(lektion, kurs, grammatik_id=gid)
            if a:
                a["typ_anzeige"] = "grammatik"
                return a
    for f in random.sample([a_sandhi, a_zaehlwort, a_pinyinregel], 3):
        a = f(lektion, kurs)
        if a:
            return a
    return None


def a_zuordnen(lektion=None, kurs=None, n=5, richtung=None):
    """Mehrere Zeichen/Wörter ihrem Pinyin oder ihrer deutschen Bedeutung zuordnen."""
    richtung = richtung if richtung in ("pinyin", "de") else random.choice(["pinyin", "de"])
    def kandidaten(vs):
        return [v for v in vs if _cjk_only(v["hanzi"]) and len(_cjk_only(v["hanzi"].split("/")[0])) <= 4
                and (v.get(richtung) or "").strip()]
    pool = kandidaten(_vok_pool(lektion, kurs))
    paare, hz_weg, ziel_weg = [], set(), set()
    def nimm(v):
        hz, ziel = _cjk_only(v["hanzi"].split("/")[0]), v[richtung].strip()
        if richtung == "de":
            ziel = re.split(r"[;/]", ziel)[0].strip()[:40] or ziel
        if hz in hz_weg or ziel.lower() in ziel_weg:
            return
        hz_weg.add(hz); ziel_weg.add(ziel.lower())
        paare.append({"vok_id": v["id"], "hanzi": hz, "ziel": ziel, "pinyin": v["pinyin"], "de": v["de"] or "",
                      "audio": v["audio"] or audio(hz)})
    rest = list(pool)
    while rest and len(paare) < n:
        v = _gewichtet(rest)
        rest.remove(v)
        nimm(v)
    if len(paare) < n:      # kleine Lektion: mit anderen Vokabeln auffüllen
        mehr = kandidaten(A.vok_liste())
        random.shuffle(mehr)
        for v in mehr:
            if len(paare) >= n:
                break
            nimm(v)
    if len(paare) < 3:
        return None
    random.shuffle(paare)
    rechts = [p["ziel"] for p in paare]
    while len(rechts) > 1 and rechts == [p["ziel"] for p in paare]:
        random.shuffle(rechts)
    return {"typ": "zuordnen", "richtung": richtung, "ref_id": paare[0]["vok_id"], "vok_id": None,
            "paare": paare, "rechts": rechts}


TYPEN = {"baustein": a_baustein, "bedeutung": a_bedeutung, "ton": a_ton, "hoeren": a_hoeren, "schreiben": a_schreiben, "pinyin_zeichen": a_pinyin_zeichen,
         "luecke": a_luecke, "ordnen": a_ordnen, "sandhi": a_sandhi, "zaehlwort": a_zaehlwort,
         "pinyinregel": a_pinyinregel, "grammatik": a_grammatik, "zuordnen": a_zuordnen}


def aufgabe_zur_regel(gid):
    """Übung zu einer bestimmten Grammatik-/Regelkarte."""
    g = A.q("select * from grammatik where id=?", (gid,), True)
    if not g:
        return None
    for f in random.sample([a_luecke, a_ordnen, a_baustein], 3):
        a = f(None, None, grammatik_id=gid)
        if a:
            return a
    t = g["titel"]
    f = (a_sandhi if t.startswith("Tonsandhi") else a_zaehlwort if t.startswith("Zählwörter") else
         a_pinyinregel if t.startswith("Pinyin") else a_ton if t.startswith("Neutralton") else None)
    if f is a_sandhi:   # passende Sandhi-Regel bevorzugen
        regel = {v: k for k, v in REGEL_TITEL.items()}.get(t)
        for _ in range(30):
            a = a_sandhi()
            if a and (not regel or (a.get("regel") or {}).get("titel") == t):
                return a
    return f() if f else None


def aufgabe(typ, lektion=None, kurs=None):
    if typ == "blitz":
        return aufgabe_blitz(lektion, kurs)
    if typ in TYPEN:
        return TYPEN[typ](lektion, kurs)
    # mix: Typen mit höherer Fehlerquote öfter
    stat = {r["typ"]: r for r in A.q("""select typ, count(*) n, sum(1-richtig) f from
            (select * from aufgaben_ergebnisse order by id desc limit 400) group by typ""")}
    namen = [t for t in TYPEN if t != "grammatik"] + ["vokabel"]
    gew = [1 + 3 * ((stat[t]["f"] or 0) / stat[t]["n"] if t in stat and stat[t]["n"] else 0.3) for t in namen]
    for _ in range(8):
        t = random.choices(namen, weights=gew)[0]
        if t == "vokabel":
            v = A.waehle(None, kurs)
            if v:
                return {"typ": "vokabel", "ref_id": v["id"], "vok_id": v["id"], **v}
            continue
        a = TYPEN[t](lektion, kurs)
        if a:
            return a
    return None

# ================================================================== Lektionen & Import


def lektion_detail(lid):
    l = A.q("select * from lektionen where id=?", (lid,), True)
    if not l:
        return None
    l["seiten_scans"] = A.q("select * from buchseiten where lektion_id=? order by seite, id", (lid,))
    l["vokabeln"] = A.vok_liste("where v.lektion_id=?", (lid,))
    l["grammatik"] = [{**g, "beispiele": json.loads(g["beispiele"] or "[]"),
                       "n_uebungen": A.q("select count(*) n from uebungen where grammatik_id=?", (g["id"],), True)["n"]}
                      for g in A.q("select * from grammatik where lektion_id=? order by nr, id", (lid,))]
    l["dialoge"] = A.q("select d.*, (select count(*) from dialogzeilen where dialog_id=d.id) n from dialoge d where lektion_id=? order by nr, id", (lid,))
    l["n_saetze"] = A.q("select count(*) n from saetze where lektion_id=?", (lid,), True)["n"]
    l["n_uebungen"] = A.q("select count(*) n from uebungen where lektion_id=?", (lid,), True)["n"]
    return l


def importieren(lid, p):
    """Inhalts-Paket (von Claude aus den Scans erstellt) in eine Lektion einspielen. Wiederholbar."""
    con = A.db()
    with con:
        for t in ("saetze", "dialoge", "uebungen"):
            con.execute(f"delete from {t} where lektion_id=?" + (" and quelle='buch'" if t != "dialoge" else ""), (lid,))
        con.execute("delete from grammatik where lektion_id=? and quelle='buch'", (lid,))
        if p.get("titel"):
            con.execute("update lektionen set titel=? where id=?", (p["titel"], lid))
        if p.get("seiten"):
            con.execute("update lektionen set seiten=? where id=?", (p["seiten"], lid))
    texte, neu_vok = [], 0
    for v in p.get("vokabeln", []):
        hz = v["hanzi"].strip()
        alt = A.q("select id, lektion_id from vokabeln where hanzi=?", (hz,), True)
        if alt:
            if not alt["lektion_id"]:
                A.x("update vokabeln set lektion_id=? where id=?", (lid, alt["id"]))
        else:
            vid = A.vok_neu(hz, v.get("pinyin", ""), v.get("de", ""), quelle="buch")
            A.x("update vokabeln set lektion_id=? where id=?", (lid, vid))
            neu_vok += 1
    for s in p.get("saetze", []):
        A.x("insert into saetze(hanzi,pinyin,de,quelle,lektion_id) values(?,?,?,?,?)",
            (s["hanzi"], s.get("pinyin") or satz_pinyin(s["hanzi"]), s.get("de", ""), "buch", lid))
        texte.append(s["hanzi"])
    for i, d in enumerate(p.get("dialoge", [])):
        did = A.x("insert into dialoge(lektion_id,titel,nr) values(?,?,?)", (lid, d.get("titel", f"Dialog {i + 1}"), i))
        for j, z in enumerate(d.get("zeilen", [])):
            A.x("insert into dialogzeilen(dialog_id,nr,sprecher,hanzi,pinyin,de) values(?,?,?,?,?,?)",
                (did, j, z.get("sprecher", "A"), z["hanzi"], z.get("pinyin") or satz_pinyin(z["hanzi"]), z.get("de", "")))
            texte.append(z["hanzi"])
    for i, g in enumerate(p.get("grammatik", [])):
        gid = A.x("insert into grammatik(lektion_id,titel,erklaerung,beispiele,quelle,nr) values(?,?,?,?,?,?)",
                  (lid, g["titel"], g.get("erklaerung", ""), json.dumps(g.get("beispiele", []), ensure_ascii=False), "buch", i))
        texte += [b["hanzi"] for b in g.get("beispiele", [])]
        for u in g.get("uebungen", []):
            _uebung_rein(lid, gid, u, "buch")
    for u in p.get("uebungen", []):
        _uebung_rein(lid, None, u, "buch")
    A.x("update lektionen set importiert=? where id=?", (int(time.time()), lid))
    saetze_bewerten(force=True)
    audio_vorab(texte)
    return {"neue_vokabeln": neu_vok, "saetze": len(p.get("saetze", [])), "dialoge": len(p.get("dialoge", [])),
            "grammatik": len(p.get("grammatik", [])), "uebungen": len(p.get("uebungen", [])) +
            sum(len(g.get("uebungen", [])) for g in p.get("grammatik", []))}


def _uebung_rein(lid, gid, u, quelle):
    typ = u.get("typ")
    if typ not in ("luecke", "ordnen", "zaehlwort", "minimalpaar", "pinyinregel", "baustein"):
        return
    daten = {k: v for k, v in u.items() if k != "typ"}
    A.x("insert into uebungen(lektion_id,grammatik_id,typ,daten,quelle) values(?,?,?,?,?)",
        (lid, gid, typ, json.dumps(daten, ensure_ascii=False), quelle))

# ================================================================== mitgelieferte Regelkarten

REGELN = [
    {"titel": "Tonsandhi: zwei 3. Töne", "erklaerung":
     "Folgen zwei 3. Töne aufeinander, wird der erste wie ein 2. Ton gesprochen. Geschrieben wird weiter das Wörterbuch-Pinyin.\n"
     "Bei mehreren 3. Tönen hintereinander werden meist alle außer dem letzten zum 2. Ton.",
     "beispiele": [("你好", "nǐ hǎo → ní hǎo", "hallo"), ("很好", "hěn hǎo → hén hǎo", "sehr gut"),
                   ("可以", "kěyǐ → kéyǐ", "dürfen, können"), ("我很好", "wǒ hěn hǎo → wó hén hǎo", "mir geht es gut")]},
    {"titel": "Tonsandhi: 不 bù", "erklaerung":
     "不 hat normalerweise den 4. Ton (bù). Vor einem weiteren 4. Ton wird es zum 2. Ton: bú.",
     "beispiele": [("不是", "bù shì → bú shì", "nicht sein"), ("不要", "bù yào → bú yào", "nicht wollen"),
                   ("不好", "bù hǎo (bleibt)", "nicht gut"), ("不来", "bù lái (bleibt)", "nicht kommen")]},
    {"titel": "Tonsandhi: 一 yī", "erklaerung":
     "一 wird allein, beim Zählen, in Zahlen und Ordnungszahlen (第一) als yī gesprochen.\n"
     "Vor einem 4. Ton wird es yí, vor dem 1., 2. und 3. Ton yì.",
     "beispiele": [("一个", "yī gè → yí gè", "ein (Stück)"), ("一次", "yī cì → yí cì", "einmal"),
                   ("一天", "yī tiān → yì tiān", "ein Tag"), ("一起", "yī qǐ → yì qǐ", "zusammen"),
                   ("第一", "dì yī (bleibt)", "der Erste")]},
    {"titel": "Neutralton", "erklaerung":
     "Manche Silben werden kurz und leicht gesprochen und haben kein Tonzeichen. Oft bei Verdopplungen "
     "(Familie), Partikeln und zweiten Silben bestimmter Wörter. Der Neutralton kann die Bedeutung unterscheiden.",
     "beispiele": [("妈妈", "māma", "Mama"), ("爸爸", "bàba", "Papa"), ("东西", "dōngxi", "Ding, Sache"),
                   ("什么", "shénme", "was"), ("你好吗？", "nǐ hǎo ma?", "Wie geht es dir?")]},
    {"titel": "Pinyin: Silben ohne Anlaut (y und w)", "erklaerung":
     "Beginnt eine Silbe mit i, u oder ü (Nullanlaut), ändert sich die Schreibung:\n"
     "• i allein → yi (ī→yī, īn→yīn, īng→yīng); folgt ein Vokal, wird i zu y (iá→yá, iě→yě, iòng→yòng)\n"
     "• u allein → wu (ǔ→wǔ); folgt ein Vokal, wird u zu w (uǒ→wǒ, uán→wán)\n"
     "• ü → yu (ǚ→yǔ, ǘn→yún, üè→yuè)",
     "beispiele": [("一", "yī", "eins"), ("也", "yě", "auch"), ("五", "wǔ", "fünf"), ("我", "wǒ", "ich"),
                   ("雨", "yǔ", "Regen"), ("月", "yuè", "Mond, Monat")]},
    {"titel": "Pinyin: Apostroph", "erklaerung":
     "Beginnt eine Silbe im Wortinneren mit a, o oder e, setzt man einen Apostroph, damit die Silbengrenze klar ist.",
     "beispiele": [("西安", "Xī'ān", "Xi'an"), ("天安门", "Tiān'ānmén", "Tian'anmen"), ("女儿", "nǚ'ér", "Tochter")]},
    {"titel": "Zählwörter", "bausteine": [{'muster': '我有{1}。', 'de_muster': 'Ich habe {1}.', 'luecken': [{'optionen': [{'hanzi': '一个朋友', 'de': 'einen Freund'}, {'hanzi': '两本书', 'de': 'zwei Bücher'}, {'hanzi': '三杯茶', 'de': 'drei Tassen Tee'}, {'hanzi': '一只猫', 'de': 'eine Katze'}]}]}], "erklaerung":
     "Zwischen Zahl (oder 这/那/几) und Nomen steht immer ein Zählwort: Zahl + Zählwort + Nomen.\n"
     "个 gè ist das allgemeine Zählwort. 本 für Bücher, 杯 für Tassen/Gläser, 只 für viele Tiere, 张 für flache Dinge, "
     "件 für Kleidung, 口 für Familienmitglieder. Vor Zählwörtern sagt man 两 liǎng statt 二 für „zwei“.",
     "beispiele": [("一个人", "yí ge rén", "ein Mensch"), ("两本书", "liǎng běn shū", "zwei Bücher"),
                   ("三杯茶", "sān bēi chá", "drei Tassen Tee"), ("这只猫", "zhè zhī māo", "diese Katze")],
     "uebungen": [{"typ": "luecke", "satz": "我有两___书。", "loesung": "本", "optionen": ["个", "杯", "只"], "de": "Ich habe zwei Bücher."},
                  {"typ": "luecke", "satz": "我要一___茶。", "loesung": "杯", "optionen": ["本", "个", "张"], "de": "Ich möchte eine Tasse Tee."},
                  {"typ": "luecke", "satz": "我家有三___人。", "loesung": "口", "optionen": ["本", "只", "杯"], "de": "In meiner Familie sind wir drei."},
                  {"typ": "luecke", "satz": "我有___个朋友。", "loesung": "两", "optionen": ["二", "第二", "双"], "de": "Ich habe zwei Freunde."}]},
    {"titel": "Fragen mit 吗", "bausteine": [{'muster': '你是{1}吗？', 'de_muster': 'Bist du {1}?', 'luecken': [{'optionen': [{'hanzi': '德国人', 'de': 'Deutsche/r'}, {'hanzi': '中国人', 'de': 'Chinese/Chinesin'}, {'hanzi': '学生', 'de': 'Student/in'}, {'hanzi': '老师', 'de': 'Lehrer/in'}]}]}], "erklaerung":
     "Eine Ja/Nein-Frage entsteht, indem man 吗 ma ans Ende eines Aussagesatzes stellt. Die Wortstellung ändert sich nicht.\n"
     "Fragewörter (什么, 哪儿, 谁 …) stehen dort, wo die Antwort stehen würde – dann kein 吗.",
     "beispiele": [("你是德国人吗？", "Nǐ shì Déguórén ma?", "Bist du Deutsche/r?"), ("你饿吗？", "Nǐ è ma?", "Hast du Hunger?"),
                   ("这是什么？", "Zhè shì shénme?", "Was ist das?")],
     "uebungen": [{"typ": "luecke", "satz": "你是中国人___？", "loesung": "吗", "optionen": ["的", "了", "什么"], "de": "Bist du Chinese/Chinesin?"},
                  {"typ": "luecke", "satz": "这是___？", "loesung": "什么", "optionen": ["吗", "哪儿", "谁"], "de": "Was ist das?"},
                  {"typ": "ordnen", "hanzi": "你是德国人吗", "teile": ["你", "是", "德国人", "吗"], "de": "Bist du Deutsche/r?"},
                  {"typ": "ordnen", "hanzi": "你吃什么", "teile": ["你", "吃", "什么"], "de": "Was isst du?"}]},
    {"titel": "是-Sätze und Verneinung mit 不", "bausteine": [{'muster': '他{1}老师。', 'de_muster': 'Er {1} Lehrer.', 'luecken': [{'optionen': [{'hanzi': '是', 'de': 'ist'}, {'hanzi': '不是', 'de': 'ist kein'}]}]}, {'muster': '我{1}。', 'de_muster': '{1}.', 'luecken': [{'optionen': [{'hanzi': '很好', 'de': 'Mir geht es gut'}, {'hanzi': '很饿', 'de': 'Ich bin sehr hungrig'}, {'hanzi': '很冷', 'de': 'Mir ist sehr kalt'}, {'hanzi': '很热', 'de': 'Mir ist sehr heiß'}]}]}], "erklaerung":
     "A 是 B = „A ist B“ (verbindet zwei Nomen). Verneint wird mit 不是. Adjektive brauchen kein 是: 我饿 = ich bin hungrig "
     "(meist mit 很: 我很好).",
     "beispiele": [("我是学生。", "Wǒ shì xuésheng.", "Ich bin Student/in."), ("他不是老师。", "Tā bú shì lǎoshī.", "Er ist kein Lehrer."),
                   ("我很好。", "Wǒ hěn hǎo.", "Mir geht es gut.")],
     "uebungen": [{"typ": "luecke", "satz": "我___德国人。", "loesung": "是", "optionen": ["有", "很", "吗"], "de": "Ich bin Deutsche/r."},
                  {"typ": "luecke", "satz": "她___是中国人。", "loesung": "不", "optionen": ["没", "很", "吗"], "de": "Sie ist keine Chinesin."},
                  {"typ": "luecke", "satz": "我___饿。", "loesung": "很", "optionen": ["是", "有", "的"], "de": "Ich bin (sehr) hungrig."},
                  {"typ": "ordnen", "hanzi": "他不是老师", "teile": ["他", "不", "是", "老师"], "de": "Er ist kein Lehrer."}]},
    {"titel": "不 oder 没(有)", "bausteine": [{'muster': '我没有{1}。', 'de_muster': 'Ich habe kein(e/n) {1}.', 'luecken': [{'optionen': [{'hanzi': '书包', 'de': 'Schultasche'}, {'hanzi': '手表', 'de': 'Armbanduhr'}, {'hanzi': '雨伞', 'de': 'Regenschirm'}, {'hanzi': '书', 'de': 'Buch'}]}]}], "erklaerung":
     "不 verneint Verben und Adjektive allgemein, für Gegenwart und Zukunft (我不吃 = ich esse nicht).\n"
     "有 „haben“ wird immer mit 没 verneint: 没有. 没(有) verneint auch, dass etwas passiert ist.",
     "beispiele": [("我不吃肉。", "Wǒ bù chī ròu.", "Ich esse kein Fleisch."), ("我没有书。", "Wǒ méiyǒu shū.", "Ich habe kein Buch."),
                   ("他没来。", "Tā méi lái.", "Er ist nicht gekommen.")],
     "uebungen": [{"typ": "luecke", "satz": "我___有书包。", "loesung": "没", "optionen": ["不", "很", "是"], "de": "Ich habe keine Schultasche."},
                  {"typ": "luecke", "satz": "我___喝咖啡。", "loesung": "不", "optionen": ["没有", "很", "的"], "de": "Ich trinke keinen Kaffee."},
                  {"typ": "luecke", "satz": "他___是学生。", "loesung": "不", "optionen": ["没", "没有", "吗"], "de": "Er ist kein Student."}]},
    {"titel": "的 – Besitz und Zuordnung", "bausteine": [{'muster': '这是{1}书。', 'de_muster': 'Das ist {1} Buch.', 'luecken': [{'optionen': [{'hanzi': '我的', 'de': 'mein'}, {'hanzi': '你的', 'de': 'dein'}, {'hanzi': '他的', 'de': 'sein'}, {'hanzi': '她的', 'de': 'ihr'}]}]}], "erklaerung":
     "的 de verbindet Besitzer und Besitz, wie „-s“ oder „von“: 我的 = mein, 老师的书 = das Buch der Lehrerin.\n"
     "Bei engen Beziehungen (Familie, Land) fällt 的 oft weg: 我妈妈, 我朋友.",
     "beispiele": [("我的书", "wǒ de shū", "mein Buch"), ("你的名字", "nǐ de míngzi", "dein Name"), ("我妈妈", "wǒ māma", "meine Mama")],
     "uebungen": [{"typ": "luecke", "satz": "这是我___书包。", "loesung": "的", "optionen": ["吗", "了", "是"], "de": "Das ist meine Schultasche."},
                  {"typ": "ordnen", "hanzi": "这是我的书", "teile": ["这", "是", "我", "的", "书"], "de": "Das ist mein Buch."}]},
    {"titel": "Satzstellung: Zeit und Ort vor dem Verb", "bausteine": [{'muster': '我{1}{2}。', 'de_muster': '{1}: ich {2}.', 'luecken': [{'optionen': [{'hanzi': '今天', 'de': 'heute'}, {'hanzi': '明天', 'de': 'morgen'}]}, {'optionen': [{'hanzi': '看电影', 'de': 'schaue einen Film'}, {'hanzi': '买东西', 'de': 'gehe einkaufen'}, {'hanzi': '学汉语', 'de': 'lerne Chinesisch'}]}]}], "erklaerung":
     "Grundordnung: Subjekt – (Zeit) – (Ort) – Verb – Objekt. Zeitangaben stehen vor dem Verb (auch ganz am Anfang), "
     "Ortsangaben mit 在 ebenfalls vor dem Verb.",
     "beispiele": [("我今天吃苹果。", "Wǒ jīntiān chī píngguǒ.", "Ich esse heute einen Apfel."),
                   ("我在家看电影。", "Wǒ zài jiā kàn diànyǐng.", "Ich schaue zu Hause einen Film.")],
     "uebungen": [{"typ": "ordnen", "hanzi": "我今天看电影", "teile": ["我", "今天", "看", "电影"], "de": "Ich schaue heute einen Film."},
                  {"typ": "ordnen", "hanzi": "我在家吃饭", "teile": ["我", "在", "家", "吃饭"], "de": "Ich esse zu Hause."},
                  {"typ": "ordnen", "hanzi": "我们明天去北京", "teile": ["我们", "明天", "去", "北京"], "de": "Wir fahren morgen nach Peking."}]},
]


def regeln_einspielen():
    """Mitgelieferte Regelkarten (quelle='regel', ohne Lektion) anlegen/aktualisieren."""
    for i, r in enumerate(REGELN):
        bsp = [{"hanzi": h, "pinyin": p, "de": d} for h, p, d in r["beispiele"]]
        alt = A.q("select id from grammatik where titel=? and quelle='regel'", (r["titel"],), True)
        if alt:
            gid = alt["id"]
            A.x("update grammatik set erklaerung=?, beispiele=?, nr=? where id=?",
                (r["erklaerung"], json.dumps(bsp, ensure_ascii=False), 100 + i, gid))
            A.x("delete from uebungen where grammatik_id=? and quelle='regel'", (gid,))
        else:
            gid = A.x("insert into grammatik(lektion_id,titel,erklaerung,beispiele,quelle,nr) values(null,?,?,?,?,?)",
                      (r["titel"], r["erklaerung"], json.dumps(bsp, ensure_ascii=False), "regel", 100 + i))
        for u in r.get("uebungen", []) + [{"typ": "baustein", **b} for b in r.get("bausteine", [])]:
            _uebung_rein(None, gid, u, "regel")

# ================================================================== HTTP-Routen

route = A.route
_int = A._int


@route("GET", "/api/aufgabe")
def api_aufgabe(r, qs, d):
    if gid := _int(qs.get("grammatik", [None])[0]):
        a = aufgabe_zur_regel(gid)
    else:
        typ, lek, kurs = qs.get("typ", ["mix"])[0], _int(qs.get("lektion", [None])[0]), _int(qs.get("kurs", [None])[0])
        if typ == "zuordnen":
            a = a_zuordnen(lek, kurs, min(max(_int(qs.get("n", [None])[0]) or 5, 3), 6), qs.get("richtung", [None])[0])
        else:
            a = aufgabe(typ, lek, kurs)
    return a or {"fehler": "Für diese Auswahl gibt es (noch) keine Aufgaben."}


@route("POST", "/api/aufgabe/ergebnis")
def api_aufgabe_ergebnis(r, qs, d):
    A.x("insert into aufgaben_ergebnisse(typ,ref_id,vok_id,richtig,zeit) values(?,?,?,?,?)",
        (d.get("typ"), _int(d.get("ref_id")), _int(d.get("vok_id")), 1 if d.get("richtig") else 0, int(time.time())))
    if _int(d.get("vok_id")) and d.get("typ") != "vokabel":
        A.ergebnis(int(d["vok_id"]), bool(d.get("richtig")), "aufgabe:" + str(d.get("typ")))
    return {"ok": True}


@route("POST", "/api/aufgabe/pruefen")
def api_aufgabe_pruefen(r, qs, d):
    return {"ergebnis": A.H.pruefen(d.get("antwort", ""), {"hanzi": d.get("hanzi", ""), "pinyin": d.get("pinyin", "")})}


@route("GET", "/api/lektionen")
def api_lektionen(r, qs, d):
    return A.q("""select l.*, k.datum kurs_datum,
                  (select count(*) from buchseiten where lektion_id=l.id) n_scans,
                  (select count(*) from vokabeln where lektion_id=l.id) n_vok,
                  (select count(*) from dialoge where lektion_id=l.id) n_dialoge,
                  (select count(*) from grammatik where lektion_id=l.id) n_grammatik
                  from lektionen l left join kurse k on k.id=l.kurs_id order by l.nr, l.id""")


@route("POST", "/api/lektionen")
def api_lektion_neu(r, qs, d):
    lid = A.x("insert into lektionen(nr,titel,seiten,kurs_id) values(?,?,?,?)",
              (_int(d.get("nr")), d.get("titel") or "Lektion", d.get("seiten", ""), _int(d.get("kurs_id"))))
    return lektion_detail(lid)


@route("GET", r"/api/lektionen/(\d+)")
def api_lektion(r, qs, d, lid):
    return lektion_detail(int(lid)) or (404, {"fehler": "nicht gefunden"})


@route("PUT", r"/api/lektionen/(\d+)")
def api_lektion_put(r, qs, d, lid):
    f = {k: d[k] for k in ("nr", "titel", "seiten", "notiz") if k in d}
    if "kurs_id" in d:
        f["kurs_id"] = _int(d["kurs_id"])
    if f:
        A.x(f"update lektionen set {', '.join(k + '=?' for k in f)} where id=?", (*f.values(), lid))
    return lektion_detail(int(lid))


@route("DELETE", r"/api/lektionen/(\d+)")
def api_lektion_del(r, qs, d, lid):
    for s in A.q("select datei from buchseiten where lektion_id=?", (lid,)):
        (BUCH / s["datei"]).unlink(missing_ok=True)
    A.x("delete from lektionen where id=?", (lid,))
    return {"ok": True}


@route("POST", r"/api/lektionen/(\d+)/seiten", roh=True)
def api_lektion_upload(r, qs, d, lid):
    if not A.q("select 1 from lektionen where id=?", (lid,), True):
        return 404, {"fehler": "nicht gefunden"}
    typ = r.headers.get("Content-Type", "").split(";")[0]
    endung = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf"}.get(typ)
    if not endung:
        return 400, {"fehler": "nur Fotos (JPG/PNG/WebP) oder PDF"}
    datei = uuid.uuid4().hex + endung
    (BUCH / datei).write_bytes(d)
    name = A.unquote(r.headers.get("X-Dateiname", datei))
    seite = _int(qs.get("seite", [None])[0])
    sid = A.x("insert into buchseiten(lektion_id,datei,name,seite,erstellt) values(?,?,?,?,?)",
              (lid, datei, name, seite, int(time.time())))
    return {"id": sid}


@route("DELETE", r"/api/buchseiten/(\d+)")
def api_buchseite_del(r, qs, d, sid):
    s = A.q("select datei from buchseiten where id=?", (sid,), True)
    if s:
        (BUCH / s["datei"]).unlink(missing_ok=True)
        A.x("delete from buchseiten where id=?", (sid,))
    return {"ok": True}


@route("POST", r"/api/lektionen/(\d+)/import")
def api_lektion_import(r, qs, d, lid):
    if not A.q("select 1 from lektionen where id=?", (lid,), True):
        return 404, {"fehler": "nicht gefunden"}
    return importieren(int(lid), d)


@route("GET", "/api/grammatik")
def api_grammatik_liste(r, qs, d):
    return A.q("""select g.id, g.titel, g.quelle, g.lektion_id, l.titel lektion,
                  (select count(*) from uebungen where grammatik_id=g.id) n_uebungen
                  from grammatik g left join lektionen l on l.id=g.lektion_id order by g.quelle='regel', l.nr, g.nr, g.id""")


@route("GET", r"/api/grammatik/(\d+)")
def api_grammatik(r, qs, d, gid):
    g = A.q("select * from grammatik where id=?", (gid,), True)
    if not g:
        return 404, {"fehler": "nicht gefunden"}
    g["beispiele"] = json.loads(g["beispiele"] or "[]")
    for b in g["beispiele"]:
        b["audio"] = audio(_cjk_only(b["hanzi"]) or b["hanzi"])
    g["n_uebungen"] = A.q("select count(*) n from uebungen where grammatik_id=?", (gid,), True)["n"]
    g["bausteine"] = [json.loads(u["daten"]) for u in A.q("select daten from uebungen where grammatik_id=? and typ='baustein'", (gid,))]
    return g


@route("GET", r"/api/dialoge/(\d+)")
def api_dialog(r, qs, d, did):
    dl = A.q("select * from dialoge where id=?", (did,), True)
    if not dl:
        return 404, {"fehler": "nicht gefunden"}
    dl["zeilen"] = A.q("select * from dialogzeilen where dialog_id=? order by nr", (did,))
    for z in dl["zeilen"]:
        z["audio"] = audio(z["hanzi"])
    return dl


@route("GET", "/api/saetze/info")
def api_saetze_info(r, qs, d):
    return {"tatoeba": A.q("select count(*) n from saetze where quelle='tatoeba'", eins=True)["n"],
            "tatoeba_verstaendlich": A.q("select count(*) n from saetze where quelle='tatoeba' and unbekannt=0", eins=True)["n"],
            "tatoeba_i_plus_1": A.q("select count(*) n from saetze where quelle='tatoeba' and unbekannt=1", eins=True)["n"],
            "buch": A.q("select count(*) n from saetze where quelle='buch'", eins=True)["n"]}


@route("GET", "/api/saetze")
def api_saetze(r, qs, d):
    """Sätze zum Lesen: verständliche zuerst (unbekannt<=1)."""
    lid = _int(qs.get("lektion", [None])[0])
    if lid:
        return A.q("select * from saetze where lektion_id=? order by id", (lid,))
    return A.q("select * from saetze where unbekannt<=? and n_woerter>=2 order by unbekannt, random() limit 40",
               (_int(qs.get("max", [1])[0]) or 0,))


@route("GET", "/api/audio")
def api_audio(r, qs, d):
    t = qs.get("text", [""])[0].strip()[:80]
    return {"audio": audio(t) if t and CJK.search(t) else None}

# ================================================================== Tagesplan „今天“

SCHRITTE = [("rueckblick", "rückblick", "wörter aus dem kurs", 10), ("regel", "neue regel", "lesen, anhören, direkt ausprobieren", 7),
            ("hausaufgabe", "hausaufgabe", "die nächsten teilaufgaben", 3), ("blitz", "blitz", "schnell antippen", 20)]


def _heute():
    import datetime
    return datetime.date.today()


def aktuelle_lektion():
    """Lektion des jüngsten Kurstermins (bis heute), sonst die zuletzt eingelesene."""
    l = A.q("""select l.* from lektionen l join kurse k on k.id=l.kurs_id where k.datum<=? order by k.datum desc limit 1""",
            (_heute().isoformat(),), True)
    return l or A.q("select * from lektionen where importiert is not null order by importiert desc limit 1", eins=True)


def _hat_uebungen(gid, titel):
    n = A.q("select count(*) n from uebungen where grammatik_id=?", (gid,), True)["n"]
    return n > 0 or titel.startswith(("Tonsandhi", "Zählwörter", "Pinyin", "Neutralton"))


def regel_des_tages(lid, datum):
    """Heute fest eine Karte: zuerst ungeübte der Lektion, dann ungeübte allgemeine Regeln, dann die schwächste."""
    t = A.q("select daten from tagesplan where datum=? and schritt='regel'", (datum,), True)
    if t and json.loads(t["daten"] or "{}").get("grammatik_id"):
        return json.loads(t["daten"])["grammatik_id"]
    karten = A.q("""select g.id, g.titel, coalesce(f.geschafft,0) geschafft, coalesce(f.richtig,0) r, coalesce(f.falsch,0) f
                    from grammatik g left join regel_fortschritt f on f.grammatik_id=g.id
                    where g.lektion_id=? or g.quelle='regel' order by g.quelle='regel', g.nr, g.id""", (lid,))
    karten = [k for k in karten if _hat_uebungen(k["id"], k["titel"])]
    if not karten:
        return None
    offen = [k for k in karten if not k["geschafft"]]
    gid = (offen[0] if offen else min(karten, key=lambda k: (k["r"] + 1) / (k["r"] + k["f"] + 2)))["id"]
    A.x("insert into tagesplan(datum,schritt,erledigt,daten) values(?,?,0,?) on conflict(datum,schritt) do update set daten=excluded.daten",
        (datum, "regel", json.dumps({"grammatik_id": gid})))
    return gid


def offene_ha_aufgaben(n=3):
    return A.q("""select a.id, a.titel, a.typ, a.nr, h.titel ha_titel, h.id ha_id from ha_aufgaben a join hausaufgaben h on h.id=a.ha_id
                  where a.erledigt=0 and h.status!='erledigt' order by coalesce(h.faellig,'9999'), h.id, a.nr limit ?""", (n,))


def streak_und_kalender(tage=28):
    import datetime
    heute = _heute()
    voll = {r["datum"] for r in A.q("select datum from tagesplan where erledigt=1 group by datum having count(*)>=?", (len(SCHRITTE),))}
    teil = {r["datum"] for r in A.q("select distinct datum from tagesplan where erledigt=1")}
    kal = []
    for i in range(tage - 1, -1, -1):
        d = (heute - datetime.timedelta(days=i)).isoformat()
        kal.append({"datum": d, "status": "voll" if d in voll else "teil" if d in teil else ""})
    streak, d = 0, heute
    if d.isoformat() not in voll:
        d -= datetime.timedelta(days=1)
    while d.isoformat() in voll:
        streak += 1
        d -= datetime.timedelta(days=1)
    return streak, kal


@route("GET", "/api/heute")
def api_heute(r, qs, d):
    datum = _heute().isoformat()
    l = aktuelle_lektion()
    if not l:
        return {"fehler": "Noch keine Lektion eingelesen – lade Buchseiten hoch und sag „lies Lektion 1 ein“."}
    erledigt = {x["schritt"] for x in A.q("select schritt from tagesplan where datum=? and erledigt=1", (datum,))}
    gid = regel_des_tages(l["id"], datum)
    regel = A.q("select id, titel, quelle from grammatik where id=?", (gid,), True) if gid else None
    ha = offene_ha_aufgaben()
    schritte = []
    for sid, titel, info, n in SCHRITTE:
        s = {"id": sid, "titel": titel, "info": info, "anzahl": n, "erledigt": sid in erledigt}
        if sid == "rueckblick":
            s["params"] = {"typ": "rueckblick", "lektion": l["id"]}
        elif sid == "regel":
            s["regel"] = regel
            s["params"] = {"grammatik": gid} if gid else {"typ": "luecke", "lektion": l["id"]}
        elif sid == "hausaufgabe":
            if ha:
                s["info"] = f"{ha[0]['ha_titel']}: aufgabe {', '.join(str(a['nr']) for a in ha)}"
                s["ha_aufgaben"] = [a["id"] for a in ha]
                s["anzahl"] = len(ha)
            else:
                s["info"] = "keine offene hausaufgabe – dafür lückentexte aus der lektion"
                s["params"] = {"typ": "luecke", "lektion": l["id"]}
                s["anzahl"] = 5
        elif sid == "blitz":
            s["params"] = {"typ": "blitz", "lektion": l["id"]}
        schritte.append(s)
    streak, kal = streak_und_kalender()
    letzter_kurs = A.q("select * from kurse where datum<=? order by datum desc limit 1", (datum,), True)
    return {"datum": datum, "wochentag": _heute().weekday(), "lektion": {"id": l["id"], "nr": l["nr"], "titel": l["titel"]},
            "schritte": schritte, "streak": streak, "kalender": kal, "letzter_kurs": letzter_kurs,
            "ha_offen": A.q("select count(*) n from hausaufgaben where status!='erledigt'", eins=True)["n"]}


@route("POST", "/api/heute/erledigt")
def api_heute_erledigt(r, qs, d):
    datum = _heute().isoformat()
    sid = d.get("schritt")
    if sid not in {s[0] for s in SCHRITTE}:
        return 400, {"fehler": "unbekannter schritt"}
    A.x("""insert into tagesplan(datum,schritt,erledigt,zeit) values(?,?,1,?)
           on conflict(datum,schritt) do update set erledigt=1, zeit=excluded.zeit""", (datum, sid, int(time.time())))
    if sid == "regel" and _int(d.get("grammatik_id")):
        ok, n = int(d.get("richtig", 0)), int(d.get("anzahl", 0))
        A.x("""insert into regel_fortschritt(grammatik_id,geschafft,richtig,falsch,zeit) values(?,?,?,?,?)
               on conflict(grammatik_id) do update set geschafft=max(geschafft, excluded.geschafft),
               richtig=richtig+excluded.richtig, falsch=falsch+excluded.falsch, zeit=excluded.zeit""",
            (int(d["grammatik_id"]), 1 if n == 0 or ok >= n * 0.6 else 0, ok, max(0, n - ok), int(time.time())))
    return api_heute(r, qs, d)


def a_rueckblick(lektion=None, kurs=None):
    for _ in range(6):
        f = random.choice([a_bedeutung, a_bedeutung, a_hoeren, a_pinyin_zeichen, a_zuordnen])
        a = f(lektion, kurs)
        if a:
            if a.get("variante") == "diktat":
                a["variante"] = "wahl"
            return a
    return None


TYPEN["rueckblick"] = a_rueckblick


@route("GET", "/api/satz")
def api_satz(r, qs, d):
    t = qs.get("text", [""])[0].strip()[:80]
    return {"pinyin": satz_pinyin(t) if t else "", "audio": audio(t) if t and CJK.search(t) else None}

# ================================================================== Hausaufgaben interaktiv


@route("POST", r"/api/hausaufgaben/(\d+)/aufgaben")
def api_ha_aufgaben_import(r, qs, d, hid):
    """Aufgabenpaket (von Claude aus den Fotos erstellt). Wiederholbar: gleiche Aufgabe (nr+typ+daten) behält die Antwort."""
    if not A.q("select 1 from hausaufgaben where id=?", (hid,), True):
        return 404, {"fehler": "nicht gefunden"}
    alt = {(a["nr"], a["typ"], a["daten"]): a for a in A.q("select * from ha_aufgaben where ha_id=?", (hid,))}
    A.x("delete from ha_aufgaben where ha_id=?", (hid,))
    n = 0
    for i, a in enumerate(d.get("aufgaben", []), 1):
        typ = a.get("typ")
        if typ not in ("luecke", "ordnen", "baustein", "pinyin", "frei"):
            continue
        daten = json.dumps({k: v for k, v in a.items() if k not in ("typ", "titel", "nr")}, ensure_ascii=False)
        nr = a.get("nr", i)
        vorher = alt.get((nr, typ, daten))
        A.x("insert into ha_aufgaben(ha_id,nr,titel,typ,daten,antwort,richtig,erledigt,zeit) values(?,?,?,?,?,?,?,?,?)",
            (hid, nr, a.get("titel", ""), typ, daten, vorher["antwort"] if vorher else None,
             vorher["richtig"] if vorher else None, vorher["erledigt"] if vorher else 0, vorher["zeit"] if vorher else None))
        n += 1
    return {"aufgaben": n}


@route("GET", r"/api/ha_aufgaben/(\d+)")
def api_ha_aufgabe(r, qs, d, aid):
    a = A.q("select * from ha_aufgaben where id=?", (aid,), True)
    if not a:
        return 404, {"fehler": "nicht gefunden"}
    auf = als_aufgabe(a["typ"], json.loads(a["daten"]), a["id"])
    auf.update({"ha_aufgabe": a["id"], "ha_id": a["ha_id"], "nr": a["nr"], "titel_ha": a["titel"],
                "antwort_alt": json.loads(a["antwort"]) if a["antwort"] else None, "erledigt": bool(a["erledigt"])})
    return auf


@route("POST", r"/api/ha_aufgaben/(\d+)/antwort")
def api_ha_antwort(r, qs, d, aid):
    A.x("update ha_aufgaben set antwort=?, richtig=?, erledigt=1, zeit=? where id=?",
        (json.dumps(d.get("antwort"), ensure_ascii=False), 1 if d.get("richtig") else 0, int(time.time()), aid))
    return {"ok": True}


def ha_aufgaben_liste(hid):
    return A.q("select id, nr, titel, typ, erledigt, richtig, antwort from ha_aufgaben where ha_id=? order by nr, id", (hid,))

# ================================================================== Zeichen-Details (Klick auf 汉字 im Quiz/Popup)
# GET /api/zeichen?w=喜欢 -> Wort, Einzelzeichen (Zerlegung, Herkunft, Striche), Beispielsätze, KI-Erklärung (DE, gecacht)

ZEICHEN_SCHEMA = """
create table if not exists wort_info(wort text primary key, daten text not null, modell text, zeit integer);
"""
INFO_MODELL = os.environ.get("INFO_MODELL", "gemma3:27b")
_info_q, _info_wartet, _info_prio = [], set(), set()
_info_cv = threading.Condition()
_mmh = {}
HERKUNFT_TYP = {"pictographic": "Bildzeichen", "ideographic": "Sinnzeichen (Ideogramm)",
                "pictophonetic": "Laut-Sinn-Zeichen"}


def _mmh_laden():
    if _mmh:
        return
    try:
        for z in open("/opt/makemeahanzi.txt", encoding="utf-8"):
            d = json.loads(z)
            _mmh[d["character"]] = d
    except Exception as e:
        print("makemeahanzi:", e)


def _striche(c):
    try:
        return len(json.loads((HW / "data" / f"{c}.json").read_text())["strokes"])
    except Exception:
        return None


def _kurz_de(hz):
    v = A.q("select de from vokabeln where hanzi=? and de!=''", (hz,), True)
    return v["de"] if v else ""


def _wort_silben(w):
    r = roh_pinyin(w)
    sil = r.split() if r else []
    return [A.silbe(s) for s in sil] if len(sil) == len(w) else None


def _info_cache(w):
    r = A.q("select daten from wort_info where wort=?", (w,), True)
    return json.loads(r["daten"]) if r else None


def info_anstossen(w, vorne=False):
    with _info_cv:
        if w in _info_wartet:
            if vorne and w in _info_q and w not in _info_prio:       # schon in der Vorab-Liste -> nach vorne holen
                _info_q.remove(w)
                _info_q.insert(0, w)
                _info_prio.add(w)
                _info_cv.notify()
            return
        if _info_cache(w) is not None:
            return
        _info_wartet.add(w)
        if vorne:
            _info_prio.add(w)
        _info_q.insert(0, w) if vorne else _info_q.append(w)
        _info_cv.notify()


def _info_ki(w):
    _mmh_laden()
    vok = A.q("select pinyin, de from vokabeln where hanzi=?", (w,), True)
    nach = A.nachschlagen(w)
    zeilen = []
    for c in dict.fromkeys(ch for ch in w if CJK.match(ch)):
        m = _mmh.get(c, {})
        et = m.get("etymology") or {}
        zeilen.append(f"- {c}: {A.nachschlagen(c)['en'] or m.get('definition', '')}"
                      + (f" | Zerlegung {m.get('decomposition')}" if m.get("decomposition") else "")
                      + (f" | Herkunft: {et.get('hint')}" if et.get("hint") else ""))
    prompt = f"""Du hilfst einem deutschen Chinesisch-Anfänger. Wort: {w} ({(vok or {}).get('pinyin') or nach['pinyin']}), \
Bedeutung: {(vok or {}).get('de') or ''} / englisch: {nach['en']}.
Einzelzeichen (Wörterbuch, englisch):
{chr(10).join(zeilen)}

Regeln: alles auf Deutsch, kurz, sachlich korrekt. Nichts erfinden: Für Aufbau/Herkunft NUR die oben angegebene Zerlegung und den Herkunfts-Hinweis benutzen (übersetzen/umformulieren); fehlt ein Hinweis, Feld leer lassen. Chinesische Beispiele im Text müssen das Wort {w} selbst enthalten.
Antworte NUR als JSON:
{{"gebrauch": "1-2 Sätze: wann/wie man das Wort benutzt, typische Verbindungen, ggf. Unterschied zu einem ähnlichen Wort",
 "merkhilfe": "eine kurze Eselsbrücke aus den Bestandteilen der Zeichen",
 "zeichen": {{"<zeichen>": {{"de": "Grundbedeutung des Einzelzeichens, max 4 Wörter", "herkunft": "Aufbau/Herkunft in einem Satz oder leer"}}}}}}"""
    r = A.ollama(INFO_MODELL, prompt, timeout=300)
    zs = r.get("zeichen") if isinstance(r.get("zeichen"), dict) else {}
    return {"gebrauch": str(r.get("gebrauch", "")).strip(), "merkhilfe": str(r.get("merkhilfe", "")).strip(),
            "zeichen": {k: {"de": str((v or {}).get("de", "")).strip(), "herkunft": str((v or {}).get("herkunft", "")).strip()}
                        for k, v in zs.items() if k in w and isinstance(v, dict)}}


def info_worker():
    while True:
        with _info_cv:
            while not _info_q:
                _info_cv.wait()
            w = _info_q[0]
            if w not in _info_prio and 17 <= time.localtime().tm_hour < 20:
                _info_cv.wait(timeout=300)     # Vorab-Erklärungen abends pausieren, dann brauchen andere Dienste Ollama
                continue
            _info_q.pop(0)
        try:
            d = _info_ki(w)
            A.x("insert or replace into wort_info(wort, daten, modell, zeit) values(?,?,?,?)",
                (w, json.dumps(d, ensure_ascii=False), INFO_MODELL, int(time.time())))
        except Exception as e:
            print("Wort-Info KI:", w, e)
        finally:
            with _info_cv:
                _info_wartet.discard(w)
                _info_prio.discard(w)


def zeichen_start():
    A.db().executescript(ZEICHEN_SCHEMA)
    threading.Thread(target=info_worker, daemon=True).start()
    for v in A.q("select hanzi from vokabeln where hanzi not in (select wort from wort_info) order by id desc"):
        if CJK.search(v["hanzi"]) and len(v["hanzi"]) <= 8:
            info_anstossen(v["hanzi"])          # Vokabeln vorab erklären lassen (einmalig, im Hintergrund)


def _beispiele(w, n=5):
    like = f"%{w}%"
    rows = A.q("""select hanzi, pinyin, de, 'buch' quelle from saetze where quelle='buch' and hanzi like ?
                  union all select z.hanzi, z.pinyin, z.de, 'dialog' from dialogzeilen z where z.hanzi like ?""", (like, like))
    rows += A.q("""select hanzi, pinyin, de, quelle from saetze where quelle='tatoeba' and hanzi like ? and de!=''
                   order by unbekannt, abs(length(hanzi) - 9) limit 40""", (like,))
    out, gesehen = [], set()
    for s in rows:
        if s["hanzi"] in gesehen or len(s["hanzi"]) > 30:
            continue
        gesehen.add(s["hanzi"])
        out.append({"hanzi": s["hanzi"], "pinyin": s["pinyin"], "de": s["de"], "quelle": s["quelle"]})
    buch = [s for s in out if s["quelle"] != "tatoeba"][:2]
    return (buch + [s for s in out if s["quelle"] == "tatoeba"])[:n]


def zeichen_details(w):
    _mmh_laden()
    w = "".join(c for c in w if CJK.match(c))[:8]
    if not w:
        return {"fehler": "keine Zeichen"}
    vok = A.q("select id, hanzi, pinyin, de from vokabeln where hanzi=?", (w,), True)
    nach = A.nachschlagen(w)
    ki = _info_cache(w)
    if ki is None:
        info_anstossen(w, vorne=True)
    ki_z = (ki or {}).get("zeichen", {})
    silben = _wort_silben(w)
    zeichen = []
    for i, c in enumerate(w):
        m = _mmh.get(c, {})
        et = m.get("etymology") or {}
        zerl = m.get("decomposition", "")
        teile = [t for t in dict.fromkeys(zerl) if CJK.match(t) and t != c]
        herkunft = None
        if et.get("type"):
            herkunft = {"typ": HERKUNFT_TYP.get(et["type"], et["type"]), "hint_en": et.get("hint", ""),
                        "sinn": et.get("semantic"), "laut": et.get("phonetic"),
                        "sinn_de": _kurz_de(et["semantic"]) if et.get("semantic") else "",
                        "laut_py": A.nachschlagen(et["phonetic"])["pinyin"] if et.get("phonetic") else ""}
        woerter = [{"hanzi": x["hanzi"], "pinyin": x["pinyin"], "de": x["de"]}
                   for x in A.q("select hanzi, pinyin, de from vokabeln where hanzi like ? and hanzi!=? and de!='' "
                                "order by length(hanzi) limit 6", (f"%{c}%", w))]
        zeichen.append({
            "z": c, "pinyin": silben[i] if silben else A.nachschlagen(c)["pinyin"],
            "pinyin_einzeln": A.nachschlagen(c)["pinyin"],
            "de": _kurz_de(c) or (ki_z.get(c) or {}).get("de", ""),
            "en": A.nachschlagen(c)["en"] or m.get("definition", ""),
            "herkunft_de": (ki_z.get(c) or {}).get("herkunft", ""),
            "herkunft": herkunft, "radikal": m.get("radical") if m.get("radical") != c else None,
            "radikal_de": _kurz_de(m.get("radical") or "") if m.get("radical") != c else "",
            "teile": [{"z": t, "de": _kurz_de(t), "en": (_mmh.get(t) or {}).get("definition", "")} for t in teile],
            "striche": _striche(c), "woerter": woerter})
    return {"wort": w, "pinyin": (vok or {}).get("pinyin") or nach["pinyin"], "de": (vok or {}).get("de", ""),
            "en": nach["en"], "vok_id": (vok or {}).get("id"),
            "audio": audio(w), "zeichen": zeichen, "saetze": _beispiele(w),
            "gebrauch": (ki or {}).get("gebrauch", ""), "merkhilfe": (ki or {}).get("merkhilfe", ""),
            "ki_ausstehend": ki is None}


@route("GET", "/api/zeichen")
def api_zeichen(r, qs, d):
    return zeichen_details(qs.get("w", [""])[0])
