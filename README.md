# 汉字 Hanzi – Chinesisch-Lern-App

Mein eigener Vokabel- und Übungstrainer für Chinesisch. Ich hab ihn gebaut, weil mir Anki allein nicht gereicht hat: Er soll Vokabeln aus meinen Hausaufgaben übernehmen, die Aussprache abspielen und gezielt Töne, Schreiben und Grammatik üben.

![Hanzi auf Breitbild-Monitor, iPad und Handy](docs/geraete.png)

**Auf dem Handy**

| Blitz-Modus | Schreiben | Statistik | Vokabeln |
| --- | --- | --- | --- |
| ![Blitz-Modus](docs/handy-blitz.png) | ![Strichfolge schreiben](docs/handy-schreiben.png) | ![Statistik](docs/handy-stats.png) | ![Vokabelliste](docs/handy-vokabeln.png) |

**Auf iPad und Desktop**

| iPad: Strichfolge | Desktop: Vokabeln |
| --- | --- |
| ![Schreiben auf dem iPad](docs/ipad-schreiben.png) | ![Vokabeln am Desktop](docs/desktop-vokabeln.png) |

*Alle Bilder mit Demo-Vokabeln und erfundenen Lernzahlen.*

## Funktionen

- **Vokabeln**: Pinyin wird automatisch aus dem freien Wörterbuch CC-CEDICT ergänzt. Audio entsteht per Text-to-Speech, die deutsche Bedeutung schlägt optional ein lokales Sprachmodell vor.
- **Übungstypen**: Töne, Hören, Schreiben (Strichreihenfolge mit Hanzi Writer), Zeichen wählen, Zuordnen, Lückentext, Sätze ordnen, Grammatik-Regelkarten, Zählwörter, Ton-Sandhi und ein Blitz-Modus.
- **Beispielsätze**: rund 19.000 Satzpaare Chinesisch–Deutsch von Tatoeba.
- **Zeichen-Details**: Zerlegung und Herkunft (makemeahanzi), Strichzahl und Beispielsätze.
- **Hausaufgaben**: Fotos oder PDFs hochladen, ein lokales Bild-Modell (über Ollama) liest die Vokabeln heraus und schlägt sie zum Übernehmen vor.
- **Anki-Abgleich** in beide Richtungen (`hanzi.py`), dazu Desktop-Popups unter Linux und Windows (AutoHotkey) für kurze Wiederholungen nebenbei.
- **Statistik**: Trefferquote pro Vokabel und Übungstyp, Tagesplan.

## Aufbau

```
Browser (static/app.html + lernen.js + zeichen.js, ohne Framework)
        │  JSON-API
        ▼
app.py   – HTTP-Server (Python-Standardbibliothek), Vokabeln, Kurse, Hausaufgaben, Hintergrund-Jobs
lernen.py – Aufgabengenerator, Lektionen, Tatoeba-Import, Zeichen-Infos
        │
        ├── SQLite (/data/hanzi.db)
        ├── edge-tts (Audio)
        └── Ollama (optional: Bedeutungen, Texterkennung aus Fotos, Erklärungen)
```

- Keine externen Python-Webframeworks: Routing über einen kleinen `@route`-Dekorator, Server ist `ThreadingHTTPServer`.
- Langsame Arbeit (Audio, KI) läuft in einer Job-Warteschlange in einem eigenen Thread, damit die Oberfläche schnell bleibt.
- Läuft auf meinem Linux-Server im Docker-Container.

## Lokal starten

Voraussetzung: Docker mit Compose. Ollama ist optional, ohne Ollama fehlen nur die KI-Funktionen.

```bash
mkdir -p data
docker compose up -d --build
python3 beispiel/demo_vokabeln.py      # ein paar Anfänger-Vokabeln anlegen
```

Danach http://localhost:8095 öffnen.

## Tech-Stack

Python · SQLite · JavaScript (Vanilla) · Docker · Ollama (lokale KI) · edge-tts

## Daten und Lizenzen

Wörterbuch [CC-CEDICT](https://cc-cedict.org/) (CC BY-SA 4.0), Sätze von [Tatoeba](https://tatoeba.org/) (CC BY 2.0 FR), Zeichen-Zerlegung [makemeahanzi](https://github.com/skishore/makemeahanzi), Strichdaten [Hanzi Writer](https://hanziwriter.org/) (MIT / Arphic Public License). Die Daten werden beim Bauen des Images heruntergeladen und sind nicht im Repository enthalten.
