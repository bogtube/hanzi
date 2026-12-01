#!/usr/bin/env python3
"""Hanzi-Immersion: Vokabeln aus dem Anki-Deck als Popup / Sperrbildschirm-Bild.

  hanzi.py popup [zeichen|quiz]   Vokabel-Popup (ohne Argument: zufälliger Modus)
  hanzi.py liste                  Alle Vokabeln + Statistik anzeigen
  hanzi.py fehlend                Karten ohne deutsche Bedeutung
  hanzi.py bilder                 Sperrbildschirm-Bilder + Server-Sync (täglich per Timer)
  hanzi.py sync                   Vokabeln/Audio/Code auf den Server schieben
"""
import html, json, os, random, re, shutil, sqlite3, subprocess, sys, time, unicodedata
from pathlib import Path

ANKI_DB = Path.home() / ".local/share/Anki2/User 1/collection.anki2"
DECK = "China"
DATA = Path.home() / ".local/share/hanzi"
BEDEUTUNGEN = DATA / "bedeutungen.json"
CACHE = DATA / "vokabeln-cache.json"
STATS = DATA / "statistik.json"

# ---------------------------------------------------------------- Daten


def _clean(s):
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _key(s):
    return re.sub(r"[\s?？.。…]", "", s)


def anki_karten():
    """Liest das Deck nur lesend. Fällt auf den Cache zurück, falls Anki sperrt."""
    try:
        con = sqlite3.connect(f"file:{ANKI_DB}?mode=ro", uri=True, timeout=2)
        # decks.name hat Ankis eigene Kollation -> Namen in Python vergleichen
        dids = [i for i, n in con.execute("select id, name from decks") if n == DECK]
        rows = con.execute(
            f"""select distinct n.flds from notes n join cards c on c.nid = n.id
                where c.did in ({",".join("?" * len(dids))})""", dids).fetchall()
        con.close()
        karten = []
        for (flds,) in rows:
            f = flds.split("\x1f")
            hz, back = _clean(f[0]), _clean(re.split(r"<br\s*/?>", f[1], maxsplit=1)[0] if len(f) > 1 else "")
            if not hz:
                continue
            py = re.sub(r"\s+\d+$", "", back).strip()
            karten.append({"hanzi": hz, "pinyin": py})
        CACHE.write_text(json.dumps(karten, ensure_ascii=False, indent=1))
        return karten
    except Exception:
        return json.loads(CACHE.read_text()) if CACHE.exists() else []


def vokabeln_anki():
    """Anki-Karten + lokale Bedeutungen (alter Weg, nur noch für den Import zum Server)."""
    bed = {_key(k): v for k, v in json.loads(BEDEUTUNGEN.read_text()).items() if not k.startswith("_")}
    out = []
    for k in anki_karten():
        b = bed.get(_key(k["hanzi"]), {})
        out.append({**k, "de": b.get("de"), "quiz": b.get("quiz", True) and bool(b.get("de"))})
    return out


SERVER_CACHE = DATA / "vokabeln-server.json"


def vokabeln():
    """Vokabeln aus der Server-Datenbank (Web-App); offline: letzte Kopie, notfalls Anki."""
    try:
        vs = [{k: v.get(k) for k in ("hanzi", "pinyin", "de", "quiz", "audio")} for v in _api("GET", "/api/vokabeln", timeout=3)]
        if vs:
            SERVER_CACHE.write_text(json.dumps(vs, ensure_ascii=False))
            return vs
    except Exception:
        pass
    if SERVER_CACHE.exists():
        return json.loads(SERVER_CACHE.read_text())
    return vokabeln_anki()


# Gemeinsame Statistik liegt auf dem Server (Adresse per HANZI_URL).
# Auf dem Server selbst (HANZI_SERVER=1) wird nur die lokale Datei benutzt.
SERVER_URL = os.environ.get("HANZI_URL", "http://localhost:8095")
AUF_SERVER = bool(os.environ.get("HANZI_SERVER"))
WARTESCHLANGE = DATA / "warteschlange.json"


