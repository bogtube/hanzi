"use strict";
// 汉字 – Übungstypen, Buch-Lektionen, Dialoge, Regelkarten. Nutzt h(), api(), spiel(), store, toast() aus app.html.

const UEB_TYPEN = [["mix", "mix"], ["vokabeln", "vokabeln"], ["bedeutung", "bedeutung"], ["ton", "töne"], ["hoeren", "hören"], ["schreiben", "schreiben"],
  ["pinyin_zeichen", "zeichen wählen"], ["zuordnen", "zuordnen"], ["luecke", "lücke"], ["ordnen", "ordnen"], ["grammatik", "grammatik"]];
const TYP_TITEL = { baustein: "sag auf chinesisch", pinyin: "schreib das pinyin", frei: "freie aufgabe", bedeutung: "was passt?", ton: "welche töne hörst du?", hoeren: "hör zu", schreiben: "schreib das zeichen", pinyin_zeichen: "welches zeichen ist das?",
  luecke: "fülle die lücke", ordnen: "bring die wörter in die richtige reihenfolge", sandhi: "wie spricht man es aus?",
  zaehlwort: "welches zählwort passt?", zuordnen: "was gehört zusammen?", pinyinregel: "pinyin-regel", vokabel: "vokabel" };
const TYP_KURZ = { baustein: "造句", pinyin: "拼音", frei: "作业", rueckblick: "复习", bedeutung: "词义", ton: "声调", hoeren: "听", schreiben: "写", pinyin_zeichen: "拼音", luecke: "填空",
  ordnen: "排序", zuordnen: "连线", sandhi: "变调", zaehlwort: "量词", pinyinregel: "拼写", vokabel: "生词", grammatik: "语法" };

// ---------------------------------------------------------------- Spaß: Vibration, Töne, Konfetti
let audioCtx = null;
function piep(ok) {
  if (!store.get("sfx", true)) return;
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const t = audioCtx.currentTime, o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.type = "square"; o.connect(g); g.connect(audioCtx.destination);
    const f = ok ? [660, 990] : [220, 160];
    o.frequency.setValueAtTime(f[0], t); o.frequency.setValueAtTime(f[1], t + 0.07);
    g.gain.setValueAtTime(0.045, t); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
    o.start(t); o.stop(t + 0.2);
  } catch (e) {}
}
function brumm(ok) { try { navigator.vibrate && navigator.vibrate(ok ? 12 : [30, 40, 30]); } catch (e) {} }
function schwebText(el, text) {
  const r = el.getBoundingClientRect();
  const f = h("div", { class: "float", style: `left:${r.left + r.width / 2 - 20}px;top:${r.top}px` }, text);
  document.body.append(f); setTimeout(() => f.remove(), 950);
}
const KONFETTI = "好棒对赞牛酷加油汉字中文学".split("");
function konfetti(n = 18) {
  const w = innerWidth, hgt = innerHeight;
  for (let i = 0; i < n; i++) {
    const k = h("div", { class: "konfetti", style: `left:${w / 2}px;top:${hgt * 0.35}px;--dx:${(Math.random() - 0.5) * w * 0.9}px;` +
      `--dy:${Math.random() * hgt * 0.6 - hgt * 0.15}px;--rot:${(Math.random() - 0.5) * 720}deg;font-size:${16 + Math.random() * 22}px` },
      KONFETTI[Math.floor(Math.random() * KONFETTI.length)]);
    document.body.append(k); setTimeout(() => k.remove(), 1300);
  }
}

function spielWarte(name) {
  return new Promise(res => {
    if (!name) return res();
    const a = $("#audio"); a.src = "/audio/" + encodeURIComponent(name);
    const fertig = () => { a.removeEventListener("ended", fertig); a.removeEventListener("error", fertig); res(); };
    a.addEventListener("ended", fertig); a.addEventListener("error", fertig);
    a.play().catch(fertig);
  });
}
const warte = ms => new Promise(r => setTimeout(r, ms));
function regelLink(r) { return r ? h("a", { class: "k klein", href: "#/buch/regel/" + r.id }, "regel: " + r.titel) : null; }

// ---------------------------------------------------------------- Üben (Typ-Leiste + Filter)
let lektionenCache = null;
async function seiteUeben(v, _, qs) {
  const st = store.get("ueb2", { typ: "mix", filter: "" });
  if (qs.get("kurs")) st.filter = "k" + qs.get("kurs");
  if (qs.get("lektion")) st.filter = "l" + qs.get("lektion");
  if (qs.get("typ")) st.typ = qs.get("typ");
  lektionenCache = await api("GET", "/api/lektionen");
  const leiste = h("div", { class: "chips" });
  const filter = h("select", { onchange: e => { st.filter = e.target.value; speichern(); laden(); } },
    h("option", { value: "" }, "alle"), h("option", { value: "s" }, "nur schwache (vokabeln)"),
    lektionenCache.map(l => h("option", { value: "l" + l.id }, `lektion ${l.nr ?? ""} · ${l.titel}`)),
    (kurseCache || []).map(k => h("option", { value: "k" + k.id }, "kurs " + datumText(k.datum) + (k.thema ? " · " + k.thema : ""))));
  filter.value = st.filter;
  const platz = h("div");
  const speichern = () => store.set("ueb2", st);
  function leisteZeichnen() {
    leiste.replaceChildren(...UEB_TYPEN.map(([t, txt]) => h("button", { class: "k" + (st.typ === t ? " an" : ""),
      onclick: () => { st.typ = t; speichern(); leisteZeichnen(); laden(); } }, txt)));
  }
  function laden() {
    tastenHandler = null;
    filter.style.display = st.typ === "vokabeln" ? "none" : "";   // Vokabel-Modus hat eigenen Filter
    if (st.typ === "vokabeln") {
      store.set("ueben", { ...store.get("ueben", {}), filter: st.filter.startsWith("l") ? "" : st.filter });
      return seiteVokUeben(platz, new URLSearchParams(st.filter.startsWith("k") ? { kurs: st.filter.slice(1) } : {}));
    }
    const p = new URLSearchParams({ typ: st.typ });
    if (st.filter.startsWith("l")) p.set("lektion", st.filter.slice(1));
    if (st.filter.startsWith("k")) p.set("kurs", st.filter.slice(1));
    aufgabenRunde(platz, p);
  }
  leisteZeichnen();
  v.replaceChildren(h("a", { class: "k haupt breit", href: "#/blitz" }, "⚡ 快 blitz – endlos antippen"), leiste, filter, platz);
  laden();
}

// Endlos-Runde: Aufgabe holen -> anzeigen -> Ergebnis -> nächste
function aufgabenRunde(platz, params, kopf) {
  let serie = { n: 0, ok: 0 };
  const zaehler = h("span", { class: "dim" });
  async function naechste() {
    let a;
    try { a = await api("GET", "/api/aufgabe?" + params); } catch (e) { return platz.replaceChildren(h("div", { class: "leer" }, e.message)); }
    if (a.fehler) return platz.replaceChildren(kopf || "", h("div", { class: "leer" }, a.fehler));
    zaehler.textContent = serie.n ? `${serie.ok}/${serie.n} richtig` : "";
    const karte = h("div", { class: "karte", "data-typ": TYP_KURZ[a.typ] || a.typ });
    platz.replaceChildren(kopf || "", karte, h("p", { class: "dim" }, zaehler, " · 1–4 wählen · enter weiter · p ♪"));
    aufgabeZeigen(karte, a, async ok => {
      serie.n++; if (ok) serie.ok++; heutePlus();
      zaehler.textContent = `${serie.ok}/${serie.n} richtig`;
      api("POST", "/api/aufgabe/ergebnis", { typ: a.typ, ref_id: a.ref_id, vok_id: a.vok_id, richtig: ok }).catch(() => {});
    }, naechste);
  }
  naechste();
}

