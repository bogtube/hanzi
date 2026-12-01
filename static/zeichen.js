"use strict";
// 汉字 – Zeichen-Details: Klick auf Zeichen im Quiz/Popup -> Overlay mit Strichfolge, Einzelzeichen,
// Aufbau/Herkunft, KI-Erklärung und Beispielsätzen zum Anhören. Eigenständig (app.html + popup.html).
(function () {
  const CJK = /[㐀-鿿]/;
  const css = `
  .zi-ov { position:fixed; inset:0; z-index:60; background:rgba(0,0,0,.6); display:flex; justify-content:center; align-items:flex-start;
           overflow:auto; animation:zi-ein .14s ease-out; -webkit-overflow-scrolling:touch; }
  @keyframes zi-ein { from { opacity:0; transform:scale(.97); } }
  .zi-win { width:100%; max-width:620px; margin:min(5vh,40px) auto; background:var(--g1); border:1px solid var(--sel);
            box-shadow:6px 6px 0 #000; color:var(--g3); font:14px/1.45 var(--mono); text-align:left; }
  body.popup .zi-ov { background:var(--g1); }
  body.popup .zi-win { margin:0; max-width:none; min-height:100vh; border:1px solid var(--sel); box-shadow:none; }
  @media (max-width:640px) { .zi-win { margin:0; min-height:100%; border-width:0; border-top:2px solid var(--sel); box-shadow:none; } }
  .zi-bar { position:sticky; top:0; z-index:2; display:flex; background:var(--g1); border-bottom:1px solid var(--g2); white-space:nowrap; }
  .zi-bar .tag { background:var(--sel); color:var(--g4); padding:4px 10px; font-family:var(--cjk); }
  .zi-bar .t { flex:1; padding:4px 10px; overflow:hidden; text-overflow:ellipsis; }
  .zi-k { background:none; border:0; color:var(--g3); font:inherit; padding:4px 10px; cursor:pointer; }
  .zi-k:hover, .zi-k:focus-visible { background:var(--sel); color:var(--g4); outline:none; }
  .zi-in { padding:14px 18px 20px; }
  .zi-kopf { display:flex; align-items:center; gap:14px; flex-wrap:wrap; }
  .zi-wort { font:64px/1.1 var(--cjk); color:var(--g4); letter-spacing:2px; }
  .zi-wort span { cursor:pointer; } .zi-wort span:hover { color:var(--sel); }
  .zi-py { color:var(--sel); font-size:22px; }
  .zi-de { color:var(--g4); font-size:16px; }
  .zi-en { color:var(--dim,#7a7a7a); font-size:12px; }
  .zi-play { border:1px solid var(--g2); background:var(--g1); color:var(--g4); font:16px var(--mono); padding:6px 12px; cursor:pointer; }
  .zi-play:hover { background:var(--sel); border-color:var(--sel); }
  .zi-h { margin:18px 0 6px; color:var(--dim,#7a7a7a); font-size:12px; text-transform:lowercase; border-bottom:1px solid var(--g2); padding-bottom:2px; }
  .zi-h b { color:var(--sel); font-weight:normal; font-family:var(--cjk); margin-right:6px; }
  .zi-ki { border-left:2px solid var(--sel); padding:4px 10px; margin:6px 0; color:var(--g3); }
  .zi-ki .chip { font-size:10px; color:var(--g1); background:var(--g3); padding:0 4px; margin-right:6px; }
  .zi-warte { color:var(--dim,#7a7a7a); font-size:12px; animation:zi-puls 1.4s ease-in-out infinite; }
  @keyframes zi-puls { 50% { opacity:.4; } }
  .zi-z { display:flex; gap:14px; padding:10px 0; border-bottom:1px dashed var(--g2); }
  .zi-z:last-child { border-bottom:0; }
  .zi-hw { flex:0 0 108px; height:108px; border:1px solid var(--g2); cursor:pointer; position:relative;
           background:linear-gradient(var(--g2),var(--g2)) center/1px 100% no-repeat, linear-gradient(var(--g2),var(--g2)) center/100% 1px no-repeat; }
  .zi-hw .ersatz { font:84px/108px var(--cjk); color:var(--g4); text-align:center; }
  .zi-hw::after { content:"▶"; position:absolute; right:3px; bottom:1px; font-size:10px; color:var(--dim,#7a7a7a); }
  .zi-zt { flex:1; min-width:0; }
  .zi-zt .kz { font:28px var(--cjk); color:var(--g4); margin-right:8px; }
  .zi-zt .py { color:var(--sel); font-size:18px; margin-right:8px; }
  .zi-zt .z2 { margin-top:3px; }
  .zi-zt .dim { color:var(--dim,#7a7a7a); font-size:12px; }
  .zi-chip { font:inherit; display:inline-block; border:1px solid var(--g2); padding:1px 7px; margin:3px 4px 0 0; cursor:pointer; font-size:12px; color:var(--g3); background:none; }
  .zi-chip i { font:normal 16px var(--cjk); color:var(--g4); margin-right:4px; }
  .zi-chip:hover { border-color:var(--sel); color:var(--g4); }
  .zi-s { display:flex; gap:10px; align-items:flex-start; padding:8px 0; border-bottom:1px dashed var(--g2); cursor:pointer; }
  .zi-s:hover .hz { color:var(--g4); }
  .zi-s .knopf { flex:0 0 auto; border:1px solid var(--g2); padding:2px 8px; color:var(--g4); }
  .zi-s:hover .knopf, .zi-s.spielt .knopf { background:var(--sel); border-color:var(--sel); }
  .zi-s .hz { font:20px var(--cjk); color:var(--g3); }
  .zi-s .hz b { color:var(--sel); font-weight:normal; }
  .zi-s .py { color:var(--sel); font-size:12px; opacity:.85; }
  .zi-s .de { font-size:13px; }
  .zi-s .q { font-size:10px; color:var(--dim,#7a7a7a); margin-left:6px; }
  .zi-fuss { color:var(--dim,#7a7a7a); font-size:11px; margin-top:14px; }
  `;
  let stil = null, ov = null, stapel = [], audioEl = null, pollTimer = null, hwPromise = null, keyFn = null;
  const api = { beiAenderung: null };

  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k === "class") e.className = v; else e.setAttribute(k, v);
    }
    for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : String(k));
    return e;
  }
  function hwLaden() {
    if (window.HanziWriter) return Promise.resolve();
    if (!hwPromise) hwPromise = new Promise((ok, err) => { const s = el("script", { src: "/hw/hanzi-writer.min.js" }); s.onload = ok; s.onerror = err; document.head.append(s); });
    return hwPromise;
  }
  function spiel(name) {
    if (!name) return Promise.resolve();
    audioEl = audioEl || new Audio();
    audioEl.src = "/audio/" + encodeURIComponent(name);
    return audioEl.play().catch(() => {});
  }
  async function spielText(text) {
    try { const r = await (await fetch("/api/audio?text=" + encodeURIComponent(text))).json(); return spiel(r.audio); } catch (e) {}
  }
  const farbe = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

  function markiere(satz, w) {
    const teile = satz.split(w), out = [];
    teile.forEach((t, i) => { if (i) out.push(el("b", {}, w)); out.push(t); });
    return out;
  }

  function zeichenKarte(z, nr, refs) {
    const feld = el("div", { class: "zi-hw", title: "strichfolge abspielen" });
    let writer = null;
    const anim = () => writer && writer.animateCharacter();
    feld.addEventListener("click", anim);
    hwLaden().then(() => {
      writer = HanziWriter.create(feld, z.z, {
        width: 108, height: 108, padding: 6, showOutline: true, showCharacter: false,
        strokeColor: farbe("--g4") || "#eee", radicalColor: farbe("--sel") || "#DD7230", outlineColor: farbe("--g2") || "#444",
        strokeAnimationSpeed: 1.4, delayBetweenStrokes: 120,
        charDataLoader: (c, ok, err) => fetch("/hw/data/" + encodeURIComponent(c) + ".json").then(r => { if (!r.ok) throw 0; return r.json(); }).then(ok).catch(err),
        onLoadCharDataError: () => { feld.replaceChildren(el("div", { class: "ersatz" }, z.z)); writer = null; },
      });
      setTimeout(() => writer && writer.animateCharacter(), 250 + nr * 1400);
    }).catch(() => feld.replaceChildren(el("div", { class: "ersatz" }, z.z)));

    const de = el("span", { class: "de" }, z.de || "");
    const herkunftDe = el("div", { class: "z2" });
    refs.push({ z: z.z, de, herkunftDe, hatDe: !!z.de });
    const h = z.herkunft;
    const aufbau = [];
    if (z.teile.length) aufbau.push(el("div", { class: "z2" }, el("span", { class: "dim" }, "teile: "),
      z.teile.map(t => el("button", { class: "zi-chip", onclick: () => oeffnen(t.z, true) }, el("i", {}, t.z), t.de || (t.en || "").split(/[;,]/)[0]))));
    if (z.radikal && !z.teile.some(t => t.z === z.radikal)) aufbau.push(el("div", { class: "z2" }, el("span", { class: "dim" }, "radikal: "),
      el("button", { class: "zi-chip", onclick: () => oeffnen(z.radikal, true) }, el("i", {}, z.radikal), z.radikal_de || "")));
    if (h && h.typ) {
      let txt = h.typ;
      if (h.sinn && h.laut) txt += ` – ${h.sinn}${h.sinn_de ? " (" + h.sinn_de + ")" : ""} gibt die bedeutung, ${h.laut}${h.laut_py ? " (" + h.laut_py + ")" : ""} den klang`;
      aufbau.push(el("div", { class: "z2 dim" }, txt));
    }
    herkunftDe.replaceChildren(z.herkunft_de ? z.herkunft_de : (h && h.hint_en ? el("span", { class: "dim" }, "(en) " + h.hint_en) : ""));
    return el("div", { class: "zi-z" }, feld, el("div", { class: "zi-zt" },
      el("div", {}, el("span", { class: "kz" }, z.z), el("span", { class: "py" }, z.pinyin || ""),
        z.pinyin_einzeln && z.pinyin_einzeln !== z.pinyin ? el("span", { class: "dim" }, `(allein: ${z.pinyin_einzeln}) `) : null, de),
      el("div", { class: "dim" }, (z.en || "").split("; ").slice(0, 3).join("; "), z.striche ? ` · ${z.striche} striche` : ""),
      herkunftDe, ...aufbau,
      z.woerter.length ? el("div", { class: "z2" }, el("span", { class: "dim" }, "auch in: "),
        z.woerter.map(x => el("button", { class: "zi-chip", onclick: () => oeffnen(x.hanzi, true) }, el("i", {}, x.hanzi), x.de))) : null));
  }

  function kiBlock(d) {
    if (d.gebrauch || d.merkhilfe) return el("div", {},
      d.gebrauch ? el("div", { class: "zi-ki" }, el("span", { class: "chip" }, "ki"), d.gebrauch) : null,
      d.merkhilfe ? el("div", { class: "zi-ki" }, el("span", { class: "chip" }, "merk"), d.merkhilfe) : null);
    return d.ki_ausstehend ? el("div", { class: "zi-warte" }, "ki schreibt gerade eine erklärung …") : null;
  }

  function zeichnen(d) {
    const refs = [];
    const titel = ov.querySelector(".zi-bar .t");
    titel.textContent = d.wort + (d.pinyin ? "  " + d.pinyin : "");
    ov.querySelector(".zi-zurueck").style.display = stapel.length > 1 ? "" : "none";
    const kiPlatz = el("div", {}, kiBlock(d));
    const kopf = el("div", { class: "zi-kopf" },
      el("div", { class: "zi-wort" }, [...d.wort].map((c, i) => el("span", { title: "zum zeichen", onclick: () => {
        const k = ov.querySelectorAll(".zi-z")[i]; if (k) k.scrollIntoView({ behavior: "smooth", block: "center" });
        if (d.wort.length === 1) spiel(d.audio);
      } }, c))),
      el("div", {}, el("div", { class: "zi-py" }, d.pinyin || ""), el("div", { class: "zi-de" }, d.de || ""),
        el("div", { class: "zi-en" }, d.en ? "(en) " + d.en : "")),
      el("button", { class: "zi-play", onclick: () => d.audio ? spiel(d.audio) : spielText(d.wort) }, "♪"));
    const saetze = d.saetze.map(s => {
      const zeile = el("div", { class: "zi-s", onclick: async () => {
        zeile.classList.add("spielt"); await spielText(s.hanzi); setTimeout(() => zeile.classList.remove("spielt"), 600); } },
        el("span", { class: "knopf" }, "♪"),
        el("div", {}, el("div", { class: "hz" }, markiere(s.hanzi, d.wort), s.quelle !== "tatoeba" ? el("span", { class: "q" }, s.quelle) : null),
          el("div", { class: "py" }, s.pinyin || ""), el("div", { class: "de" }, s.de || "")));
      return zeile;
    });
    const inhalt = ov.querySelector(".zi-in");
    inhalt.replaceChildren(...[kopf, kiPlatz,
      el("div", { class: "zi-h" }, el("b", {}, d.wort.length > 1 ? "字" : "笔顺"), d.wort.length > 1 ? "die einzelnen zeichen" : "zeichen & strichfolge"),
      d.zeichen.map((z, i) => zeichenKarte(z, i, refs)),
      el("div", { class: "zi-h" }, el("b", {}, "例句"), "beispielsätze – antippen zum anhören"),
      saetze.length ? saetze : el("div", { class: "zi-en" }, "noch keine beispielsätze mit diesem wort."),
      el("div", { class: "zi-fuss" }, "strichfeld antippen = nochmal zeichnen · esc zurück · p anhören")].flat());
    ov.scrollTop = 0;
    keyFn = e => { if (e.key === "p") d.audio ? spiel(d.audio) : spielText(d.wort); };
    if (d.ki_ausstehend) nachladen(d, kiPlatz, refs, 0);
  }

  function nachladen(d, kiPlatz, refs, n) {
    clearTimeout(pollTimer);
    if (n > 60) { kiPlatz.replaceChildren(); return; }
    pollTimer = setTimeout(async () => {
      if (!ov || stapel[stapel.length - 1] !== d.wort) return;
      let neu; try { neu = await (await fetch("/api/zeichen?w=" + encodeURIComponent(d.wort))).json(); } catch (e) { return nachladen(d, kiPlatz, refs, n + 1); }
      if (neu.ki_ausstehend) return nachladen(d, kiPlatz, refs, n + 1);
      kiPlatz.replaceChildren(kiBlock(neu) || "");
      neu.zeichen.forEach((z, i) => {
        const r = refs[i]; if (!r) return;
        if (!r.hatDe && z.de) r.de.textContent = z.de;
        if (z.herkunft_de) r.herkunftDe.textContent = z.herkunft_de;
      });
    }, 4000);
  }

  function geruest() {
    if (!stil) { stil = el("style", {}, css); document.head.append(stil); }
    ov = el("div", { class: "zi-ov", onclick: e => { if (e.target === ov) schliessen(); } },
      el("div", { class: "zi-win", role: "dialog" },
        el("div", { class: "zi-bar" }, el("span", { class: "tag" }, "字典"),
          el("button", { class: "zi-k zi-zurueck", title: "zurück", onclick: zurueck }, "‹"),
          el("span", { class: "t" }), el("button", { class: "zi-k", title: "esc", onclick: schliessen }, "x")),
        el("div", { class: "zi-in" }, el("div", { class: "zi-warte" }, "lädt …"))));
    document.body.append(ov);
    document.addEventListener("keydown", tasten, true);
  }
  function tasten(e) {
    if (!ov) return;
    if (e.target.tagName === "INPUT" && !e.target.disabled && e.key !== "Escape") return;
    e.stopImmediatePropagation();               // Quiz-/Popup-Tasten pausieren, solange das Overlay offen ist
    if (e.key === "Escape" || e.key === "Backspace") { e.preventDefault(); stapel.length > 1 ? zurueck() : schliessen(); }
    else if (keyFn) keyFn(e);
  }
  async function laden(w) {
    clearTimeout(pollTimer);
    ov.querySelector(".zi-in").replaceChildren(el("div", { class: "zi-warte" }, "lädt " + w + " …"));
    try {
      const d = await (await fetch("/api/zeichen?w=" + encodeURIComponent(w))).json();
      if (!ov) return;
      if (d.fehler) return ov.querySelector(".zi-in").replaceChildren(el("div", {}, d.fehler));
      zeichnen(d);
    } catch (e) { if (ov) ov.querySelector(".zi-in").replaceChildren(el("div", {}, "fehler: " + e.message)); }
  }
  function oeffnen(w, weiter) {
    w = [...String(w || "")].filter(c => CJK.test(c)).join("");
    if (!w) return;
    const neu = !ov;
    if (neu) { geruest(); stapel = []; }
    if (!weiter) stapel = [];
    stapel.push(w);
    laden(w);
    if (neu && api.beiAenderung) api.beiAenderung(true);
  }
  function zurueck() { if (stapel.length > 1) { stapel.pop(); laden(stapel[stapel.length - 1]); } }
  function schliessen() {
    if (!ov) return;
    clearTimeout(pollTimer); ov.remove(); ov = null; stapel = []; keyFn = null;
    document.removeEventListener("keydown", tasten, true);
    if (api.beiAenderung) api.beiAenderung(false);
  }
  // Elemente, die auf Klick die Details öffnen (z.B. ".karte .gross")
  function klickbar(selektor) {
    const s = el("style", {}, `${selektor} { cursor:zoom-in; } ${selektor.split(",").map(x => x + ":hover").join(",")} { text-decoration:underline dotted var(--sel); text-underline-offset:6px; text-decoration-thickness:2px; }`);
    document.head.append(s);
    document.addEventListener("click", e => {
      const t = e.target.closest && e.target.closest(selektor);
      if (!t || ov || !CJK.test(t.textContent)) return;
      e.preventDefault(); e.stopPropagation();
      oeffnen(t.textContent);
    }, true);
  }
  Object.assign(api, { oeffnen, schliessen, klickbar, get offen() { return !!ov; } });
  window.ZeichenInfo = api;
})();