def _api(methode, pfad, daten=None, timeout=1.5):
    import urllib.request
    req = urllib.request.Request(SERVER_URL + pfad, method=methode,
                                 data=json.dumps(daten).encode() if daten is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _stats_lokal():
    try:
        return json.loads(STATS.read_text())
    except Exception:
        return {}


def stats_laden():
    """Server-Statistik (und lokale Kopie davon); offline: lokale Datei."""
    if not AUF_SERVER:
        try:
            _warteschlange_senden()
            s = _api("GET", "/api/statistik")
            STATS.write_text(json.dumps(s, ensure_ascii=False, indent=1))
            return s
        except Exception:
            pass
    return _stats_lokal()


def stats_lokal_speichern(hanzi, richtig):
    s = _stats_lokal()
    e = s.setdefault(hanzi, {"richtig": 0, "falsch": 0})
    e["richtig" if richtig else "falsch"] += 1
    e["zuletzt"] = int(time.time())
    STATS.write_text(json.dumps(s, ensure_ascii=False, indent=1))


def _warteschlange_senden():
    if WARTESCHLANGE.exists():
        liste = json.loads(WARTESCHLANGE.read_text())
        _api("POST", "/api/ergebnisse", {"liste": liste})
        WARTESCHLANGE.unlink()


def stats_speichern(hanzi, richtig):
    stats_lokal_speichern(hanzi, richtig)
    if AUF_SERVER:
        return
    try:
        _api("POST", "/api/ergebnis", {"hanzi": hanzi, "richtig": richtig})
    except Exception:   # offline -> später nachreichen
        liste = json.loads(WARTESCHLANGE.read_text()) if WARTESCHLANGE.exists() else []
        liste.append({"hanzi": hanzi, "richtig": richtig})
        WARTESCHLANGE.write_text(json.dumps(liste, ensure_ascii=False))


def auswahl(vs):
    """Falsch beantwortete Wörter kommen öfter, gerade gezeigte seltener."""
    s, now = stats_laden(), time.time()
    def gewicht(v):
        e = s.get(v["hanzi"], {})
        w = 1 + 2 * e.get("falsch", 0) - 0.3 * e.get("richtig", 0)
        if now - e.get("zuletzt", 0) < 3 * 3600:
            w *= 0.2
        return max(w, 0.3)
    return random.choices(vs, weights=[gewicht(v) for v in vs])[0]

# ---------------------------------------------------------------- Pinyin-Vergleich

TONE_MARKS = {"̄": 1, "́": 2, "̌": 3, "̀": 4}


def pinyin_form(s):
    """-> (Buchstaben, Tonfolge). 'dōngxi' und 'dong1xi5' ergeben ('dongxi', [1])."""
    s = unicodedata.normalize("NFD", s.lower().replace("u:", "ü").replace("v", "ü"))
    letters, tones = [], []
    for ch in s:
        if ch in TONE_MARKS:
            tones.append(TONE_MARKS[ch])
        elif ch in "1234":
            tones.append(int(ch))
        elif ch.isalpha() or ch == "̈":
            letters.append(ch)
    return unicodedata.normalize("NFC", "".join(letters)), tones


def pruefen(antwort, v):
    """-> 'richtig' | 'ton' (Silben richtig, Töne falsch/fehlen) | 'falsch'"""
    a = antwort.strip()
    if not a:
        return "falsch"
    alternativen_hz = [_key(x) for x in v["hanzi"].split("/")]
    if re.search(r"[一-鿿]", a):
        return "richtig" if _key(a) in alternativen_hz else "falsch"
    al, at = pinyin_form(a)
    for p in v["pinyin"].split("/"):
        pl, pt = pinyin_form(p)
        if al == pl:
            return "richtig" if at == pt else "ton"
    return "falsch"

# ---------------------------------------------------------------- Popup


def darf_stoeren():
    if subprocess.run(["pgrep", "-x", "slock"], capture_output=True).returncode == 0:
        return False
    try:  # Vollbild (z.B. Spiel) -> nicht stören
        aw = subprocess.run(["xprop", "-root", "_NET_ACTIVE_WINDOW"], capture_output=True, text=True).stdout.split()[-1]
        st = subprocess.run(["xprop", "-id", aw, "_NET_WM_STATE"], capture_output=True, text=True).stdout
        return "FULLSCREEN" not in st
    except Exception:
        return True


def primaer_monitor():
    """-> (x, y, w, h) des Hauptbildschirms (dwm-Monitor bei +0+0)."""
    try:
        out = subprocess.run(["xrandr", "--listactivemonitors"], capture_output=True, text=True).stdout
        mons = re.findall(r"(\d+)/\d+x(\d+)/\d+\+(\d+)\+(\d+)", out)
        w, h, x, y = map(int, min(mons, key=lambda m: (int(m[2]), int(m[3]))))
        return x, y, w, h
    except Exception:
        return 0, 0, 1920, 1080


# ---------------------------------------------------------------- Aussprache

AUDIO = Path.home() / ".cache/hanzi/audio"
STIMME = "zh-CN-XiaoxiaoNeural"


def _tts_text(v):
    return re.sub(r"\s*/\s*", "，", v["hanzi"].replace("...", "").replace("…", "")).strip()


def audio_datei(v):
    """mp3 aus dem Cache; beim ersten Mal per edge-tts erzeugt (nur das Wort geht raus)."""
    import hashlib
    AUDIO.mkdir(parents=True, exist_ok=True)
    text = _tts_text(v)
    f = AUDIO / (hashlib.sha1(f"{STIMME}:{text}".encode()).hexdigest()[:16] + ".mp3")
    if not f.exists():
        tts = shutil.which("edge-tts") or str(Path.home() / ".local/bin/edge-tts")
        tmp = f.with_suffix(".tmp.mp3")
        r = subprocess.run([tts, "--voice", STIMME, "--rate=-15%", "--text", text, "--write-media", str(tmp)],
                           capture_output=True, timeout=30)
        if r.returncode != 0 or not tmp.exists():
            return None
        tmp.rename(f)
    return f


def abspielen(v):
    import threading
    def los():
        f = audio_datei(v)
        if f:
            subprocess.run(["mpv", "--no-video", "--really-quiet", str(f)])
    threading.Thread(target=los, daemon=True).start()


def audio_vorladen():
    for v in vokabeln():
        try:
            audio_datei(v)
        except Exception:
            pass

# ---------------------------------------------------------------- Popup (dwm-Look)

# Farben/Schrift wie ~/.sources/dwm/config.h
GRAY1, GRAY2, GRAY3, GRAY4, SEL = "#222222", "#444444", "#bbbbbb", "#eeeeee", "#DD7230"
MONO = "JetBrainsMono Nerd Font Mono"
CJK = "Noto Sans CJK SC"


def alte_popups_schliessen():
    """Beendet andere laufende Popups (Super+M ersetzt das offene)."""
    import signal
    ich = {os.getpid(), os.getppid()}
    for d in Path("/proc").iterdir():
        if not d.name.isdigit() or int(d.name) in ich:
            continue
        try:
            arg = (d / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if any(a.endswith(b"hanzi.py") for a in arg) and b"popup" in arg and arg[0].endswith((b"python", b"python3")):
            try:
                os.kill(int(d.name), signal.SIGTERM)
            except OSError:
                pass


def popup(modus=None):
    import tkinter as tk
    alte_popups_schliessen()
    vs = vokabeln()
    if not vs:
        sys.exit("Keine Vokabeln gefunden.")
    quizbar = [v for v in vs if v["quiz"]]
    if modus is None:
        modus = random.choice(["zeichen", "quiz"])
    if modus == "quiz" and not quizbar:
        modus = "zeichen"
    v = auswahl(quizbar if modus == "quiz" else vs)

    root = tk.Tk(className="hanzi-popup")
    root.overrideredirect(True)          # kein WM-Rahmen -> dwm klaut keinen Fokus
    root.attributes("-topmost", True)
    root.configure(bg=SEL, padx=1, pady=1)  # 1px Rahmen in SchemeSel-Farbe
    win = tk.Frame(root, bg=GRAY1)
    win.pack(fill="both", expand=True)

    def schliessen(*_):
        root.destroy()

    manuell = not os.environ.get("HANZI_TIMER")   # per Super+M gestartet -> Übungsmodus

    def weiter(*_):
        """Nächste Vokabel im selben Modus (Übungsrunde)."""
        root.destroy()
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), "popup"] + sys.argv[2:3])

    def lbl(parent, text="", size=10, fg=GRAY3, bg=GRAY1, font=MONO, **kw):
        return tk.Label(parent, text=text, font=(font, size), fg=fg, bg=bg, **kw)

    def knopf(parent, text, cmd, side="left"):
        """dmenu-artig: [text], beim Drüberfahren in SEL invertiert."""
        k = lbl(parent, f" {text} ", 10, cursor="hand2")
        k.bind("<Enter>", lambda e: k.config(bg=SEL, fg=GRAY4))
        k.bind("<Leave>", lambda e: k.config(bg=GRAY1, fg=GRAY3))
        k.bind("<Button-1>", lambda e: cmd())
        k.pack(side=side)
        return k

    # --- Leiste oben wie die dwm-Bar
    bar = tk.Frame(win, bg=GRAY1)
    bar.pack(fill="x")
    lbl(bar, " 汉字 ", 10, fg=GRAY4, bg=SEL, font=CJK).pack(side="left")
    lbl(bar, " " + ("was heißt das?" if modus == "zeichen" else "schreib auf chinesisch")).pack(side="left")
    knopf(bar, "x", schliessen, side="right")
    tk.Frame(win, bg=GRAY2, height=1).pack(fill="x")

    body = tk.Frame(win, bg=GRAY1, padx=20, pady=12)
    body.pack(fill="both", expand=True)
    loesung = tk.Frame(body, bg=GRAY1)
    unten = tk.Frame(win, bg=GRAY1)
    hinweis = lbl(unten, "", 9, fg=GRAY2)

    def loesung_zeigen(zeige_hanzi=False):
        if zeige_hanzi:
            lbl(loesung, v["hanzi"], 56, fg=GRAY4, font=CJK).pack()
        lbl(loesung, v["pinyin"], 22, fg=SEL).pack()
        if v["de"]:
            lbl(loesung, v["de"], 12, wraplength=380).pack(pady=(2, 0))
        loesung.pack(pady=(6, 0))
        knopf(unten, "♪ anhören", lambda: abspielen(v))
        root.bind("p", lambda e: abspielen(v))
        if manuell:
            knopf(unten, "w weiter", weiter)
            root.bind("w", weiter)

    def fusszeile(text):
        hinweis.config(text=text)
        hinweis.pack(side="right", padx=4)

    if modus == "zeichen":
        lbl(body, v["hanzi"], 80, fg=GRAY4, font=CJK).pack()

        def bewerten(ok):
            stats_speichern(v["hanzi"], ok)
            weiter() if manuell else schliessen()

        def zeigen(*_):
            for w in unten.winfo_children():
                w.pack_forget()
            loesung_zeigen()
            knopf(unten, "y wusste ich", lambda: bewerten(True))
            knopf(unten, "n nicht gewusst", lambda: bewerten(False))
            root.bind("y", lambda e: bewerten(True))
            root.bind("n", lambda e: bewerten(False))
            root.unbind("<space>")
            fusszeile("p y n w esc" if manuell else "p y n esc")
            root.after(10, platzieren)
            root.after(60_000, schliessen)

        knopf(unten, "lösung", zeigen)
        root.bind("<space>", zeigen)
        fusszeile("space esc")
    else:
        lbl(body, v["de"], 20, fg=GRAY4, wraplength=400).pack(pady=(4, 8))
        zeile = tk.Frame(body, bg=GRAY2, padx=1, pady=1)
        zeile.pack(fill="x")
        innen = tk.Frame(zeile, bg=GRAY1)
        innen.pack(fill="x")
        lbl(innen, ">", 14, fg=SEL).pack(side="left", padx=(6, 0))
        eingabe = tk.Entry(innen, font=(CJK, 20), width=12, bg=GRAY1, fg=GRAY4, insertbackground=GRAY4,
                           relief="flat", highlightthickness=0, disabledbackground=GRAY1, disabledforeground=GRAY3)
        eingabe.pack(side="left", fill="x", expand=True, padx=6, pady=2)
        eingabe.bind("<FocusIn>", lambda e: zeile.config(bg=SEL))
        eingabe.bind("<FocusOut>", lambda e: zeile.config(bg=GRAY2))
        eingabe.bind("<Button-1>", lambda e: eingabe.focus_force())
        ergebnis = lbl(body, "", 11)
        fusszeile("ni3hao3 / nǐhǎo / 你好  enter")

        def pruef(*_):
            r = pruefen(eingabe.get(), v)
            stats_speichern(v["hanzi"], r == "richtig")
            text, fg, bg = {"richtig": (" richtig ", GRAY4, SEL), "ton": (" fast – töne prüfen ", GRAY1, GRAY3),
                            "falsch": (" falsch ", GRAY4, GRAY2)}[r]
            ergebnis.config(text=text, fg=fg, bg=bg)
            ergebnis.pack(pady=(10, 0))
            eingabe.config(state="disabled")
            root.focus_force()
            if manuell:
                root.after(300, lambda: root.bind("<Return>", weiter))
            loesung_zeigen(zeige_hanzi=True)
            fusszeile("p enter=weiter esc" if manuell else "p esc")
            root.after(10, platzieren)
            root.after(20_000 if r != "richtig" else 10_000, schliessen)

        eingabe.bind("<Return>", pruef)

    unten.pack(fill="x", padx=12, pady=(0, 8))
    root.bind("<Escape>", schliessen)
    root.after(120_000, schliessen)

    # oben rechts unter der dwm-Bar, wächst nach unten; bleibt rechts bündig wenn es breiter wird
    mx, my, mw, mh = primaer_monitor()
    BAR, ABSTAND = 20, 10
    root.minsize(380, 0)

    def platzieren(*_, rand=0):
        root.update_idletasks()
        w = max(root.winfo_reqwidth(), 380) + 2 * rand
        root.geometry(f"+{mx + mw - w - ABSTAND}+{my + BAR + ABSTAND}")
        root.lift()

    platzieren()
    # dwm gibt Fokus nur an Fenster, die es verwaltet. Deshalb: erst rahmenlos (klaut nichts),
    # zum Tippen an dwm übergeben -> schwebendes Dialogfenster mit dwm-Rahmen und Fokus.
    verwaltet = [False]

    def fokus():
        root.focus_force()
        if modus == "quiz" and str(eingabe.cget("state")) == "normal":
            eingabe.focus_set()

    def an_dwm_uebergeben(*_):
        if verwaltet[0]:
            return
        verwaltet[0] = True
        root.withdraw()
        root.overrideredirect(False)
        root.attributes("-type", "dialog")      # dwm lässt Dialoge schweben
        root.title("汉字")
        root.configure(padx=0, pady=0)          # Rahmen kommt jetzt von dwm (SchemeSel)
        root.update_idletasks()
        platzieren(rand=1)
        root.deiconify()
        root.after(120, fokus)

    if manuell:   # Super+M -> sofort tippen können
        root.after(30, an_dwm_uebergeben)
    else:
        root.bind_all("<Button-1>", an_dwm_uebergeben, add="+")
    root.mainloop()