// Rendert eine Aufgabe. fertig(ok) meldet das Ergebnis, weiter() lädt die nächste.
function aufgabeZeigen(karte, a, fertig, weiter, opt = {}) {
  let keys = {}, beantwortet = false;
  karte.dataset.typ = TYP_KURZ[a.typ] || a.typ;
  tastenHandler = e => {
    if (e.target.tagName === "INPUT" && !e.target.disabled && e.key !== "Enter") return;
    if (e.target.tagName === "SELECT" || e.target.tagName === "TEXTAREA") return;
    const fn = keys[e.key]; if (fn) { e.preventDefault(); fn(); }
  };
  const titel = h("div", { class: "dim" }, a.typ_anzeige === "grammatik" ? "grammatik · " + TYP_TITEL[a.typ] : TYP_TITEL[a.typ] || a.typ);
  const fuss = h("div", { class: "tasten" });
  const loesungsPlatz = h("div");
  const ergebnis = (ok, text) => h("div", { class: "erg " + (ok === true ? "richtig" : ok === "ton" ? "ton" : "falsch") }, text || (ok === true ? "richtig" : "falsch"));
  function abschluss(ok, extra) {
    if (beantwortet) return; beantwortet = true;
    karte.classList.remove("jubel", "wackeln"); void karte.offsetWidth;
    karte.classList.add(ok === true ? "jubel" : "wackeln");
    piep(ok === true); brumm(ok === true);
    fertig(ok === true);
    loesungsPlatz.replaceChildren(ergebnis(ok), ...(extra || []));
    if (opt.blitz) {            // Blitz: richtig -> sofort weiter, falsch -> kurz Lösung zeigen, Tipp überall = weiter
      fuss.replaceChildren(h("button", { class: "k haupt breit", onclick: weiter }, "weiter ›"));
      keys = { Enter: weiter, w: weiter, " ": weiter, p: () => spiel(a.audio) };
      if (ok === true) setTimeout(() => beantwortet && karte.isConnected && weiter(), 550);
      return;
    }
    fuss.replaceChildren(
      a.audio ? h("button", { class: "k", onclick: () => spiel(a.audio) }, "♪") : null,
      regelLink(a.regel),
      h("button", { class: "k haupt", onclick: weiter }, "weiter"));
    keys = { Enter: weiter, w: weiter, p: () => spiel(a.audio) };
  }
  const loesungText = () => [a.hanzi && h("div", { class: "mittel" }, a.hanzi), a.pinyin && h("div", { class: "py" }, a.pinyin), a.de && h("div", {}, a.de)].filter(Boolean);
  function optionen(liste, richtig, darstellung, beiWahl) {
    const box = h("div", { class: "wahl" });
    liste.forEach((o, i) => {
      const text = darstellung === "bedeutung" ? (a.bedeutungen || {})[o] || o : o;
      const lang = String(text).length;
      const b = h("button", { class: "k" + (darstellung === "cjk" ? (lang > 4 ? " cjk-o kl" : " cjk-o") : (lang > 16 ? " lang" : "")), onclick: () => {
        if (beantwortet) return;
        const ok = o === richtig;
        a.antwort = o;
        b.classList.add(ok ? "an" : "falsch");
        if (!ok) [...box.children].forEach(x => { if (x.dataset.o === richtig) x.classList.add("an"); });
        beiWahl ? beiWahl(o, ok) : abschluss(ok, loesungText());
      } }, text);
      b.dataset.o = o;
      keys[String(i + 1)] = () => b.click();
      box.append(b);
    });
    return box;
  }
  keys.p = () => spiel(a.audio);
  const play = (txt = "♪ anhören") => h("button", { class: "k haupt", onclick: () => spiel(a.audio) }, txt);

  switch (a.typ) {
    case "baustein": {
      const luecke = h("span", { style: "border-bottom:2px solid var(--sel);padding:0 10px;color:var(--sel)" }, "＿＿");
      karte.replaceChildren(titel, h("div", { class: "de-gross", style: "font-size:22px;margin:10px 0 4px" }, a.frage),
        h("div", { class: "cjk", style: "font-size:30px;color:var(--g4);margin:8px 0" }, a.vor, luecke, a.nach),
        optionen(a.optionen, a.loesung, "cjk", (o, ok) => { luecke.textContent = a.loesung; spiel(a.audio); abschluss(ok, [h("div", { class: "py" }, a.pinyin)]); }),
        loesungsPlatz, fuss);
      break;
    }
    case "pinyin": {
      const inp = h("input", { placeholder: "pinyin, z.B. ni3hao3 oder nǐhǎo", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
      const pr = async () => {
        if (beantwortet) return; inp.disabled = true; a.antwort = inp.value;
        const r = (await api("POST", "/api/aufgabe/pruefen", { hanzi: a.hanzi, pinyin: a.loesung, antwort: inp.value })).ergebnis;
        abschluss(r === "richtig" ? true : r, [h("div", { class: "py" }, a.loesung), a.de && h("div", {}, a.de)].filter(Boolean));
        if (r === "ton") loesungsPlatz.firstChild.textContent = "fast – töne prüfen";
      };
      inp.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing && !beantwortet) { e.preventDefault(); e.stopPropagation(); pr(); } });
      karte.replaceChildren(titel, h("div", { class: "gross", style: a.hanzi.length > 3 ? "font-size:54px" : "" }, a.hanzi),
        a.audio ? h("button", { class: "k klein", onclick: () => spiel(a.audio) }, "♪") : null, inp,
        h("div", { class: "tasten" }, h("button", { class: "k haupt", onclick: pr }, "prüfen")), loesungsPlatz, fuss);
      setTimeout(() => inp.focus(), 80);
      break;
    }
    case "frei": {
      const feld = h("textarea", { placeholder: "deine antwort (pinyin, 汉字 oder beides)", style: "min-height:90px;font-family:var(--cjk);font-size:18px" });
      if (a.antwort_alt) feld.value = a.antwort_alt;
      const zeigen = () => {
        if (beantwortet) return; a.antwort = feld.value;
        loesungsPlatz.replaceChildren(h("div", { class: "dim", style: "margin-top:12px" }, "musterlösung:"),
          h("div", { class: "cjk", style: "font-size:22px;color:var(--g4);white-space:pre-wrap" }, a.musterloesung), a.pinyin && h("div", { class: "py" }, a.pinyin));
        fuss.replaceChildren(h("div", { class: "dim" }, "vergleiche selbst:"), h("div", { class: "wahl" },
          h("button", { class: "k an", onclick: () => { loesungsPlatz.replaceChildren(); abschluss(true, [h("div", { class: "cjk" }, a.musterloesung)]); } }, "✓ passt"),
          h("button", { class: "k", onclick: () => { loesungsPlatz.replaceChildren(); abschluss(false, [h("div", { class: "cjk" }, a.musterloesung)]); } }, "✗ noch nicht")));
      };
      karte.replaceChildren(titel, h("div", { style: "font-size:18px;color:var(--g4);margin:6px 0;text-align:left;white-space:pre-wrap" }, a.frage),
        a.hanzi && h("div", { class: "cjk", style: "font-size:26px;color:var(--g4)" }, a.hanzi),
        a.hinweis && h("div", { class: "dim", style: "text-align:left" }, "tipp: " + a.hinweis), feld, loesungsPlatz, fuss);
      fuss.replaceChildren(h("button", { class: "k haupt breit", onclick: zeigen }, "musterlösung zeigen"));
      break;
    }
    case "bedeutung": {
      const zh = a.richtung === "zh";
      karte.replaceChildren(titel,
        zh ? h("div", { class: "gross", style: a.hanzi.length > 3 ? "font-size:56px" : "" }, a.hanzi) : h("div", { class: "de-gross", style: "font-size:28px;margin:18px 0" }, a.de),
        optionen(a.optionen, a.loesung, zh ? "text" : "cjk", (o, ok) => { spiel(a.audio); abschluss(ok, zh ? [h("div", { class: "py" }, a.pinyin)] : [h("div", { class: "mittel" }, a.hanzi), h("div", { class: "py" }, a.pinyin)]); }),
        loesungsPlatz, fuss);
      break;
    }
    case "ton": {
      const wahl = a.silben.map(() => null);
      const reihen = a.silben.map((s, i) => h("div", { class: "zeile", style: "justify-content:center;margin:8px 0;gap:6px" },
        h("span", { class: "cjk", style: "font-size:34px;color:var(--g4);flex:0 0 46px" }, s.zeichen),
        ...[1, 2, 3, 4, 5].map(t => h("button", { class: "k", style: "flex:1 1 0;min-width:0;margin:0;min-height:52px;padding:4px;font-size:18px", "data-t": t, onclick: e => {
          if (beantwortet) return; wahl[i] = t;
          [...e.currentTarget.parentNode.querySelectorAll("button")].forEach(b => b.classList.toggle("an", +b.dataset.t === t));
          if (wahl.every(x => x)) pruef();
        } }, t === 5 ? "·" : ["ˉ1", "ˊ2", "ˇ3", "ˋ4"][t - 1]))));
      function pruef() {
        const ok = a.silben.every((s, i) => s.ton === wahl[i]);
        reihen.forEach((r, i) => [...r.querySelectorAll("button")].forEach(b => {
          if (+b.dataset.t === a.silben[i].ton) b.classList.add("an"); else if (+b.dataset.t === wahl[i]) b.classList.add("falsch"), b.classList.remove("an"); }));
        abschluss(ok, [h("div", { class: "py" }, a.pinyin), h("div", {}, a.de)]);
      }
      karte.replaceChildren(titel, h("div", { class: "tasten" }, play("♪ abspielen")), ...reihen,
        h("div", { class: "dim" }, "· = neutralton"), loesungsPlatz, fuss);
      setTimeout(() => spiel(a.audio), 150);
      break;
    }
    case "hoeren": {
      const L = a.loesung;
      let inhalt;
      if (a.variante === "diktat") {
        const inp = h("input", { placeholder: "was hörst du? pinyin oder 汉字", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
        const pr = async () => {
          if (beantwortet) return; inp.disabled = true;
          const r = (await api("POST", "/api/aufgabe/pruefen", { hanzi: L.hanzi, pinyin: L.pinyin, antwort: inp.value })).ergebnis;
          beantwortet = false; abschluss(r === "richtig" ? true : r, [h("div", { class: "mittel" }, L.hanzi), h("div", { class: "py" }, L.pinyin), h("div", {}, L.de)]);
          if (r === "ton") loesungsPlatz.firstChild.textContent = "fast – töne prüfen";
        };
        inp.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing && !beantwortet) { e.preventDefault(); e.stopPropagation(); pr(); } });
        inhalt = [h("div", { class: "dim" }, "diktat"), inp, h("div", { class: "tasten" }, h("button", { class: "k", onclick: pr }, "prüfen"))];
        setTimeout(() => inp.focus(), 80);
      } else {
        const art = a.variante === "bedeutung" ? "bedeutung" : "cjk";
        inhalt = [h("div", { class: "dim" }, art === "bedeutung" ? "was bedeutet das?" : "welche zeichen hörst du?"),
          optionen(a.optionen, L.hanzi, art, (o, ok) => abschluss(ok, [h("div", { class: "mittel" }, L.hanzi), h("div", { class: "py" }, L.pinyin), h("div", {}, L.de)]))];
      }
      karte.replaceChildren(titel, h("div", { class: "tasten" }, play("♪ abspielen")), ...inhalt, loesungsPlatz, fuss);
      setTimeout(() => spiel(a.audio), 150);
      break;
    }
    case "schreiben": {
      const feld = h("div", { style: "width:260px;height:260px;margin:8px auto;border:1px solid var(--g2);touch-action:none;" +
        "background:linear-gradient(var(--g2),var(--g2)) center/1px 100% no-repeat,linear-gradient(var(--g2),var(--g2)) center/100% 1px no-repeat" });
      const info = h("div", { class: "dim" });
      let vorlage = store.get("hw_vorlage", true);
      const vorlageKnopf = h("button", { class: "k klein", onclick: () => { vorlage = !vorlage; store.set("hw_vorlage", vorlage); starte(idx); } });
      let idx = 0, fehler = 0, writer = null;
      async function starte(i) {
        idx = i; vorlageKnopf.textContent = vorlage ? "vorlage aus" : "vorlage an";
        info.textContent = `zeichen ${i + 1}/${a.zeichen.length}`;
        feld.replaceChildren();
        await hwLaden();
        writer = HanziWriter.create(feld, a.zeichen[i], {
          width: 260, height: 260, padding: 14, showCharacter: false, showOutline: vorlage,
          strokeColor: "#eeeeee", outlineColor: "#444444", drawingColor: "#DD7230", highlightColor: "#DD7230",
          drawingWidth: 28, showHintAfterMisses: 2, highlightOnComplete: true,
          charDataLoader: (c, ok, err) => fetch("/hw/data/" + encodeURIComponent(c) + ".json").then(r => r.json()).then(ok).catch(err) });
        writer.quiz({ onMistake: () => fehler++, onComplete: () => setTimeout(() => {
          if (idx + 1 < a.zeichen.length) starte(idx + 1);
          else abschluss(fehler <= 2 * a.zeichen.length, [h("div", { class: "py" }, a.pinyin), h("div", {}, `${fehler} fehler`)]);
        }, 600) });
      }
      karte.replaceChildren(titel, h("div", { class: "de-gross" }, a.de), h("div", { class: "py" }, a.pinyin),
        h("div", { class: "tasten" }, h("button", { class: "k", onclick: () => spiel(a.audio) }, "♪"), vorlageKnopf,
          h("button", { class: "k klein", onclick: () => writer && writer.animateCharacter() }, "strichfolge zeigen")),
        feld, info, loesungsPlatz, fuss);
      starte(0);
      break;
    }
    case "pinyin_zeichen":
      karte.replaceChildren(titel, h("div", { class: "py", style: "font-size:34px" }, a.pinyin), h("div", { style: "margin-bottom:8px" }, a.de),
        optionen(a.optionen, a.loesung, "cjk"), loesungsPlatz, fuss);
      break;
    case "luecke": case "zaehlwort": {
      const luecke = h("span", { style: "border-bottom:2px solid var(--sel);padding:0 10px;color:var(--sel)" }, "＿＿");
      karte.replaceChildren(titel,
        h("div", { class: "cjk", style: `font-size:${(a.vor + a.nach).length > 12 ? 22 : 32}px;color:var(--g4);margin:10px 0` }, a.vor, luecke, a.nach),
        a.typ === "zaehlwort" ? h("div", {}, h("span", { class: "py" }, a.nomen.pinyin), " · ", a.nomen.de) : h("div", {}, a.de),
        optionen(a.optionen, a.loesung, "cjk", (o, ok) => { luecke.textContent = a.loesung; abschluss(ok, [h("div", { class: "py" }, a.pinyin), a.typ === "luecke" ? null : h("div", {}, a.nomen.de)].filter(Boolean)); }),
        loesungsPlatz, fuss);
      break;
    }
    case "ordnen": {
      const antwort = h("div", { style: "min-height:56px;border-bottom:1px solid var(--g2);margin:10px 0;padding:4px" });
      const vorrat = h("div", { style: "margin:8px 0" });
      const gelegt = [];
      function zeichne() {
        antwort.replaceChildren(...gelegt.map((t, i) => h("button", { class: "k an", style: "font:24px var(--cjk)", onclick: () => {
          if (beantwortet) return; gelegt.splice(i, 1); zeichne(); } }, a.kacheln[t])));
        vorrat.replaceChildren(...a.kacheln.map((k, i) => gelegt.includes(i) ? null : h("button", { class: "k", style: "font:24px var(--cjk)", onclick: () => {
          if (beantwortet) return; gelegt.push(i); zeichne();
          if (gelegt.length === a.kacheln.length) {
            a.antwort = gelegt.map(j => a.kacheln[j]).join("");
            const ok = a.antwort === a.loesung.join("");
            abschluss(ok, [h("div", { class: "mittel", style: "font-size:34px" }, a.loesung.join("")), h("div", { class: "py" }, a.pinyin)]);
          } } }, k)).filter(Boolean));
      }
      karte.replaceChildren(titel, h("div", { class: "de-gross", style: "font-size:20px" }, a.de), antwort, vorrat,
        h("button", { class: "k klein", onclick: () => { if (!beantwortet) { gelegt.length = 0; zeichne(); } } }, "zurücksetzen"), loesungsPlatz, fuss);
      zeichne();
      break;
    }
    case "zuordnen": {
      // links Zeichen, rechts Pinyin/Deutsch: erst links, dann rechts antippen (Tasten 1–n, zweimal)
      const n = a.paare.length, fehler = new Set();
      let offen = n, gewaehlt = null;
      const info = h("div", { class: "dim", style: "min-height:20px;margin-top:8px" });
      const kn = "margin:0;min-height:54px;padding:6px 8px;white-space:normal;line-height:1.2;";
      const L = a.paare.map((p, i) => h("button", { class: "k", style: kn + `font:${p.hanzi.length > 2 ? 22 : 28}px var(--cjk)`, onclick: () => waehle(i) }, p.hanzi));
      const R = a.rechts.map((t, j) => h("button", { class: "k" + (a.richtung === "pinyin" ? " py" : ""),
        style: kn + `font-size:${a.richtung === "pinyin" ? 18 : t.length > 18 ? 13 : 15}px`, onclick: () => treffe(j) }, t));
      function waehle(i) {
        if (beantwortet || L[i].disabled) return;
        if (gewaehlt !== null) L[gewaehlt].classList.remove("an");
        gewaehlt = gewaehlt === i ? null : i;
        if (gewaehlt !== null) L[i].classList.add("an");
      }
      function treffe(j) {
        if (beantwortet || R[j].disabled || gewaehlt === null) return;
        const i = gewaehlt, p = a.paare[i];
        if (a.rechts[j] !== p.ziel) {
          fehler.add(i); piep(false); brumm(false);
          R[j].classList.add("falsch", "wackeln"); setTimeout(() => R[j].classList.remove("falsch", "wackeln"), 400);
          return;
        }
        gewaehlt = null; offen--;
        if (p.audio) spiel(p.audio);
        for (const b of [L[i], R[j]]) { b.disabled = true; b.classList.remove("an"); b.style.opacity = ".45"; b.style.borderColor = "var(--sel)"; }
        info.replaceChildren(h("span", { class: "cjk" }, p.hanzi + " "), h("span", { class: "py", style: "font-size:inherit" }, p.pinyin), p.de ? " · " + p.de : "");
        api("POST", "/api/ergebnis", { id: p.vok_id, richtig: !fehler.has(i), geraet: "web" }).catch(() => {});
        if (!offen) abschluss(fehler.size === 0, [h("div", {}, fehler.size ? `${n - fehler.size}/${n} auf anhieb` : "alle auf anhieb")]);
        else if (!opt.blitz) piep(true);
      }
      for (let k = 0; k < n; k++) keys[String(k + 1)] = () => gewaehlt === null ? waehle(k) : treffe(k);
      keys.Escape = () => { if (gewaehlt !== null) waehle(gewaehlt); };
      delete keys.p;
      const gitter = h("div", { style: "display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr);gap:10px 16px;margin-top:14px" });
      for (let k = 0; k < n; k++) gitter.append(L[k], R[k]);
      karte.replaceChildren(titel, h("div", { class: "dim" }, a.richtung === "pinyin" ? "zeichen → pinyin" : "zeichen → deutsch"), gitter, info, loesungsPlatz, fuss);
      break;
    }
    case "sandhi":
      karte.replaceChildren(titel, h("div", { class: "gross", style: "font-size:64px" }, a.hanzi), h("div", {}, a.de),
        h("div", { class: "dim", style: "margin:6px 0" }, "wörterbuch: ", h("span", { class: "py" }, a.woerterbuch)),
        optionen(a.optionen, a.loesung, "text", (o, ok) => abschluss(ok, [h("div", { class: "py" }, "gesprochen: " + a.loesung)])), loesungsPlatz, fuss);
      break;
    case "pinyinregel":
      karte.replaceChildren(titel, h("div", { class: "mittel" }, a.hanzi), h("div", {}, a.de),
        h("div", { style: "margin:10px 0;color:var(--g4)" }, a.frage),
        optionen(a.optionen, a.loesung, "text", (o, ok) => abschluss(ok, [h("div", { class: "py" }, a.loesung), h("p", { class: "dim" }, a.hinweis)])), loesungsPlatz, fuss);
      break;
    case "vokabel": {
      if (a.modus === "zeichen") {
        const platz = h("div");
        karte.replaceChildren(h("div", { class: "dim" }, "was heißt das?"), h("div", { class: "gross" }, a.hanzi), platz, loesungsPlatz, fuss);
        fuss.replaceChildren(h("button", { class: "k haupt", onclick: aufdecken }, "lösung"));
        keys[" "] = aufdecken;
        function aufdecken() {
          platz.replaceChildren(h("div", { class: "py" }, a.pinyin), h("div", {}, a.de));
          fuss.replaceChildren(h("button", { class: "k" , onclick: () => spiel(a.audio) }, "♪"),
            h("button", { class: "k haupt", onclick: () => bew(true) }, "y wusste ich"), h("button", { class: "k", onclick: () => bew(false) }, "n nicht gewusst"));
          keys = { y: () => bew(true), n: () => bew(false), p: () => spiel(a.audio) };
        }
        const bew = ok => { fertig(ok); api("POST", "/api/ergebnis", { id: a.id, richtig: ok, geraet: "web" }); weiter(); };
        a.vok_id = null; // Vokabel-Statistik läuft hier über /api/ergebnis
      } else {
        const inp = h("input", { placeholder: "pinyin oder 汉字", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
        const pr = async () => {
          if (beantwortet) return; inp.disabled = true;
          const r = (await api("POST", "/api/pruefen", { id: a.id, antwort: inp.value, geraet: "web" })).ergebnis;
          a.vok_id = null; abschluss(r === "richtig" ? true : r, loesungText());
          if (r === "ton") loesungsPlatz.firstChild.textContent = "fast – töne prüfen";
        };
        inp.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing && !beantwortet) { e.preventDefault(); e.stopPropagation(); pr(); } });
        karte.replaceChildren(h("div", { class: "dim" }, "schreib auf chinesisch"), h("div", { class: "de-gross" }, a.de), inp, loesungsPlatz, fuss);
        fuss.replaceChildren(h("button", { class: "k haupt", onclick: pr }, "prüfen"));
        setTimeout(() => inp.focus(), 80);
      }
      break;
    }
    default:
      karte.replaceChildren(h("div", { class: "leer" }, "unbekannter aufgabentyp: " + a.typ), fuss);
      fuss.replaceChildren(h("button", { class: "k haupt", onclick: weiter }, "weiter"));
  }
}