# ---------------------------------------------------------------- Sperrbildschirm

BILDER = DATA / "sperrbildschirm"
SERVER_ZIEL = "server:docker/dashboard/Code/hanzi/"
HANDY_W, HANDY_H = 1080, 2400   # Nothing Phone (1)
TAGE_VORAUS = 14


def bild_rendern(v, pfad):
    from PIL import Image, ImageDraw, ImageFont
    cjk = "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"
    sans = "/usr/share/fonts/noto/NotoSans-Regular.ttf"
    SC = 2  # Index von "Noto Sans CJK SC" in der .ttc

    img = Image.new("RGB", (HANDY_W, HANDY_H), "#0b0b10")
    d = ImageDraw.Draw(img)
    # dezenter Verlauf
    for y in range(HANDY_H):
        t = y / HANDY_H
        d.line([(0, y), (HANDY_W, y)], fill=(int(11 + 14 * t), int(11 + 8 * t), int(16 + 26 * t)))

    hz = v["hanzi"].replace("...", "…")
    groesse = 520 if len(hz) == 1 else 400 if len(hz) == 2 else max(140, int(900 / len(hz)))
    while True:
        f_hz = ImageFont.truetype(cjk, groesse, index=SC)
        if d.textlength(hz, font=f_hz) <= HANDY_W - 120:
            break
        groesse -= 10
    cy = int(HANDY_H * 0.47)   # Mitte, unter der Sperrbildschirm-Uhr
    d.text((HANDY_W / 2, cy), hz, font=f_hz, fill="#f2f2f7", anchor="mm")

    f_py = ImageFont.truetype(sans, 96)
    f_de = ImageFont.truetype(sans, 56)
    unten = cy + groesse // 2 + 110
    d.text((HANDY_W / 2, unten), v["pinyin"], font=f_py, fill="#89b4fa", anchor="mm")
    if v["de"]:
        d.text((HANDY_W / 2, unten + 110), v["de"], font=f_de, fill="#9a9ab0", anchor="mm")
    img.save(pfad, optimize=True)


def bilder_erzeugen(neu=False):
    """Erzeugt je ein Bild für heute + 13 Tage (bestehende bleiben, damit 'heute' stabil ist)
    und lädt sie auf den Server. Lädt nebenbei die Aussprache aller Wörter in den Cache."""
    audio_vorladen()
    import datetime
    BILDER.mkdir(parents=True, exist_ok=True)
    vs = vokabeln()
    heute = datetime.date.today()
    for alt in BILDER.glob("*.png"):          # alte Tage aufräumen
        if alt.stem < (heute - datetime.timedelta(days=3)).isoformat():
            alt.unlink()
    belegt = {json.loads(p.read_text())["hanzi"] for p in BILDER.glob("*.json")}
    for i in range(TAGE_VORAUS):
        tag = (heute + datetime.timedelta(days=i)).isoformat()
        png, meta = BILDER / f"{tag}.png", BILDER / f"{tag}.json"
        if png.exists() and not (neu and i > 0):
            continue
        frei = [v for v in vs if v["hanzi"] not in belegt] or vs
        v = auswahl(frei)
        belegt.add(v["hanzi"])
        bild_rendern(v, png)
        meta.write_text(json.dumps(v, ensure_ascii=False))
    for alt in BILDER.glob("*.json"):
        if not (BILDER / f"{alt.stem}.png").exists():
            alt.unlink()
    r = subprocess.run(["rsync", "-a", "--delete", "--include=*.png", "--exclude=*.json",
                        "--exclude=heute.php", f"{BILDER}/", SERVER_ZIEL], capture_output=True, text=True, timeout=60)
    print("Upload ok" if r.returncode == 0 else f"Upload fehlgeschlagen: {r.stderr.strip()}")