let hwPromise = null;
function hwLaden() {
  if (window.HanziWriter) return Promise.resolve();
  if (!hwPromise) hwPromise = new Promise((ok, err) => { const s = h("script", { src: "/hw/hanzi-writer.min.js" }); s.onload = ok; s.onerror = err; document.head.append(s); });
  return hwPromise;
}

// ---------------------------------------------------------------- Buch
async function seiteBuch(v, teile) {
  if (teile[0] === "l" && teile[1]) return lektionAnsicht(v, teile[1]);
  if (teile[0] === "regel" && teile[1]) return regelAnsicht(v, teile[1]);
  if (teile[0] === "dialog" && teile[1]) return dialogAnsicht(v, teile[1]);
  if (teile[0] === "saetze") return saetzeAnsicht(v);
  const [ls, gs, info] = await Promise.all([api("GET", "/api/lektionen"), api("GET", "/api/grammatik"), api("GET", "/api/saetze/info")]);
  const nr = h("input", { type: "number", placeholder: "nr", style: "flex:0 0 70px", value: ls.length ? Math.max(...ls.map(l => l.nr || 0)) + 1 : 0 });
  const titel = h("input", { placeholder: "titel, z.B. 你好！" });
  v.replaceChildren(
    h("h2", {}, "kaishi! a1 · lektionen"),
    h("div", { class: "liste" }, ls.length ? ls.map(l => h("a", { class: "e", href: "#/buch/l/" + l.id },
      h("span", { class: "py" }, "L" + (l.nr ?? "?")),
      h("span", { class: "info" }, h("div", {}, l.titel), h("div", { class: "dim" },
        l.importiert ? `${l.n_vok} vok · ${l.n_dialoge} dialoge · ${l.n_grammatik} grammatik` : (l.n_scans ? `${l.n_scans} scans · wartet auf claude` : "noch keine scans"))),
      h("span", {}, l.importiert ? h("span", { class: "chip sel" }, "fertig") : h("span", { class: "chip" }, "offen"))))
      : h("div", { class: "leer" }, "noch keine lektionen")),
    h("div", { class: "zeile", style: "margin-top:10px" }, nr, titel, h("button", { class: "k haupt", onclick: async () => {
      const l = await api("POST", "/api/lektionen", { nr: nr.value, titel: titel.value || "Lektion " + nr.value });
      location.hash = "#/buch/l/" + l.id;
    } }, "+ lektion")),
    h("h2", {}, "regelkarten & grammatik"),
    h("div", { class: "liste raster" }, gs.map(g => h("a", { class: "e", href: "#/buch/regel/" + g.id },
      h("span", { class: "dim" }, g.quelle === "regel" ? "regel" : "L"), h("span", { class: "info" }, h("div", {}, g.titel),
        h("div", { class: "dim" }, g.lektion || "allgemein")), h("span", { class: "dim" }, g.n_uebungen ? g.n_uebungen + " üb." : "")))),
    h("h2", {}, "sätze lesen"),
    h("p", {}, `${info.tatoeba_verstaendlich} sätze kannst du schon komplett verstehen, ${info.tatoeba_i_plus_1} mit genau einem neuen wort.`),
    h("a", { class: "k haupt", href: "#/buch/saetze" }, "sätze lesen"),
    h("p", { class: "dim" }, "sätze von tatoeba.org (CC BY 2.0 FR) · strichfolgen: hanzi writer / make me a hanzi"));
}

async function lektionAnsicht(v, id) {
  const l = await api("GET", "/api/lektionen/" + id);
  const f = { nr: h("input", { type: "number", value: l.nr ?? "", style: "flex:0 0 80px" }), titel: h("input", { value: l.titel }),
              seiten: h("input", { value: l.seiten, placeholder: "buchseiten, z.B. 14–45" }), kurs: kursSelect(l.kurs_id) };
  const sp = async () => { await api("PUT", "/api/lektionen/" + id, { nr: f.nr.value || null, titel: f.titel.value, seiten: f.seiten.value, kurs_id: f.kurs.value || null }); toast("gespeichert"); };
  Object.values(f).forEach(e => e.addEventListener("change", sp));
  const upload = h("input", { type: "file", accept: "image/*,application/pdf", multiple: true, style: "display:none", onchange: async e => {
    const files = [...e.target.files];
    for (const [i, file] of files.entries()) {
      toast(`lade hoch ${i + 1}/${files.length} …`);
      try { await api("POST", `/api/lektionen/${id}/seiten`, null, { data: file, headers: { "Content-Type": file.type || "application/octet-stream", "X-Dateiname": encodeURIComponent(file.name) } }); }
      catch (err) { toast(file.name + ": " + err.message); }
    }
    router();
  } });
  v.replaceChildren(...[
    h("h2", {}, `lektion ${l.nr ?? ""} · ${l.titel}`),
    h("div", { class: "zeile" }, f.nr, f.titel), h("label", {}, "seiten"), f.seiten, h("label", {}, "kurs"), f.kurs,
    l.importiert ? h("p", { class: "py" }, "✓ eingelesen am " + new Date(l.importiert * 1000).toLocaleDateString("de-DE"))
      : h("p", { class: "dim" }, l.seiten_scans.length ? `scans sind da. sag in claude code: „lies lektion ${l.nr ?? l.id} ein“.` : "lade die buchseiten dieser lektion hoch (fotos oder pdf)."),
    (l.vokabeln.length || l.n_uebungen || l.dialoge.length) ? h("div", { class: "tasten" },
      h("a", { class: "k haupt", href: `#/ueben?lektion=${id}&typ=mix` }, "lektion üben"),
      l.vokabeln.length ? h("a", { class: "k", href: `#/ueben?lektion=${id}&typ=schreiben` }, "zeichen schreiben") : null) : null,
    l.dialoge.length ? [h("h2", {}, "dialoge"), h("div", { class: "liste raster" }, l.dialoge.map(d => h("a", { class: "e", href: "#/buch/dialog/" + d.id },
      h("span", { class: "py" }, "💬"), h("span", { class: "info" }, h("div", {}, d.titel)), h("span", { class: "dim" }, d.n + " zeilen"))))] : null,
    l.grammatik.length ? [h("h2", {}, "grammatik"), h("div", { class: "liste raster" }, l.grammatik.map(g => h("a", { class: "e", href: "#/buch/regel/" + g.id },
      h("span", { class: "py" }, "§"), h("span", { class: "info" }, h("div", {}, g.titel)), h("span", { class: "dim" }, g.n_uebungen ? g.n_uebungen + " üb." : ""))))] : null,
    l.vokabeln.length ? [h("h2", {}, `vokabeln (${l.vokabeln.length})`), h("div", { class: "liste raster" }, l.vokabeln.map(vokZeile))] : null,
    h("h2", {}, `buchseiten (${l.seiten_scans.length})`),
    h("div", {}, h("button", { class: "k haupt", onclick: () => upload.click() }, "📷 seiten hochladen"), upload),
    h("div", { class: "dateien" }, l.seiten_scans.map(s => h("div", { class: "datei" },
      /\.pdf$/.test(s.datei) ? h("a", { href: "/buch/" + s.datei, target: "_blank" }, "📄 " + s.name)
        : h("a", { href: "/buch/" + s.datei, target: "_blank" }, h("img", { src: "/buch/" + s.datei, loading: "lazy" })),
      h("div", { class: "dim" }, s.name, " ", h("button", { class: "k klein", onclick: async () => {
        if (!confirm("seite löschen?")) return; await api("DELETE", "/api/buchseiten/" + s.id); router(); } }, "×"))))),
    h("div", { class: "tasten" }, h("a", { class: "k", href: "#/buch" }, "zurück"),
      h("button", { class: "k", onclick: async () => {
        if (!confirm("lektion samt scans, dialogen und übungen löschen? (vokabeln bleiben)")) return;
        await api("DELETE", "/api/lektionen/" + id); location.hash = "#/buch"; } }, "lektion löschen"))].flat(3).filter(Boolean));
}