# ---------------------------------------------------------------- Server-Sync

SERVER_DIR = "server:docker/hanzi/"


def anki_hinzufuegen(neue):
    """Neue Vokabeln aus der Web-App als Karten ins Anki-Deck (nur wenn Anki geschlossen ist)."""
    if subprocess.run(["pgrep", "-f", "(^|/)anki( |$)"], capture_output=True).stdout.strip():
        print("Anki läuft – neue Karten kommen beim nächsten Sync.")
        return []
    import datetime
    backup = ANKI_DB.with_name(f"collection.backup-{datetime.date.today()}.anki2")
    if not backup.exists():
        shutil.copy2(ANKI_DB, backup)
    from anki.collection import Collection
    col = Collection(str(ANKI_DB))
    try:
        deck = col.decks.id(DECK)
        modell = col.models.by_name("Basic") or col.models.current()
        ok = []
        for v in neue:
            n = col.new_note(modell)
            n.fields[0] = v["hanzi"]
            n.fields[1] = html.escape(v["pinyin"]) + ("<br>" + html.escape(v["de"]) if v.get("de") else "")
            col.add_note(n, deck)
            ok.append(v["id"])
        return ok
    finally:
        col.close()


def server_sync():
    """Anki -> Server (Import), Server -> Anki (neue Web-App-Vokabeln), Code deployen."""
    try:
        r = _api("POST", "/api/anki/import", {"karten": vokabeln_anki()}, timeout=30)
        print(f"Anki -> Server: {r['neu']} neue")
        neue = _api("GET", "/api/anki/export", timeout=10)
        if neue:
            ok = anki_hinzufuegen(neue)
            if ok:
                _api("POST", "/api/anki/markiert", {"ids": ok}, timeout=10)
            print(f"Server -> Anki: {len(ok)} neue Karten")
    except Exception as e:
        print("Anki-Abgleich fehlgeschlagen:", e)
    hier = Path(__file__).resolve().parent
    r = subprocess.run(["rsync", "-a", "--exclude=data", str(hier / "hanzi.py"), f"{hier}/server/", SERVER_DIR],
                       capture_output=True, text=True, timeout=120)
    print("Code-Sync ok" if r.returncode == 0 else f"Code-Sync fehlgeschlagen: {r.stderr.strip()}")
    return r.returncode == 0

# ---------------------------------------------------------------- CLI


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "popup"
    if cmd == "popup":
        modus = sys.argv[2] if len(sys.argv) > 2 else None
        if os.environ.get("HANZI_TIMER") and not darf_stoeren():
            return
        popup(modus)
    elif cmd == "liste":
        s = stats_laden()
        for v in vokabeln():
            e = s.get(v["hanzi"], {})
            print(f"{v['hanzi']:<10}\t{v['pinyin']:<16}\t{v['de'] or '—'}\t✓{e.get('richtig',0)} ✗{e.get('falsch',0)}")
    elif cmd == "fehlend":
        for v in vokabeln():
            if not v["de"]:
                print(v["hanzi"], v["pinyin"])
    elif cmd == "bilder":
        bilder_erzeugen(neu="--neu" in sys.argv)
        server_sync()
    elif cmd == "sync":
        server_sync()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