async function regelAnsicht(v, id) {
  const g = await api("GET", "/api/grammatik/" + id);
  const ueben = h("div");
  v.replaceChildren(
    h("h2", {}, g.quelle === "regel" ? "regel" : "grammatik"),
    ...regelInhalt(g),
    h("div", { class: "tasten" }, h("button", { class: "k haupt", onclick: () => {
      aufgabenRunde(ueben, new URLSearchParams({ grammatik: id }), h("h2", {}, "üben: " + g.titel));
      ueben.scrollIntoView({ behavior: "smooth" });
    } }, "üben"), h("a", { class: "k", href: g.lektion_id ? "#/buch/l/" + g.lektion_id : "#/buch" }, "zurück")),
    ueben);
}

async function dialogAnsicht(v, id) {
  const d = await api("GET", "/api/dialoge/" + id);
  const opt = store.get("dialog", { py: true, de: true });
  const sprecher = [...new Set(d.zeilen.map(z => z.sprecher))];
  let lauf = 0;  // Abbruch-Token für laufende Wiedergabe
  const zeilen = d.zeilen.map(z => {
    const verdeckt = h("button", { class: "k klein", style: "display:none", onclick: () => aufdecken() }, "aufdecken");
    const inhalt = h("div", { style: "flex:1;min-width:0" },
      h("div", { class: "cjk", style: "font-size:24px;color:var(--g4)" }, z.hanzi),
      h("div", { class: "py", "data-py": 1, style: opt.py ? "" : "display:none" }, z.pinyin),
      h("div", { class: "dim", "data-de": 1, style: opt.de ? "" : "display:none" }, z.de));
    const zeile = h("div", { class: "vs", style: "align-items:flex-start" },
      h("span", { class: "chip" + (z.sprecher === sprecher[0] ? " sel" : ""), style: "margin-top:8px" }, z.sprecher),
      h("button", { class: "k klein", style: "margin-top:4px", onclick: () => { lauf++; spiel(z.audio); } }, "♪"), inhalt, verdeckt);
    function aufdecken() { inhalt.style.visibility = ""; verdeckt.style.display = "none"; }
    return { z, zeile, inhalt, verdeckt, aufdecken };
  });
  const markiere = i => zeilen.forEach((x, j) => x.zeile.style.background = i === j ? "var(--g0)" : "");
  async function abspielen(modus, rolle) {
    const mein = ++lauf;
    zeilen.forEach(x => { const versteckt = modus === "rolle" && x.z.sprecher === rolle; x.inhalt.style.visibility = versteckt ? "hidden" : ""; x.verdeckt.style.display = versteckt ? "" : "none"; });
    for (const [i, x] of zeilen.entries()) {
      if (mein !== lauf) return;
      markiere(i); x.zeile.scrollIntoView({ block: "center", behavior: "smooth" });
      if (modus === "rolle" && x.z.sprecher === rolle) {
        status.textContent = "du bist dran – sprich die zeile, dann aufdecken";
        await new Promise(r => { const alt = x.verdeckt.onclick; x.verdeckt.onclick = () => { alt(); r(); }; });
        if (mein !== lauf) return;
        await spielWarte(x.z.audio);
        continue;
      }
      status.textContent = "";
      const t0 = Date.now();
      await spielWarte(x.z.audio);
      if (modus === "shadow") { status.textContent = "nachsprechen …"; await warte(Math.max(1500, (Date.now() - t0) * 1.3)); status.textContent = ""; }
      else await warte(400);
    }
    markiere(-1); status.textContent = "fertig";
  }
  const status = h("div", { class: "py", style: "min-height:22px" });
  const schalter = (k, t) => h("label", {}, h("input", { type: "checkbox", checked: opt[k], onchange: e => {
    opt[k] = e.target.checked; store.set("dialog", opt);
    v.querySelectorAll(k === "py" ? "[data-py]" : "[data-de]").forEach(el => el.style.display = opt[k] ? "" : "none"); } }), t);
  v.replaceChildren(
    h("h2", {}, "dialog · " + d.titel),
    h("div", { class: "tasten" },
      h("button", { class: "k haupt", onclick: () => abspielen("alles") }, "▶ alles"),
      h("button", { class: "k", onclick: () => abspielen("shadow") }, "shadowing"),
      ...sprecher.map(s => h("button", { class: "k", onclick: () => abspielen("rolle", s) }, "ich bin " + s)),
      h("button", { class: "k", onclick: () => { lauf++; $("#audio").pause(); markiere(-1); zeilen.forEach(x => x.aufdecken()); status.textContent = ""; } }, "■ stopp")),
    h("div", { class: "zeile" }, schalter("py", "pinyin"), schalter("de", "deutsch")),
    status,
    h("div", { class: "liste" }, zeilen.map(x => x.zeile)),
    h("div", { class: "tasten" }, h("a", { class: "k", href: d.lektion_id ? "#/buch/l/" + d.lektion_id : "#/buch" }, "zurück")));
}

async function saetzeAnsicht(v) {
  const max = store.get("satz_max", 1);
  const ss = await api("GET", "/api/saetze?max=" + max);
  const opt = store.get("satz_opt", { py: false, de: false });
  v.replaceChildren(
    h("h2", {}, "sätze lesen"),
    h("p", { class: "dim" }, "lies laut, tippe ♪ zum vergleichen. pinyin/deutsch erst einblenden, wenn du es versucht hast."),
    h("div", { class: "tasten" },
      h("button", { class: "k" + (max === 0 ? " an" : ""), onclick: () => { store.set("satz_max", 0); router(); } }, "nur bekannte wörter"),
      h("button", { class: "k" + (max === 1 ? " an" : ""), onclick: () => { store.set("satz_max", 1); router(); } }, "+1 neues wort"),
      h("button", { class: "k", onclick: router }, "neue sätze")),
    h("div", { class: "liste" }, ss.map(s => {
      const py = h("div", { class: "py", style: opt.py ? "" : "display:none" }, s.pinyin);
      const de = h("div", { class: "dim", style: opt.de ? "" : "display:none" }, s.de);
      return h("div", { class: "vs", style: "align-items:flex-start", onclick: e => { if (e.target.tagName !== "BUTTON") { py.style.display = ""; de.style.display = ""; } } },
        h("button", { class: "k klein", onclick: async () => { s.audio = s.audio || (await api("GET", "/api/audio?text=" + encodeURIComponent(s.hanzi))).audio; spiel(s.audio); } }, "♪"),
        h("div", { style: "flex:1" }, h("div", { class: "cjk", style: "font-size:22px;color:var(--g4)" }, s.hanzi), py, de),
        s.unbekannt ? h("span", { class: "chip ki" }, "+1") : null);
    })),
    h("p", { class: "dim" }, "antippen zeigt pinyin & deutsch · sätze: tatoeba.org (CC BY 2.0 FR)"));
}

// ---------------------------------------------------------------- Blitz: endlose Antipp-Schleife
async function seiteBlitz(v) {
  const st = store.get("blitz", { best: 0, filter: "", gesamt: 0 });
  lektionenCache = lektionenCache || await api("GET", "/api/lektionen");
  const params = () => {
    const p = new URLSearchParams({ typ: "blitz" });
    if (st.filter.startsWith("l")) p.set("lektion", st.filter.slice(1));
    if (st.filter.startsWith("k")) p.set("kurs", st.filter.slice(1));
    return p;
  };
  // Vorrat: immer 3 Aufgaben vorladen -> nach dem Tipp kommt die nächste ohne Wartezeit
  const vorrat = [], wartende = []; let unterwegs = 0, aktiv = true;
  function nachfuellen() {
    while (aktiv && vorrat.length + unterwegs < 3) {
      unterwegs++;
      api("GET", "/api/aufgabe?" + params())
        .then(a => { if (wartende.length) wartende.shift()(a); else vorrat.push(a); })
        .catch(() => {}).finally(() => { unterwegs--; });
    }
  }
  const naechste = () => { const p = vorrat.length ? Promise.resolve(vorrat.shift()) : new Promise(r => wartende.push(r)); nachfuellen(); return p; };

  const filter = h("select", { onchange: e => { st.filter = e.target.value; store.set("blitz", st); router(); } },
    h("option", { value: "" }, "alle vokabeln & sätze"),
    lektionenCache.map(l => h("option", { value: "l" + l.id }, `lektion ${l.nr ?? ""} · ${l.titel}`)),
    (kurseCache || []).map(k => h("option", { value: "k" + k.id }, "kurs " + datumText(k.datum))));
  filter.value = st.filter;
  const sfx = h("label", {}, h("input", { type: "checkbox", checked: store.get("sfx", true), onchange: e => store.set("sfx", e.target.checked) }), "piep-töne & vibration");

  v.replaceChildren(h("div", { class: "blitz-start" },
    h("div", { class: "zeichen" }, "快"),
    h("p", { style: "color:var(--g4);font-size:17px;margin:14px 0 4px" }, "endlos antippen."),
    h("p", { class: "dim", style: "margin:0 0 18px" }, "richtig → sofort weiter · falsch → lösung, dann tippen · combo zählt"),
    h("button", { class: "k haupt breit", onclick: start }, "▶ start"),
    filter, sfx,
    h("p", { class: "dim" }, `bester combo: ${st.best} · gesamt: ${st.gesamt} antworten`)));
  nachfuellen();
  router.aufraeumen = () => { aktiv = false; };

  let combo = 0, n = 0, richtig = 0, punkte = 0, lv = 1;
  const hud = { combo: h("span", { class: "combo" }, "x0"), lv: h("span", { class: "lv" }, "lv1"), balken: h("span", { class: "balken-txt" }), punkte: h("span", { class: "dim" }, "0") };
  function hudZeichnen() {
    hud.combo.textContent = "x" + combo; hud.combo.classList.toggle("heiss", combo >= 5);
    hud.lv.textContent = "lv" + lv; hud.punkte.textContent = punkte + " pkt";
    const fort = richtig % 10;
    hud.balken.textContent = "[" + "■".repeat(fort) + "□".repeat(10 - fort) + "]";
  }
  const platz = h("div");
  function start() {
    audioCtx = audioCtx || (window.AudioContext ? new AudioContext() : null);   // Ton freischalten (Nutzer-Geste)
    v.replaceChildren(
      h("div", { class: "blitz-hud" }, hud.combo, hud.lv, hud.balken),
      platz,
      h("div", { class: "zeile", style: "justify-content:space-between" }, hud.punkte,
        h("button", { class: "k klein", onclick: ende }, "■ stopp")));
    hudZeichnen(); runde();
  }
  async function runde() {
    platz.replaceChildren(h("div", { class: "karte blitz-karte" }, h("div", { class: "leer" }, "lädt …")));
    let a = await naechste();
    if (!v.isConnected || !aktiv) return;
    if (!a || a.fehler) { platz.replaceChildren(h("div", { class: "leer" }, (a && a.fehler) || "keine aufgaben")); return; }
    const karte = h("div", { class: "karte blitz-karte" });
    platz.replaceChildren(karte);
    aufgabeZeigen(karte, a, ok => {
      n++; heutePlus(); st.gesamt++;
      if (ok) { richtig++; combo++; punkte += 10 + combo * 2; } else combo = 0;
      api("POST", "/api/aufgabe/ergebnis", { typ: a.typ, ref_id: a.ref_id, vok_id: a.vok_id, richtig: ok }).catch(() => {});
      if (combo > st.best) st.best = combo;
      store.set("blitz", st);
      if (ok) {
        schwebText(hud.combo, combo >= 2 ? "x" + combo : "+" + (10 + combo * 2));
        if ([5, 10, 20, 30, 50, 75, 100].includes(combo)) { konfetti(combo >= 20 ? 30 : 14); schwebText(karte, `${combo} combo! 厉害`); }
        if (richtig % 10 === 0) { lv++; konfetti(24); schwebText(hud.lv, "level up!"); }
      }
      hudZeichnen();
    }, runde, { blitz: true });
  }
  function ende() {
    aktiv = false;
    const quote = n ? Math.round(100 * richtig / n) : 0;
    v.replaceChildren(h("div", { class: "blitz-start" },
      h("div", { class: "zeichen", style: "font-size:90px" }, quote >= 80 ? "棒" : quote >= 50 ? "好" : "加油"),
      h("div", { class: "kacheln", style: "margin:18px 0" },
        [["antworten", n], ["richtig", quote + "%"], ["punkte", punkte], ["bester combo", st.best]].map(([t, z]) => h("div", { class: "kachel" }, h("b", {}, z), t))),
      h("button", { class: "k haupt breit", onclick: router }, "▶ nochmal"),
      h("a", { class: "k breit", href: "#/stats" }, "statistik")));
    if (quote >= 80 && n >= 10) konfetti(30);
  }
}


// ---------------------------------------------------------------- Bausteine, Nachsprechen, Regel-Inhalt
function bausteinSpiel(d) {
  const wahl = d.luecken.map(() => 0);
  const satz = h("div", { class: "cjk", style: "font-size:28px;color:var(--g4);margin:10px 0;line-height:1.8" });
  const py = h("div", { class: "py" }), de = h("div", {});
  let tok = 0, audioName = null;
  async function zeichne(abspielen) {
    satz.replaceChildren(...d.muster.split(/\{(\d+)\}/).map((t, j) => {
      if (j % 2 === 0) return t;
      const k = +t - 1, o = d.luecken[k].optionen[wahl[k]];
      return h("button", { class: "k an", style: "font:inherit;margin:0 3px;padding:0 9px;min-height:0;vertical-align:baseline", onclick: () => {
        wahl[k] = (wahl[k] + 1) % d.luecken[k].optionen.length; brumm(true); zeichne(true); } }, o.hanzi);
    }));
    let hz = d.muster, dd = d.de_muster || "";
    d.luecken.forEach((l, k) => { hz = hz.split(`{${k + 1}}`).join(l.optionen[wahl[k]].hanzi); dd = dd.split(`{${k + 1}}`).join(l.optionen[wahl[k]].de || ""); });
    de.textContent = dd;
    const meins = ++tok; py.textContent = "…";
    const r = await api("GET", "/api/satz?text=" + encodeURIComponent(hz)).catch(() => ({}));
    if (meins !== tok) return;
    py.textContent = r.pinyin || ""; audioName = r.audio;
    if (abspielen) spiel(audioName);
  }
  zeichne(false);
  return h("div", { class: "karte", "data-typ": "造句" }, h("div", { class: "dim" }, "tippe die orangen bausteine an"), satz, py, de,
    h("div", { class: "tasten" }, h("button", { class: "k klein", onclick: () => spiel(audioName) }, "♪ anhören")));
}

async function nachsprechenAlle(items, status) {
  for (const b of items) {
    if (!status.isConnected) return;
    status.textContent = "▶ " + b.hanzi;
    const t0 = Date.now();
    await spielWarte(b.audio);
    if (!status.isConnected) return;
    status.textContent = "… nachsprechen";
    await warte(Math.max(1600, (Date.now() - t0) * 1.3));
  }
  if (status.isConnected) status.textContent = "✓ fertig";
}

function regelInhalt(g) {
  const status = h("div", { class: "py", style: "min-height:22px" });
  return [
    h("div", { style: "font-size:20px;color:var(--g4);margin-bottom:8px" }, g.titel),
    h("div", { style: "white-space:pre-wrap" }, g.erklaerung),
    h("h2", {}, "beispiele"),
    h("div", { class: "liste" }, g.beispiele.map(b => h("div", { class: "vs" },
      h("button", { class: "k klein", onclick: () => spiel(b.audio) }, "♪"),
      h("span", { class: "hz", style: "min-width:auto" }, b.hanzi),
      h("div", { style: "flex:1" }, h("div", { class: "py" }, b.pinyin), h("div", { class: "dim" }, b.de))))),
    h("div", { class: "tasten" }, h("button", { class: "k", onclick: () => nachsprechenAlle(g.beispiele, status) }, "▶ alle nachsprechen")), status,
    g.bausteine && g.bausteine.length ? [h("h2", {}, "selbst bauen"), g.bausteine.map(bausteinSpiel)] : null,
  ].flat(3).filter(Boolean);
}

// ---------------------------------------------------------------- Schritt-Runde (feste Anzahl)
function schrittRunde(platz, holen, anzahl, onEnde) {
  let i = 0, ok = 0;
  const zaehl = h("span", { class: "combo" }), balken = h("span", { class: "balken-txt" });
  const kopf = h("div", { class: "blitz-hud" }, zaehl, balken);
  const zeichne = () => { zaehl.textContent = `${i}/${anzahl}`; balken.textContent = "[" + "■".repeat(i) + "□".repeat(Math.max(0, anzahl - i)) + "]"; };
  async function weiter() {
    if (i >= anzahl) return onEnde(ok, anzahl);
    zeichne();
    platz.replaceChildren(kopf, h("div", { class: "karte" }, h("div", { class: "leer" }, "lädt …")));
    let a;
    try { a = await holen(i); } catch (e) { a = { fehler: e.message }; }
    if (!platz.isConnected) return;
    if (!a || a.fehler) return i === 0 ? platz.replaceChildren(kopf, h("div", { class: "leer" }, (a && a.fehler) || "keine aufgaben")) : onEnde(ok, i);
    const karte = h("div", { class: "karte" });
    platz.replaceChildren(kopf, karte);
    aufgabeZeigen(karte, a, r => {
      i++; if (r) ok++; heutePlus(); zeichne();
      if (a.ha_aufgabe) api("POST", `/api/ha_aufgaben/${a.ha_aufgabe}/antwort`, { antwort: a.antwort ?? null, richtig: r }).catch(() => {});
      else api("POST", "/api/aufgabe/ergebnis", { typ: a.typ, ref_id: a.ref_id, vok_id: a.vok_id, richtig: r }).catch(() => {});
    }, weiter, { blitz: true });
  }
  weiter();
}

// ---------------------------------------------------------------- 今天: täglicher Kurs-Fahrplan
const MINUTEN = { rueckblick: 3, regel: 5, hausaufgabe: 7, blitz: 3 };
async function seiteHeute(v) {
  const d = await api("GET", "/api/heute");
  if (d.fehler) return v.replaceChildren(h("div", { class: "leer" }, d.fehler), h("a", { class: "k haupt breit", href: "#/buch" }, "zum buch"));
  const fertig = d.schritte.filter(s => s.erledigt).length, alle = d.schritte.length;
  const jetzt = new Date(), min = jetzt.getHours() * 60 + jetzt.getMinutes();
  let banner = null;
  if (d.wochentag === 1 && min < 16 * 60 + 45) banner = h("div", { class: "kachel", style: "margin-bottom:12px" }, "课 kurs heute 16:45 – mach vorher den rückblick.");
  else if (d.wochentag === 1 || (d.wochentag === 2 && min < 12 * 60))
    banner = h("div", { class: "kachel", style: "margin-bottom:12px" }, "课 kurs war gestern/heute – lade neue seiten & die hausaufgabe hoch, dann sag mir „lies lektion … ein“.",
      h("div", { class: "tasten" }, h("a", { class: "k klein", href: "#/buch/l/" + d.lektion.id }, "seiten hochladen"), h("a", { class: "k klein", href: "#/ha" }, "hausaufgabe")));
  const nr = s => d.schritte.findIndex(x => x.id === s.id) + 1;
  v.replaceChildren(...[
    h("div", { class: "zeile", style: "justify-content:space-between;margin-bottom:6px" },
      h("span", { style: "color:var(--g4);font-size:17px" }, "今天 · " + datumText(d.datum).slice(0, 9)),
      h("span", { class: "py" }, d.streak ? `🔥 ${d.streak}` : "streak 0")),
    h("div", { class: "blitz-hud" }, h("span", { class: "combo" }, `${fertig}/${alle}`),
      h("span", { class: "balken-txt", style: "text-align:left" }, "[" + "■".repeat(fertig) + "□".repeat(alle - fertig) + "]"),
      h("span", { class: "dim" }, "~" + d.schritte.filter(s => !s.erledigt).reduce((n, s) => n + MINUTEN[s.id], 0) + " min")),
    banner,
    h("a", { class: "dim", href: "#/buch/l/" + d.lektion.id, style: "display:block;margin:4px 0 12px" }, `lektion ${d.lektion.nr ?? ""} · ${d.lektion.titel} ›`),
    h("div", { class: "schritte" }, d.schritte.map(s => h("button", { class: "k breit", style: "justify-content:flex-start;text-align:left;min-height:74px;" + (s.erledigt ? "opacity:.55" : ""),
      onclick: () => starte(s) },
      h("span", { style: "font:700 22px var(--mono);color:" + (s.erledigt ? "var(--sel)" : "var(--g4)") + ";min-width:34px" }, s.erledigt ? "✓" : nr(s)),
      h("span", { style: "flex:1;min-width:0" }, h("div", { style: "color:var(--g4)" }, s.titel, h("span", { class: "dim" }, `  ~${MINUTEN[s.id]} min`)),
        h("div", { class: "dim", style: "white-space:nowrap;overflow:hidden;text-overflow:ellipsis" }, s.regel ? s.regel.titel : s.info)),
      h("span", { class: "py" }, "›")))),
    fertig === alle ? h("div", { class: "blitz-start" }, h("div", { class: "zeichen", style: "font-size:70px" }, "完成"), h("p", {}, "alles geschafft für heute. 明天见！")) : null].filter(Boolean));
  if (fertig === alle && !store.get("feier_" + d.datum, false)) { store.set("feier_" + d.datum, true); konfetti(30); }

  function zurueck() { seiteHeute(v); }
  async function abgeschlossen(s, ok, n, extra) {
    await api("POST", "/api/heute/erledigt", { schritt: s.id, richtig: ok, anzahl: n, ...extra });
    seitenleiste("heute");
    konfetti(16); piep(true);
    const naechster = d.schritte.find(x => !x.erledigt && x.id !== s.id);
    v.replaceChildren(h("div", { class: "blitz-start" },
      h("div", { class: "zeichen", style: "font-size:80px" }, n && ok / n < 0.5 ? "加油" : "好"),
      h("p", { style: "color:var(--g4);font-size:17px" }, `${s.titel}: ${ok}/${n} richtig`),
      naechster ? h("button", { class: "k haupt breit", onclick: async () => { const neu = await api("GET", "/api/heute"); starte(neu.schritte.find(x => x.id === naechster.id), neu); } }, "weiter: " + naechster.titel + " ›") : null,
      h("button", { class: "k breit", onclick: zurueck }, "zum plan")));
  }
  function starte(s) {
    const platz = h("div");
    const zurKnopf = h("button", { class: "k klein", onclick: zurueck }, "‹ plan");
    v.replaceChildren(h("div", { class: "zeile", style: "justify-content:space-between;margin-bottom:8px" },
      h("span", { style: "color:var(--g4)" }, nr(s) + " · " + s.titel), zurKnopf), platz);
    if (s.id === "regel" && s.regel) return regelSchritt(s, platz);
    const holen = s.ha_aufgaben ? i => api("GET", "/api/ha_aufgaben/" + s.ha_aufgaben[i])
                                : () => api("GET", "/api/aufgabe?" + new URLSearchParams(s.params));
    schrittRunde(platz, holen, s.anzahl, (ok, n) => abgeschlossen(s, ok, n));
  }
  async function regelSchritt(s, platz) {
    const g = await api("GET", "/api/grammatik/" + s.regel.id);
    const los = h("button", { class: "k haupt breit", onclick: () => {
      platz.replaceChildren();
      schrittRunde(platz, () => api("GET", "/api/aufgabe?grammatik=" + g.id), s.anzahl, (ok, n) => abgeschlossen(s, ok, n, { grammatik_id: g.id }));
      window.scrollTo(0, 0);
    } }, `jetzt ausprobieren (${s.anzahl} aufgaben) ›`);
    platz.replaceChildren(...regelInhalt(g), h("div", { style: "margin-top:16px" }, los));
  }
}

// Hausaufgaben-Detail: interaktive Teilaufgaben
function haAufgabenBlock(x) {
  const auf = x.aufgaben || [];
  const platz = h("div");
  if (!auf.length) return [h("h2", {}, "interaktive aufgaben"),
    h("p", { class: "dim" }, "noch keine. lade fotos der hausaufgabe hoch und sag mir in claude code: „mach die hausaufgabe interaktiv“.")];
  const offen = auf.filter(a => !a.erledigt);
  const TYPNAME = { luecke: "lücke", ordnen: "ordnen", baustein: "baustein", pinyin: "pinyin", frei: "frei" };
  const starten = liste => {   // Runde übernimmt die ganze Seite
    $("#view").replaceChildren(h("div", { class: "zeile", style: "justify-content:space-between;margin-bottom:8px" },
      h("span", { style: "color:var(--g4)" }, x.titel), h("button", { class: "k klein", onclick: router }, "‹ zurück")), platz);
    window.scrollTo(0, 0);
    schrittRunde(platz, i => api("GET", "/api/ha_aufgaben/" + liste[i].id), liste.length, (ok, n) => {
      konfetti(14);
      platz.replaceChildren(h("div", { class: "blitz-start" }, h("div", { class: "zeichen", style: "font-size:80px" }, "好"),
        h("p", {}, `${ok}/${n} richtig – antworten sind gespeichert.`), h("button", { class: "k haupt breit", onclick: router }, "zur hausaufgabe")));
    });
  };
  return [h("h2", {}, `interaktive aufgaben (${auf.length - offen.length}/${auf.length})`),
    h("div", { class: "liste" }, auf.map(a => h("div", { class: "vs" },
      h("span", { class: "py", style: "min-width:26px" }, a.erledigt ? (a.richtig ? "✓" : "✗") : "·"),
      h("div", { style: "flex:1" }, h("div", {}, `${a.nr}. ${a.titel || TYPNAME[a.typ]}`),
        a.antwort ? h("div", { class: "dim cjk" }, "deine antwort: " + JSON.parse(a.antwort)) : null),
      h("button", { class: "k klein", onclick: () => starten([a]) }, a.erledigt ? "nochmal" : "lösen")))),
    h("div", { class: "tasten" }, offen.length ? h("button", { class: "k haupt", onclick: () => starten(offen) }, `▶ offene lösen (${offen.length})`) : null,
      h("button", { class: "k", onclick: () => starten(auf) }, "alle nochmal")),
    platz];
}

// Statistik: Kalender der Tagespläne
function kalenderBlock() {
  const box = h("div");
  api("GET", "/api/heute").then(d => {
    if (!d.kalender) return;
    box.replaceChildren(h("h2", {}, `tagesplan · streak ${d.streak}`),
      h("div", { style: "display:grid;grid-template-columns:repeat(14,1fr);gap:4px" }, d.kalender.map(k =>
        h("div", { title: k.datum, style: "aspect-ratio:1;border:1px solid var(--g2);background:" +
          (k.status === "voll" ? "var(--sel)" : k.status === "teil" ? "var(--g2)" : "transparent") }))),
      h("p", { class: "dim" }, "■ alles geschafft · ▪ teilweise · letzte 4 wochen"));
  }).catch(() => {});
  return box;
}


// ---------------------------------------------------------------- Desktop-Seitenleiste
const TASTEN = { heute: [["1–4", "antwort wählen"], ["enter", "weiter"], ["p", "anhören"]], ueben: [["1–4", "antwort wählen"], ["space", "lösung"], ["y / n", "gewusst?"], ["enter", "weiter"], ["p", "anhören"]],
  blitz: [["1–4", "antwort wählen"], ["enter", "weiter"], ["p", "anhören"]] };
let seiteTok = 0;
async function seitenleiste(akt) {
  const el = $("#seite");
  if (!el || getComputedStyle(el).display === "none") return;
  const meins = ++seiteTok;
  let d = null;
  try { d = await api("GET", "/api/heute"); } catch (e) {}
  if (meins !== seiteTok) return;
  const bloecke = [];
  if (d && d.schritte) {
    const fertig = d.schritte.filter(s => s.erledigt).length;
    bloecke.push(h("div", { class: "seite-block" },
      h("h3", {}, `今天 · ${fertig}/${d.schritte.length}` + (d.streak ? ` · 🔥 ${d.streak}` : "")),
      h("div", { class: "py", style: "letter-spacing:1px;margin-bottom:6px" }, "[" + "■".repeat(fertig) + "□".repeat(d.schritte.length - fertig) + "]"),
      d.schritte.map((s, i) => h("a", { class: "sz", href: "#/heute" },
        h("span", { style: "color:" + (s.erledigt ? "var(--sel)" : "var(--g4)") + ";min-width:18px" }, s.erledigt ? "✓" : i + 1),
        h("span", { style: "flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" }, s.titel, h("span", { class: "dim" }, " · " + (s.regel ? s.regel.titel : s.info)))))));
    bloecke.push(h("div", { class: "seite-block" }, h("h3", {}, "aktuelle lektion"),
      h("a", { href: "#/buch/l/" + d.lektion.id, style: "color:var(--g4)" }, `L${d.lektion.nr ?? ""} · ${d.lektion.titel}`),
      h("div", { class: "tasten", style: "margin-top:10px" },
        h("a", { class: "k klein", href: `#/ueben?lektion=${d.lektion.id}&typ=mix` }, "üben"),
        h("a", { class: "k klein", href: `#/ueben?lektion=${d.lektion.id}&typ=schreiben` }, "schreiben"),
        h("a", { class: "k klein", href: "#/blitz" }, "blitz"))));
  }
  const b = store.get("blitz", { best: 0, gesamt: 0 });
  bloecke.push(h("div", { class: "seite-block" }, h("h3", {}, "zahlen"),
    h("div", { class: "kacheln", style: "grid-template-columns:1fr 1fr;gap:8px" },
      [["heute", heuteGezaehlt()], ["bester combo", b.best], ["streak", d ? d.streak : 0], ["ha offen", d ? d.ha_offen : 0]].map(([t, z]) =>
        h("div", { class: "kachel", style: "padding:8px;box-shadow:none" }, h("b", { style: "font-size:22px" }, z), h("span", { class: "dim" }, t))))));
  const tasten = TASTEN[akt];
  if (tasten) bloecke.push(h("div", { class: "seite-block" }, h("h3", {}, "tasten"),
    tasten.map(([k, t]) => h("div", { class: "sz" }, h("kbd", {}, k), h("span", { class: "dim" }, t)))));
  bloecke.push(h("div", { class: "dim", style: "text-align:center;font-size:11px" }, "汉字 · suckless arcade"));
  el.replaceChildren(...bloecke);
}
