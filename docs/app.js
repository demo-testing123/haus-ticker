"use strict";
const $ = s => document.querySelector(s);
const nr = n => n.toLocaleString("de-DE", { maximumFractionDigits: 0 });
const eur = n => nr(n) + "\u00a0€";
const datum = (t, o = { day: "numeric", month: "short", year: "numeric" }) => new Date(t.length === 10 ? t + "T00:00" : t).toLocaleDateString("de-DE", o);
const lager = {
  lies(k, d) { try { return JSON.parse(localStorage.getItem("hausticker." + k)) ?? d; } catch { return d; } },
  schreib(k, v) { try { localStorage.setItem("hausticker." + k, JSON.stringify(v)); } catch { /* privates Fenster */ } },
};
// Besuch: {zeit, preise:{id: Preis}} hält fest, was zuletzt zu sehen war. Nach 30 Minuten Pause zählt es als neuer Besuch.
const PAUSE = 18e5;
let besuch = lager.lies("besuch2", null), davor = lager.lies("besuch_davor", null);
const gemerkt = new Set(lager.lies("gemerkt", []));
const verborgen = new Set(lager.lies("verborgen", [])); // „Nicht interessant“
const notizen = lager.lies("notizen", {});
let geteilt = []; // Häuser aus einem geschickten Merklisten-Link
const namen = {};
const offen = new Set(); // aufgeklappte Häuser, bleiben beim Neuzeichnen offen
let daten = null, bereich = "haeuser", gesucht = null, zaehler = 0;

const STERN = "m12 3.5 2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9L3.5 9.7l5.9-.8z";
const TEILEN = "M12 15V4m0 0L8 8m4-4 4 4M5 12v7.5h14V12";
const BLATT = "M9 4h10v13H9zM5 8v12h10";
const AUGE = "M3 12s3.5-6.5 9-6.5S21 12 21 12s-3.5 6.5-9 6.5S3 12 3 12zM4 20 20 4";
const KRAN = "M5 21V4h13M5 8h5M10 4v4M16 4v6m-2 3h4v-3h-4zM2.5 21h8";
const PFEIL = "m6 9 6 6 6-6";

function el(tag, attr = {}, ...kinder) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)) {
    if (v === false || v == null) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kinder.flat().filter(k => k != null && k !== false));
  return e;
}
function bild(pfad) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", pfad); s.append(p);
  return s;
}
const HAUS = "M3 11.5 12 4l9 7.5M5.5 10v10h13V10M10 20v-6h4v6";
const TEUER_AB = 4000; // € je m² Wohnfläche. Immowelt nennt für Häuser in Bad Düben rund 770 bis 3.260 €

const sicher = u => /^https?:\/\//.test(u) ? u : "#";
const aussen = (url, attr, ...k) => el("a", { href: sicher(url), target: "_blank", rel: "noopener noreferrer", ...attr }, ...k);

// ---------- Angaben zu einem Haus ----------
const tag = h => h.eingestellt || (h.entdeckt || "").slice(0, 10) || null;
const alter = h => tag(h) ? Math.floor((Date.now() - new Date(tag(h) + "T00:00")) / 864e5) : null;
const istNeu = h => !h.weg && ((davor && h.status === "bestand" && !(h.id in davor.preise)) || (alter(h) !== null && alter(h) <= 7));
function wann(h) {
  if (h.weg) return "weg seit " + datum(h.weg);
  const a = alter(h);
  return a === null ? "Datum unbekannt" : a <= 0 ? "heute" : a === 1 ? "gestern" : a < 14 ? `vor ${a} Tagen` : datum(tag(h));
}
const preis = h => h.preis ? eur(h.preis) : "Preis auf Anfrage";
const zimmer = h => h.zimmer && String(h.zimmer).replace(".", ",");
const eckdaten = h => [h.art, h.wohnflaeche && nr(h.wohnflaeche) + " m²", h.zimmer && zimmer(h) + " Zi.", h.baujahr && "Bj. " + h.baujahr].filter(Boolean).map(t => t.replaceAll(" ", "\u00a0")).join(" · ");
const imOrt = h => h.ort.startsWith("Bad Düben");
const lage = h => h.km ? `${h.ort}, ${h.km}\u00a0km` : h.ort;
const qm = h => h.preis && h.wohnflaeche ? h.preis / h.wohnflaeche : null;
const gasOderOel = h => (h.heizung || []).some(a => a === "Gas" || a === "Öl");
const zuTeuer = h => qm(h) > TEUER_AB;
const nachUnten = h => gasOderOel(h) || zuTeuer(h);
/** Reihenfolge behalten, aber Gas- und Ölheizung und Überteuertes ans Ende stellen */
const ordnen = l => [...l.filter(h => !nachUnten(h)), ...l.filter(nachUnten)];
const sanieren = h => /bedürftig/.test(h.zustand || "");
const grund = h => h.grundstueck ? nr(h.grundstueck) + "\u00a0m² Grundstück" : null;
/** Grunderwerbsteuer Sachsen 5,5 %, Sachsen-Anhalt 5 %; Notar und Grundbuch rund 2 %; Käuferprovision, soweit bekannt */
function nebenkosten(h) {
  if (!h.preis || h.versteigerung) return null;
  const steuer = land(h) === "Sachsen" ? 5.5 : 5, p = h.provision, z = n => String(n).replace(".", ",") + "\u00a0%", dazu = Math.round(h.preis * (steuer + 2 + (p || 0)) / 1e5) * 1000;
  return [`rund ${eur(dazu)}, zusammen ${eur(h.preis + dazu)}`, el("small", {}, `${z(steuer)} Grunderwerbsteuer, etwa 2\u00a0% Notar und Grundbuch, `
    + (p ? `${z(p)} Käuferprovision` : p === 0 ? "keine Käuferprovision" : "dazu vielleicht eine Maklerprovision, sie steht in keiner lesbaren Anzeige"))];
}
/** Amtliche Karten je Bundesland, dort mit der Adresse aus der Anzeige suchen */
const KARTEN = {
  Sachsen: [["Hochwasserkarten", "https://www.umwelt.sachsen.de/umwelt/infosysteme/lhwz/karten-und-geodaten.html"], ["Bodenrichtwerte", "https://www.boris.sachsen.de/bodenrichtwertrecherche-4034.html"]],
  "Sachsen-Anhalt": [["Hochwasserkarten", "http://www.geofachdatenserver.de/de/lhw-hochwassergefahrenkarten.html"], ["Bodenrichtwerte", "https://www.lvermgeo.sachsen-anhalt.de/de/gdp-bodenrichtwerte.html"]],
};
const land = h => String(h.plz).startsWith("06") ? "Sachsen-Anhalt" : "Sachsen";
const kartenlinks = l => KARTEN[l].flatMap(([n, u], i) => [i ? " · " : "", aussen(u, {}, n)]);
/** Hochwasserlage nach den amtlichen Karten Sachsens: kurz für die Liste, ausführlich für die Angaben */
function wasserwarnung(h) {
  const w = h.wasser;
  if (!w || w.stufe === "ort") return null;
  const wo = w.stufe === "hoch" ? "Hochwassergebiet" : w.stufe === "deich" ? "Hochwassergebiet hinter Deich" : w.nahe === 25 ? "Hochwassergebiet direkt daneben" : null;
  return [wo && (w.genau ? wo : "vermutlich " + wo), w.jahre && w.jahre.join(" und ") + " überflutet"].filter(Boolean).join(", ") || null;
}
function hochwasser(h) {
  const w = h.wasser, karte = aussen(KARTEN[land(h)][0][1], {}, "Amtliche Karte"), klein = (...t) => el("small", {}, t.filter(Boolean).join(" ") + " ", karte);
  if (!w) return ["nicht automatisch geprüft", klein(land(h) === "Sachsen" ? "Der Ort ist nicht genau genug bekannt." : "Sachsen-Anhalt gibt seine Karte nicht für automatische Abfragen frei.")];
  if (w.stufe === "ort") return [w.betroffen ? `Teile von ${h.ort} liegen im Hochwassergebiet` : `in ${h.ort} kein Hochwassergebiet eingezeichnet`, klein("Die Anzeige nennt keine genaue Lage.", w.betroffen && "Frag nach der Adresse und sieh dann selbst nach.")];
  const satz = { hoch: "im Hochwassergebiet", deich: "im Hochwassergebiet, durch Deich geschützt", selten: "nur bei Extremhochwasser betroffen", frei: "kein Hochwassergebiet" }[w.stufe];
  return [w.genau ? satz : "vermutlich " + satz, klein(!w.genau && "Die Lage ist nur ungefähr bekannt.",
    w.stufe === "hoch" && `Wird rechnerisch ${w.haeufig ? "schon alle 20 Jahre" : "alle 100 Jahre"} überflutet${w.tiefe ? `, Wasser ${w.tiefe} hoch` : ""}.`,
    w.stufe === "deich" && `Bricht der Schutz bei einem 100-jährlichen Hochwasser, steht das Wasser ${w.tiefe} hoch.`,
    w.jahre && `Fläche war ${w.jahre.join(" und ")} überflutet.`,
    w.nahe && `Weniger als ${w.nahe} m entfernt beginnt ein Hochwassergebiet${w.nahe_stufe === "deich" ? " hinter einem Deich" : ""}.`)];
}
// ---------- Geplante Bauvorhaben ----------
const ARTEN = { wind: "Windkraft", strasse: "Straße", kies: "Kiesabbau", energie: "Energie", solar: "Solar", gewerbe: "Gewerbe", handel: "Einzelhandel", freizeit: "Freizeit", wohnen: "Wohnen", sonst: "Bebauungsplan" };
let plaene = null;
async function holePlaene() {
  if (!plaene) { const r = await fetch("data/plaene.json", { cache: "no-cache" }); if (!r.ok) throw Error(r.status); plaene = await r.json(); }
  return plaene;
}
/** Meter bis zum Rand des Vorhabens, 0 mitten darin. Dieselbe Rechnung steht in plaene.py. */
function abstand(breite, laenge, form) {
  const my = 111320, mx = my * Math.cos(breite * Math.PI / 180);
  let innen = false, nah = 1e9;
  for (const teil of form.teile) {
    const p = teil.map(([x, y]) => [(x - laenge) * mx, (y - breite) * my]);
    if (p.length === 1) nah = Math.min(nah, Math.hypot(...p[0]));
    for (let i = 1; i < p.length; i++) {
      const [x1, y1] = p[i - 1], dx = p[i][0] - x1, dy = p[i][1] - y1, t = Math.max(0, Math.min(1, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy || 1)));
      nah = Math.min(nah, Math.hypot(x1 + t * dx, y1 + t * dy));
      if (form.art === "flaeche" && y1 > 0 !== p[i][1] > 0 && x1 - y1 * dx / dy > 0) innen = !innen;
    }
  }
  return innen ? 0 : nah;
}
const runden = m => m < 1 ? 0 : m < 1000 ? Math.max(100, Math.round(m / 100) * 100) : Math.round(m / 500) * 500;
const weite = m => m < 1000 ? `${m} m` : `${nr1(m / 1000)} km`;
const nr1 = n => n.toLocaleString("de-DE", { maximumFractionDigits: 1 });
/** Ein Vorhaben als Listeneintrag; wo: "entfernt" oder "von der Ortsmitte" */
function vorhaben(v, m, wo) {
  const p = v.form.teile[0], [x, y] = p[p.length >> 1], art = ARTEN[v.art], imPlan = !["wind", "strasse", "kies"].includes(v.art); // nur Bebauungspläne zeigt die amtliche Karte
  return el("li", {}, el("b", {}, v.name), el("span", {}, `${art}, ${m ? `etwa ${weite(m)} ${wo}` : wo === "entfernt" ? "das Haus liegt im Plangebiet" : "in der Ortsmitte"}`),
    el("small", {}, [v.stand, v.ha && `${nr1(v.ha)} ha`, v.datum && "Stand " + datum(v.datum, { month: "long", year: "numeric" })].filter(Boolean).join(", ") + ". ",
      v.link && aussen(v.link, {}, "Quelle"), v.link && imPlan && " · ", imPlan && aussen(`https://rapis.ipm-gis.de/client/?center=${x},${y},4326&level=10`, {}, "Amtliche Karte")));
}
const rapis = () => ["Daten: ", aussen("https://rapis.sachsen.de", {}, `RAPIS Sachsen ${datum(plaene.abruf, { month: "2-digit", year: "numeric" })}`), ", ", aussen("https://www.govdata.de/dl-de/by-2-0", {}, "Lizenz dl-de/by-2-0"), "."];
const MULDE = "https://www.gemeinde-muldestausee.de/Bauen-Wirtschaft-Entwicklung/";
function bauvorhaben(h) {
  const id = "b" + ++zaehler, feld = el("div", { class: "vorhaben", id, hidden: true }), anzahl = h.bau?.nahe.length;
  const knopf = el("button", { class: "knopf zweit", type: "button", "aria-expanded": "false", "aria-controls": id, onclick: async () => {
    if (!feld.firstChild) await fuelle();
    if (!feld.firstChild) return; // nicht geladen, die Meldung steht unten
    feld.hidden = !feld.hidden; knopf.setAttribute("aria-expanded", String(!feld.hidden));
  } }, bild(KRAN), el("span", {}, "Bauvorhaben prüfen" + (anzahl ? ` (${anzahl} in der Nähe)` : "")));
  async function fuelle() {
    if (land(h) !== "Sachsen") {
      feld.append(el("p", {}, "Sachsen-Anhalt hat keine offene Karte mit Bauplänen, deshalb kann der Ticker hier nichts ausmessen."), ...(h.ort.startsWith("Muldestausee") ? [
        el("p", {}, "Die Gemeinde Muldestausee veröffentlicht ihre ", aussen(MULDE + "Planen-Bauen-Wohnen/Bebauungspl%C3%A4ne/", {}, "Bebauungspläne nach Ortsteil"), " und ", aussen(MULDE + "Planen-Bauen-Wohnen/%C3%96ffentlichkeitsbeteiligung-Tr%C3%A4gerbeteiligung/", {}, "laufende Beteiligungen"), "."),
        el("p", {}, "Windräder: Seit Juni 2026 verfolgt die Gemeinde ", aussen(MULDE + "Klima-Energie/Windenergie/", {}, "keine Windparks"), " mehr.")] : [el("p", {}, "Frag beim Bauamt der Gemeinde nach.")]));
      return;
    }
    try { await holePlaene(); } catch { feld.replaceChildren(); melde("Bauvorhaben nicht geladen. Internet prüfen und noch einmal tippen."); return; }
    const liste = el("ul"), kopf = el("p", { "aria-live": "polite" });
    const zeig = (text, funde, wo) => {
      const l = funde.map(([i, m]) => [plaene.vorhaben.find(v => v.id === i), m]).filter(([v]) => v);
      kopf.textContent = text + (l.length ? "" : " In der Nähe ist nichts eingetragen."); liste.replaceChildren(...l.map(([v, m]) => vorhaben(v, m, wo)));
    };
    const g = h.bau?.genau, ort = h.ort.split("-").at(-1);
    zeig(!h.bau ? "Der Ort ist nicht genau genug bekannt." : g === null ? `Die Anzeige nennt keine genaue Lage. Gemessen ist ab der Ortsmitte von ${ort}.` : g ? "Gemessen ab der Adresse in der Anzeige." : "Die Lage ist nur ungefähr bekannt, die Entfernungen deshalb auch.", h.bau?.nahe || [], g === null ? "von der Ortsmitte" : "entfernt");
    if (!h.bau) kopf.textContent = "Der Ort ist nicht genau genug bekannt. Mit der Adresse geht es.";
    const eingabe = el("input", { id: id + "a", type: "text", autocomplete: "off", placeholder: "Straße und Hausnummer" }), los = el("button", { class: "knopf", type: "submit" }, "Prüfen");
    const formular = el("form", { onsubmit: async e => {
      e.preventDefault(); if (!eingabe.value.trim()) return eingabe.focus();
      los.disabled = true;
      try {
        const o = await sucheAdresse(eingabe.value.trim(), h);
        if (!o) { kopf.textContent = "Diese Adresse wurde nicht gefunden. Schreib Straße, Hausnummer und Ort."; liste.replaceChildren(); return; }
        const funde = plaene.vorhaben.map(v => [v.id, abstand(+o.lat, +o.lon, v.form), v.art]).filter(([, m, a]) => m <= plaene.reichweite[a]).sort((a, b) => a[1] - b[1]).map(([i, m]) => [i, runden(m)]);
        const a = o.address || {}, wo = [[a.road || o.name, a.house_number].filter(Boolean).join(" "), a.village || a.town || a.hamlet || a.municipality].filter(Boolean).join(", ");
        zeig(`Gemessen ab ${wo}.${a.house_number ? "" : " Die Hausnummer wurde nicht gefunden, die Entfernungen sind deshalb ungefähr."}`, funde, "entfernt");
      } catch { kopf.textContent = "Die Adresssuche antwortet gerade nicht. Versuch es später noch einmal."; } finally { los.disabled = false; }
    } }, el("label", { for: id + "a" }, g ? "Andere Adresse prüfen" : "Mit Adresse genau prüfen"), el("div", {}, eingabe, los), el("small", {}, "Zum Suchen geht die Adresse an ", aussen("https://www.openstreetmap.org/copyright", {}, "OpenStreetMap"), ". Der Ticker speichert sie nicht."));
    feld.append(kopf, liste, formular, el("small", {}, "Einzelne Baugenehmigungen, etwa für ein Haus nebenan, stehen nicht darin. Die kennt das Bauamt. ", ...rapis()));
  }
  return el("div", { class: "bau" }, knopf, feld);
}
async function sucheAdresse(text, h) {
  const ort = h.ort.split("-")[0], frage = /,|\d{5}/.test(text) ? text : `${text}, ${h.plz} ${ort}`;
  const r = await fetch("https://nominatim.openstreetmap.org/search?" + new URLSearchParams({ format: "jsonv2", addressdetails: 1, limit: 1, countrycodes: "de", bounded: 1, viewbox: "12.38,51.72,12.80,51.46", "accept-language": "de", q: frage }));
  if (!r.ok) throw Error(r.status);
  return (await r.json())[0];
}
/** Checkliste: true und false stehen in der Anzeige, sonst sagt sie nichts dazu */
const PUNKTE = { fussboden: ["Fußbodenheizung", "eine Fußbodenheizung"], solar: ["Solaranlage", "eine Solaranlage"], keller: ["Keller", "einen Keller"] };
const hat = (h, k) => h.ausstattung?.[k];
const gewaehlt = () => Object.keys(PUNKTE).filter(k => $(`[name=${k}]`).checked);
/** Mittlerer Quadratmeterpreis aller Bestandshäuser im Ticker, ohne Wochenendhäuser */
function mitte() {
  const w = daten.haeuser.filter(h => !h.weg && h.status === "bestand" && h.art !== "Wochenendhaus" && qm(h)).map(qm).sort((a, b) => a - b);
  return w.length > 9 ? (w[w.length >> 1] + w[(w.length - 1) >> 1]) / 2 : null;
}
/** Steht das Haus nur noch in Sammelsuchen, ist es beim Makler oft schon weg */
const nurSammelsuche = h => h.links.length > 0 && h.links.every(l => (daten.quellen.find(q => q.id === l.quelle)?.art || "").startsWith("Sammelsuche"));
const heizung = h => h.heizung?.length ? h.heizung.join(" und ") : null;
/** Titelfoto direkt vom Portal; klappt eines nicht, das nächste, sonst ein Platzhalter */
function foto(h, klasse, alt) {
  const rahmen = el("div", { class: klasse }), quellen = (h.bilder || []).filter(u => /^https:\/\//.test(u));
  const naechstes = () => {
    const u = quellen.shift();
    if (!u) { rahmen.replaceChildren(bild(HAUS)); return; }
    const i = el("img", { alt, loading: klasse === "foto" ? "lazy" : null, decoding: "async", onerror: naechstes }); i.src = u;
    rahmen.replaceChildren(i);
  };
  naechstes();
  return rahmen;
}
/** Mehrere Fotos zum Wischen. Geladen wird nur, was gleich zu sehen ist. */
const fotoAdresse = (u, breite) => u.includes("mms.immowelt.de") ? `${u}?w=${breite}` : u;
function galerie(h, start = 0, gross = false) {
  const alle = (h.fotos || []).filter(u => /^https:\/\//.test(u));
  if (alle.length < 2) return foto(h, "titelfoto", "Titelfoto der Anzeige");
  const zahl = el("span", { class: "fotozahl", "aria-live": "polite" }), streifen = el("div", { class: "streifen", tabindex: "0", role: "group", "aria-label": "Fotos zum Wischen" });
  const bilder = alle.map((u, i) => {
    const b = el("img", { alt: `Foto ${i + 1} von ${alle.length}`, decoding: "async", onclick: gross ? null : () => zeigeGross(h, stelle()), onerror: () => { b.remove(); lade(); } });
    b.dataset.src = fotoAdresse(u, gross ? 1440 : 800);
    return b;
  });
  const da = () => bilder.filter(b => b.isConnected), stelle = () => Math.min(da().length - 1, Math.max(0, Math.round(streifen.scrollLeft / (streifen.clientWidth || 1))));
  const zu = i => streifen.scrollTo({ left: i * streifen.clientWidth, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
  function lade(i = stelle()) {
    const l = da();
    if (!l.length) { rahmen.replaceWith(foto(h, "titelfoto", "Titelfoto der Anzeige")); return; }
    for (const b of l.slice(Math.max(0, i - 1), i + 3)) if (!b.src) b.src = b.dataset.src;
    zahl.textContent = `${i + 1} / ${l.length}`; zurueck.disabled = i === 0; vor.disabled = i === l.length - 1;
  }
  const pfeil = (klasse, text, n) => el("button", { class: "blaettern " + klasse, type: "button", "aria-label": text, onclick: () => zu(stelle() + n) }, bild(PFEIL));
  const zurueck = pfeil("links", "Voriges Foto", -1), vor = pfeil("rechts", "Nächstes Foto", 1);
  streifen.append(...bilder); streifen.addEventListener("scroll", () => lade(), { passive: true });
  const rahmen = el("div", { class: gross ? "galerie gross" : "galerie" }, streifen, zurueck, vor, zahl);
  requestAnimationFrame(() => { streifen.scrollLeft = start * streifen.clientWidth; lade(start); });
  return rahmen;
}
function zeigeGross(h, i) {
  const d = $("#fotos");
  d.replaceChildren(galerie(h, i, true), el("button", { class: "schliessen", type: "button", "aria-label": "Fotos schließen", onclick: () => d.close() }, bild("M6 6l12 12M18 6 6 18")));
  d.showModal(); d.querySelector(".streifen").focus();
}
function preissprung(h) {
  if (h.preise.length < 2) return null;
  const d = h.preise.at(-1).preis - h.preise.at(-2).preis;
  return el("span", { class: d < 0 ? "runter" : "rauf" }, (d < 0 ? "▼ " : "▲ ") + eur(Math.abs(d)));
}
function merkknopf(h) {
  const k = el("button", { class: "merken", type: "button", "data-merken": h.id, "aria-pressed": String(gemerkt.has(h.id)), "aria-label": "Merken: " + h.titel }, bild(STERN));
  k.addEventListener("click", () => {
    gemerkt.has(h.id) ? gemerkt.delete(h.id) : gemerkt.add(h.id);
    lager.schreib("gemerkt", [...gemerkt]);
    document.querySelectorAll(`[data-merken="${h.id}"]`).forEach(x => x.setAttribute("aria-pressed", String(gemerkt.has(h.id))));
    merkzahl();
    if (bereich === "gemerkt") zeichneGemerkt();
  });
  return k;
}
/** Fertiger Text für den Anbieter: fragt genau nach dem, was in den Anzeigen fehlt */
function anfrage(h) {
  const haken = (h.hinweise || []).join(" "), unklar = gewaehlt().filter(k => hat(h, k) === undefined);
  const fragen = [nurSammelsuche(h) && "Ist das Haus noch zu haben?", !h.preis && "Wie hoch ist der Kaufpreis?", /vermietet/.test(haken) && "Was ist vermietet, zu welcher Miete, und wann könnte ich selbst einziehen?", /bezugsfrei/.test(haken) && "Ab wann könnte ich einziehen?", /Wohnrecht/.test(haken) && "Welches Wohnrecht oder welcher Nießbrauch besteht?",
    sanieren(h) && "Was muss gemacht werden, etwa an Dach, Elektrik und Leitungen?", heizung(h) ? "Wie alt ist die Heizung, und wann wurde sie zuletzt gewartet?" : "Welche Heizung ist eingebaut, und wie alt ist sie?", !h.baujahr && "Wann wurde das Haus gebaut?",
    !h.grundstueck && "Wie groß ist das Grundstück?", !h.energieklasse && "Welche Energieklasse steht im Energieausweis?", h.provision == null && "Fällt eine Käuferprovision an, und wie hoch ist sie?", !h.wasser?.genau && "Wie lautet die genaue Adresse?", unklar.length && `Gibt es ${unklar.map(k => PUNKTE[k][1]).join(" und ")}?`, "War das Grundstück schon von Hochwasser betroffen, etwa 2002 oder 2013?", "Sind in der Nachbarschaft Bauvorhaben geplant?", "Wann wäre eine Besichtigung möglich?"].filter(Boolean);
  return `Guten Tag,\n\nich interessiere mich für Ihr Angebot „${h.titel}“ in ${h.ort}${h.preis ? ` für ${eur(h.preis)}` : ""}. Können Sie mir bitte noch sagen:\n\n${fragen.map(f => "- " + f).join("\n")}\n\nVielen Dank und freundliche Grüße\n`;
}
async function kopiere(t, knopf) {
  const s = knopf.querySelector("span"), vorher = s.textContent;
  try { await navigator.clipboard.writeText(t); s.textContent = "Kopiert"; } catch { s.textContent = "Kopieren nicht möglich"; }
  setTimeout(() => s.textContent = vorher, 2500);
}
/** Alle Angaben zu einem Haus; wird erst beim Aufklappen gebaut */
function angaben(h) {
  const status = { bestand: "Bestandshaus", neubau: "Neubau, aussortiert", unklar: "nicht sicher zuzuordnen" }[h.status];
  const zeilen = [["Achtung", [...(h.hinweise || []), nurSammelsuche(h) && "steht nur in Sammelsuchen, vielleicht schon verkauft"].filter(Boolean).join(", ")], ["Hausart", h.art], ["Wohnfläche", h.wohnflaeche && nr(h.wohnflaeche) + " m²"], ["Grundstück", h.grundstueck && nr(h.grundstueck) + " m²"], ["Zimmer", zimmer(h)], ["Baujahr", h.baujahr],
    ["Heizung", h.status !== "neubau" && (heizung(h) || "nicht angegeben, bitte nachfragen")], ["Energieklasse", h.energieklasse], ["Zustand", h.zustand], ["Ausstattung", h.status !== "neubau" && Object.entries(PUNKTE).flatMap(([k, [n]]) => el("span", { class: "punkt" }, `${n}: ${hat(h, k) ? "ja" : hat(h, k) === false ? "nein" : "keine Angabe"}`))], ["Preis je m²", qm(h) && [eur(qm(h)), h.status !== "neubau" && mitte() && el("small", {}, `mittlerer Wert im Ticker: ${eur(mitte())}`)].filter(Boolean)], ["Nebenkosten", h.status !== "neubau" && nebenkosten(h)],
    ["Einordnung", h.baujahr ? status : `${status} (${h.grund})`], ["Versteigerung", h.versteigerung], ["Ort", `${h.plz || ""} ${h.ort}`.trim()], ["Entfernung", h.km > 0 && `etwa ${h.km} km bis Bad Düben (Luftlinie)`], ["Hochwasser", h.status !== "neubau" && hochwasser(h)], ["Bodenwert", h.status !== "neubau" && [aussen(KARTEN[land(h)][1][1], {}, "Bodenrichtwert nachsehen")]], ["Anbieter", h.anbieter.join(", ")],
    ["Online", wann(h)], ["Preisverlauf", h.preise.length > 1 && h.preise.map(p => `${datum(p.datum)}: ${eur(p.preis)}`).join(", ")]].filter(z => z[1]);
  return [galerie(h),
    el("div", { class: "blatt" },
      el("h3", {}, h.titel),
      el("dl", { class: "tafel" }, ...zeilen.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, ...(Array.isArray(v) ? v : [String(v)]))])),
      h.status !== "neubau" && !h.weg && bauvorhaben(h),
      el("div", { class: "ziele" }, ...h.links.map((l, i) => aussen(l.url, { class: i ? "knopf zweit" : "knopf" }, (i ? "Auch bei " : "Anzeige öffnen bei ") + (namen[l.quelle] || l.quelle))),
        h.status !== "neubau" && !h.weg && el("button", { class: "knopf zweit", type: "button", onclick: e => kopiere(anfrage(h), e.currentTarget) }, bild(BLATT), el("span", {}, "Anfrage kopieren")),
        el("button", { class: "knopf zweit", type: "button", onclick: e => teilen(h, e.currentTarget) }, bild(TEILEN), el("span", {}, "Teilen"))),
      h.status !== "neubau" && notizfeld(h),
      !h.weg && h.status !== "neubau" && el("button", { class: "knopf zweit weglegen", type: "button", onclick: () => weglegen(h) }, bild(AUGE), el("span", {}, verborgen.has(h.id) ? "Wieder in der Liste zeigen" : "Nicht interessant, ausblenden")),
      el("p", { class: "leise" }, "Weitere Bilder und die Beschreibung stehen in der Originalanzeige."))];
}
function notizfeld(h) {
  const id = "n" + zaehler, feld = el("textarea", { id, rows: "2", placeholder: "Zum Beispiel: Besichtigung am Freitag, 15 Uhr" });
  feld.value = notizen[h.id] || "";
  feld.addEventListener("input", () => {
    if (feld.value.trim()) notizen[h.id] = feld.value; else delete notizen[h.id];
    lager.schreib("notizen", notizen);
    document.querySelectorAll(`[data-haus="${h.id}"] .notiz`).forEach(n => { n.textContent = notizen[h.id] || ""; n.hidden = !notizen[h.id]; });
  });
  return el("div", { class: "notizfeld" }, el("label", { for: id }, "Meine Notiz"), feld);
}
function weglegen(h, zurueck = false) {
  const war = verborgen.has(h.id);
  war ? verborgen.delete(h.id) : verborgen.add(h.id);
  lager.schreib("verborgen", [...verborgen]);
  if (!war) offen.delete(h.id);
  zeichneListen();
  if (zurueck) springe(h.id); else melde(war ? "Steht wieder in der Liste." : "Ausgeblendet. Zu finden unter „Aussortiert“.", war ? null : () => weglegen(h, true));
}
let meldeuhr;
function melde(text, rueckgaengig) {
  const m = $("#meldung"); clearTimeout(meldeuhr);
  m.replaceChildren(el("span", {}, text), ...(rueckgaengig ? [el("button", { type: "button", onclick: () => { m.hidden = true; rueckgaengig(); } }, "Rückgängig")] : []));
  m.hidden = false; meldeuhr = setTimeout(() => { m.hidden = true; }, 7000);
}
function karte(h, ohneAngabe) {
  const achtung = [...(h.hinweise || []), wasserwarnung(h)].filter(Boolean);
  const id = "a" + ++zaehler, mehr = el("div", { class: "mehr", id, hidden: true });
  const knopf = el("button", { class: "haus", type: "button", "aria-expanded": "false", "aria-controls": id, onclick() { umklappen(mehr.hidden); } },
    foto(h, "foto", ""),
    el("span", { class: "text" },
      el("span", { class: "zeile" }, el("span", { class: "preis" }, preis(h)), istNeu(h) && el("span", { class: "neu" }, "NEU"), preissprung(h), el("span", { class: "wann" }, wann(h))),
      el("span", { class: "eck" }, eckdaten(h)),
      h.status !== "neubau" && achtung.length ? el("span", { class: "haken-zeile" }, "Achtung: " + achtung.join(", ")) : null,
      h.status === "neubau" ? el("span", { class: "merkmale" }, h.grund) : el("span", { class: "merkmale" }, el("span", { class: "ort" }, lage(h)), el("span", { class: gasOderOel(h) ? "minus" : null }, heizung(h) ? "Heizung: " + heizung(h) : "Heizung unbekannt"),
        qm(h) && el("span", { class: zuTeuer(h) ? "minus" : null }, eur(qm(h)) + " je m²"), grund(h) && el("span", {}, grund(h)), h.zustand && el("span", { class: sanieren(h) ? "minus" : null }, h.zustand)),
      ohneAngabe && el("span", { class: "merkmale" }, "Keine Angabe: " + ohneAngabe.join(", ")),
      el("span", { class: "notiz", hidden: !notizen[h.id] }, notizen[h.id] || "")),
    el("span", { class: "pfeil" }, bild(PFEIL)));
  function umklappen(auf) {
    if (auf && !mehr.firstChild) mehr.append(...angaben(h));
    mehr.hidden = !auf; knopf.setAttribute("aria-expanded", String(auf));
    auf ? offen.add(h.id) : offen.delete(h.id);
  }
  if (offen.has(h.id)) umklappen(true);
  return el("li", { "data-haus": h.id }, knopf, merkknopf(h), mehr);
}
function karten(l, fehlt) {
  const oben = l.filter(h => !nachUnten(h)), unten = l.filter(nachUnten), eine = h => karte(h, fehlt?.(h));
  return [...oben.map(eine), unten.length && oben.length ? el("li", { class: "trenner" }, `Mit Gas- oder Ölheizung oder über ${eur(TEUER_AB)} je m²`) : null, ...unten.map(eine)].filter(Boolean);
}
const mal = (n, eins, viele) => `${n} ${n === 1 ? eins : viele}`;
const leer = t => el("li", { class: "leer" }, t);

// ---------- Neuigkeiten seit dem letzten Besuch ----------
function merkeBesuch() {
  const jetzt = Date.now(), best = daten.haeuser.filter(h => !h.weg && h.status === "bestand");
  if (besuch && jetzt - besuch.zeit > PAUSE) lager.schreib("besuch_davor", davor = besuch);
  lager.schreib("besuch2", besuch = { zeit: jetzt, preise: Object.fromEntries(best.map(h => [h.id, h.preis])) });
}
function zeichneNeues() {
  const k = $("#neues"), sprung = h => el("a", { href: "#/haus/" + h.id }, `${preis(h)}, ${h.ort}`);
  const zeile = (titel, l, zusatz) => l.length ? el("p", {}, el("b", {}, titel + ": "), ...l.flatMap((h, i) => [i ? " · " : "", sprung(h), zusatz ? zusatz(h) : ""])) : null;
  const sicht = daten.haeuser.filter(h => h.status === "bestand" && !verborgen.has(h.id)), alt = davor?.preise || {};
  const zeilen = !davor ? [] : [
    zeile("Neu", sicht.filter(h => !h.weg && !(h.id in alt))),
    zeile("Günstiger", sicht.filter(h => !h.weg && h.preis && alt[h.id] > h.preis), h => ` (vorher ${eur(alt[h.id])})`),
    zeile("Teurer", sicht.filter(h => !h.weg && alt[h.id] && h.preis > alt[h.id]), h => ` (vorher ${eur(alt[h.id])})`),
    zeile("Nicht mehr im Angebot", sicht.filter(h => h.weg && h.id in alt))].filter(Boolean);
  k.hidden = !zeilen.length;
  if (zeilen.length) k.replaceChildren(el("h2", {}, "Seit deinem letzten Besuch"), el("p", { class: "leise" }, datum(new Date(davor.zeit).toISOString(), { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })), ...zeilen);
}

// ---------- Bereiche ----------
let auchOffene = false; // Häuser zeigen, deren Anzeige zu einem Punkt der Checkliste nichts sagt
function zeichneHaeuser() {
  const f = new FormData($("#filter")), g = k => f.get(k), alle = daten.haeuser.filter(h => !h.weg && h.status === "bestand"), best = alle.filter(h => h.id === gesucht || !verborgen.has(h.id));
  const mitFreizeit = g("freizeit") || g("art") === "Wochenendhaus";
  const passt = best.filter(h => h.id === gesucht || (mitFreizeit || h.art !== "Wochenendhaus") && (!g("flaeche") || h.wohnflaeche >= +g("flaeche")) && (!g("art") || h.art === g("art"))
    && !(g("ohnegasoel") && gasOderOel(h)) && !(g("ohnesanierung") && sanieren(h)) && (!g("umkreis") || (g("umkreis") === "0" ? imOrt(h) : h.km != null && h.km <= +g("umkreis"))));
  const punkte = gewaehlt(), jahr = g("alter") ? new Date().getFullYear() - g("alter") : null;
  const fehlt = h => [jahr && !h.baujahr && "Baujahr", ...punkte.filter(k => hat(h, k) === undefined).map(k => PUNKTE[k][0])].filter(Boolean);
  const l = passt.filter(h => h.id === gesucht || (!g("preis") || (h.preis && h.preis <= +g("preis"))) && !(jahr && h.baujahr && h.baujahr < jahr) && !punkte.some(k => hat(h, k) === false));
  const inf = x => x || Infinity;
  if (g("sort") === "preis") l.sort((a, b) => inf(a.preis) - inf(b.preis));
  if (g("sort") === "qm") l.sort((a, b) => inf(qm(a)) - inf(qm(b)));
  if (g("sort") === "nah") l.sort((a, b) => a.km - b.km);
  if (g("sort") === "grund") l.sort((a, b) => (b.grundstueck || 0) - (a.grundstueck || 0));
  const treffer = l.filter(h => h.id === gesucht || !fehlt(h).length), vielleicht = l.filter(h => !treffer.includes(h));
  const worum = [...new Set(vielleicht.flatMap(fehlt))].join(", ").replace(/, ([^,]+)$/, " oder $1"), auf = auchOffene || !treffer.length;
  $("#liste").replaceChildren(...(treffer.length ? karten(treffer) : [leer(vielleicht.length ? "Kein Haus erfüllt nach der Anzeige sicher alle Punkte." : "Mit diesen Filtern ist kein Haus dabei. Stell einen Punkt lockerer ein.")]),
    ...(vielleicht.length ? [el("li", { class: "trenner vielleicht" }, el("span", {}, `${mal(vielleicht.length, "weiteres Haus", "weitere Häuser")}: Die Anzeige sagt nichts zu ${worum}.`),
      treffer.length ? el("button", { class: "knopf zweit", type: "button", "aria-expanded": String(auf), onclick: () => { auchOffene = !auchOffene; zeichneHaeuser(); } }, auf ? "Zuklappen" : "Trotzdem ansehen") : null), ...(auf ? karten(vielleicht, fehlt) : [])] : []));
  const freizeit = mitFreizeit || g("art") ? 0 : best.filter(h => h.art === "Wochenendhaus").length, ohnePreis = g("preis") ? passt.filter(h => !h.preis).length : 0;
  $("#zahl").textContent = [treffer.length === best.length ? `${best.length} Häuser` : `${treffer.length} von ${best.length} Häusern`, vielleicht.length && `${vielleicht.length} weitere ohne Angabe`, freizeit && mal(freizeit, "Wochenendhaus", "Wochenendhäuser") + " ausgeblendet",
    ohnePreis && `${ohnePreis} ohne Preisangabe ausgeblendet`, alle.length > best.length && `${alle.length - best.length} von dir ausgeblendet`].filter(Boolean).join(", ");
  const text = n => $(`[name=${n}]`).selectedOptions[0]?.textContent;
  $("#filter-aktiv").textContent = [text("sort"), g("preis") && "bis " + text("preis"), g("flaeche") && "ab " + text("flaeche"), g("art"), jahr && "ab Baujahr " + jahr, ...punkte.map(k => PUNKTE[k][0]), g("ohnegasoel") && "ohne Gas und Öl", g("ohnesanierung") && "ohne Sanierungsfälle", g("umkreis") && text("umkreis"), g("freizeit") && "mit Wochenendhäusern"].filter(Boolean).join(" · ");
  $("#zuruecksetzen").hidden = !(jahr || punkte.length || g("preis") || g("flaeche") || g("art") || g("ohnegasoel") || g("ohnesanierung") || g("umkreis"));
  const unklar = daten.haeuser.filter(h => !h.weg && h.status === "unklar" && !verborgen.has(h.id)).length;
  $("#unklar-hinweis").hidden = !unklar;
  $("#unklar-hinweis").replaceChildren(`${mal(unklar, "weiteres Angebot ließ", "weitere Angebote ließen")} sich nicht sicher als Bestandshaus einordnen. `, el("a", { href: "#/aussortiert" }, "Selbst ansehen"));
}
function zeichneGemerkt() {
  const l = daten.haeuser.filter(h => gemerkt.has(h.id)), neu = daten.haeuser.filter(h => geteilt.includes(h.id) && !gemerkt.has(h.id));
  $("#liste-teilen").hidden = !l.length;
  $("#geschickt").hidden = !geteilt.length;
  $("#geschickt-text").textContent = neu.length ? `Dir ${neu.length === 1 ? "wurde ein Haus" : `wurden ${neu.length} Häuser`} geschickt:` : "Die geschickten Häuser hast du schon gemerkt, oder sie sind nicht mehr im Ticker.";
  $("#uebernehmen").hidden = !neu.length;
  $("#l-geschickt").replaceChildren(...neu.map(h => karte(h))); $("#l-geschickt").hidden = !neu.length;
  $("#l-gemerkt").replaceChildren(...(l.length ? karten(l) : [leer("Noch nichts gemerkt. Tippe bei einem Haus auf den Stern, dann steht es hier.")]));
}
function merkzahl() {
  const n = daten.haeuser.filter(h => gemerkt.has(h.id)).length;
  $("#z-gemerkt").hidden = !n; $("#z-gemerkt").textContent = n;
}
function kasten(id, titel, l) {
  const d = $(id); d.hidden = !l.length;
  d.querySelector("summary").textContent = `${titel} (${l.length})`;
  d.querySelector("ul").replaceChildren(...l.map(h => karte(h)));
}
function zeichneAussortiert() {
  const a = daten.haeuser.filter(h => !h.weg);
  kasten("#d-verborgen", "Von dir ausgeblendet", a.filter(h => verborgen.has(h.id)));
  kasten("#d-unklar", "Nicht sicher zuzuordnen", a.filter(h => h.status === "unklar" && !verborgen.has(h.id)));
  kasten("#d-weg", "Nicht mehr im Angebot", daten.haeuser.filter(h => h.weg && h.status === "bestand"));
  kasten("#d-neubau", "Neubau", a.filter(h => h.status === "neubau"));
}
function laufband(l) {
  const eintrag = (h, zu) => el("a", { href: "#/haus/" + h.id, tabindex: zu ? "-1" : null, "aria-hidden": zu ? "true" : null }, `${wann(h)}: ${preis(h)} · ${h.ort} · ${eckdaten(h)}`);
  const n = ordnen(l.filter(tag)).slice(0, 10);
  $("#band").hidden = !n.length; $("#lauf").style.setProperty("--dauer", n.length * 6 + "s");
  $("#lauf").replaceChildren(...n.map(h => eintrag(h, false)), ...n.map(h => eintrag(h, true)));
}
function zeichneStand() {
  const min = Math.round((Date.now() - new Date(daten.stand)) / 6e4);
  const vor = min < 2 ? "gerade eben" : min < 60 ? `vor ${min} Minuten` : min < 120 ? "vor einer Stunde" : min < 2880 ? `vor ${Math.round(min / 60)} Stunden` : `vor ${Math.round(min / 1440)} Tagen`;
  $("#stand").textContent = (navigator.onLine ? "" : "Offline. ") + `${daten.haeuser.filter(h => !h.weg && h.status === "bestand").length} Bestandshäuser bis ${daten.umkreis || 0} km, Stand ${vor}`;
}
function zeichneListen() {
  laufband(daten.haeuser.filter(h => !h.weg && h.status === "bestand" && h.art !== "Wochenendhaus" && !verborgen.has(h.id)));
  zeichneNeues(); zeichneHaeuser(); zeichneGemerkt(); zeichneAussortiert();
}
function zeichneAlles() {
  const a = daten.haeuser.filter(h => !h.weg), best = a.filter(h => h.status === "bestand");
  daten.quellen.forEach(q => namen[q.id] = q.name);
  const wahl = $("[name=art]"), jetzt = wahl.value, arten = [...new Set(best.map(h => h.art))].sort();
  wahl.replaceChildren(el("option", { value: "" }, "alle"), ...arten.map(x => el("option", { value: x }, x)));
  wahl.value = arten.includes(jetzt) ? jetzt : "";
  zeichneStand(); zeichneListen(); merkzahl();
  $("#quellen").replaceChildren(...daten.quellen.map(q => el("li", {}, aussen(q.start, {}, q.name), el("span", {}, q.anzahl === 1 ? "1 Anzeige" : q.anzahl + " Anzeigen"),
    q.ok ? el("small", {}, q.art + (q.hinweis ? ", teilweise gelesen: " + q.hinweis : ""))
      : el("small", { class: "aus" }, "Gerade nicht lesbar" + (q.letzter_erfolg ? `, zuletzt gelesen am ${datum(q.letzter_erfolg)}. Bekannte Häuser bleiben zehn Tage im Ticker.` : `: ${q.hinweis}`)))));
  $("#pruefen").replaceChildren(...Object.keys(KARTEN).map(l => el("li", {}, el("b", {}, l + ": "), ...kartenlinks(l))));
  $("#alle-vorhaben").ontoggle = async e => {
    if (!e.target.open || $("#vorhaben").firstChild) return;
    try { await holePlaene(); } catch { e.target.open = false; melde("Bauvorhaben nicht geladen. Internet prüfen und noch einmal tippen."); return; }
    const l = plaene.vorhaben.map(v => [v, abstand(51.592, 12.585, v.form)]).filter(([, m]) => m < 12000).sort((a, b) => a[1] - b[1]);
    $("#vorhaben").replaceChildren(...l.map(([v, m]) => vorhaben(v, runden(m), "vom Zentrum Bad Düben"))); $("#rapis").replaceChildren(...rapis());
  };
  $("#selbst").replaceChildren(...daten.nur_link.map(n => el("li", {}, aussen(n.url, {}, n.name))));
}

// ---------- Zu einem Haus springen (Laufband, geteilter Link) ----------
function springe(id) {
  const h = daten.haeuser.find(x => x.id === id);
  if (!h) { history.replaceState(null, "", "#/" + bereich); $("#stand").textContent = "Dieses Haus ist nicht mehr im Ticker."; return; }
  const inListe = h.status === "bestand" && !h.weg;
  gesucht = id; offen.add(id); // wird auch gezeigt, wenn der Filter es sonst ausblendet
  zeige(inListe ? "haeuser" : "aussortiert");
  if (inListe) zeichneHaeuser(); else { zeichneAussortiert(); $(h.weg ? "#d-weg" : "#d-" + h.status).open = true; }
  gesucht = null;
  history.replaceState(null, "", "#/" + bereich);
  const ziel = $(`#s-${bereich} [data-haus="${id}"]`);
  ziel.scrollIntoView({ block: "start" }); ziel.querySelector(".haus").focus({ preventScroll: true });
}
const kurz = h => `${preis(h)} · ${h.ort} · ${eckdaten(h)}`;
async function schicke(titel, text, weg, knopf) {
  const url = location.origin + location.pathname + weg;
  try {
    if (navigator.share) await navigator.share({ title: titel, text, url });
    else await kopiere(`${titel}\n${text}\n${url}`, knopf);
  } catch { /* abgebrochen */ }
}
const teilen = (h, knopf) => schicke(h.titel, kurz(h), "#/haus/" + h.id, knopf);
$("#liste-teilen").prepend(bild(TEILEN));
$("#liste-teilen").addEventListener("click", e => {
  const l = daten.haeuser.filter(h => gemerkt.has(h.id)); // Notizen bleiben auf dem Gerät
  schicke("Meine Merkliste aus dem Haus-Ticker", l.map(h => "- " + kurz(h)).join("\n"), "#/liste/" + l.map(h => h.id).join(","), e.currentTarget);
});
$("#uebernehmen").addEventListener("click", () => {
  const n = daten.haeuser.filter(h => geteilt.includes(h.id) && !gemerkt.has(h.id));
  n.forEach(h => gemerkt.add(h.id)); lager.schreib("gemerkt", [...gemerkt]);
  geteilt = []; merkzahl(); zeichneListen(); melde(mal(n.length, "Haus", "Häuser") + " gemerkt.");
});
$("#verwerfen").addEventListener("click", () => { geteilt = []; zeichneGemerkt(); });

// ---------- Wege: #/haeuser, #/gemerkt, #/aussortiert, #/mehr, #/haus/<id> und #/liste/<id>,<id> ----------
const BEREICHE = ["haeuser", "gemerkt", "aussortiert", "mehr"];
function zeige(b) {
  if (b !== bereich) $("#inhalt").scrollTop = 0;
  bereich = b;
  if (b === "gemerkt" && daten) zeichneGemerkt();
  for (const x of BEREICHE) $("#s-" + x).hidden = x !== b;
  document.querySelectorAll("#menue a").forEach(a => a.hash === "#/" + b ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
}
function weg() {
  const [, wo, id] = location.hash.split("/");
  if (wo === "haus" && id) { if (daten) springe(id); else zeige("haeuser"); }
  else if (wo === "liste" && id) { geteilt = id.split(",").filter(x => /^[0-9a-f]{10}$/.test(x)); if (daten) history.replaceState(null, "", "#/gemerkt"); zeige("gemerkt"); }
  else zeige(BEREICHE.includes(wo) ? wo : "haeuser");
}
addEventListener("hashchange", weg);

// ---------- Laden ----------
async function lade() {
  const k = $("#neu-laden"); k.classList.add("laedt");
  try {
    const r = await fetch("data/haeuser.json", { cache: "no-cache" });
    if (!r.ok) throw Error(r.status);
    const n = await r.json();
    if (!daten || daten.stand !== n.stand) { daten = n; plaene = null; merkeBesuch(); zeichneAlles(); weg(); }
    else { const pause = Date.now() - besuch.zeit > PAUSE; merkeBesuch(); if (pause) zeichneListen(); else zeichneStand(); }
  } catch {
    if (daten) zeichneStand(); else $("#stand").textContent = "Angebote nicht geladen. Internet prüfen und oben rechts aktualisieren.";
  } finally { k.classList.remove("laedt"); }
}
$("[name=alter]").append(...[10, 20, 30, 50, 75, 100].map(n => el("option", { value: n }, `${n} Jahre (ab ${new Date().getFullYear() - n})`)));
const alt = lager.lies("filter", {});
if (alt.nurdueben) alt.umkreis = "0"; // früheres Häkchen „Nur Bad Düben“
for (const e of $("#filter").elements) if (e.name in alt && e.name !== "art") e.type === "checkbox" ? e.checked = alt[e.name] : e.value = alt[e.name];
$("#filter").addEventListener("change", () => {
  const o = {}; for (const e of $("#filter").elements) if (e.name) o[e.name] = e.type === "checkbox" ? e.checked : e.value;
  lager.schreib("filter", o); if (daten) zeichneHaeuser();
});
$("#zuruecksetzen").addEventListener("click", () => { $("#filter").reset(); $("#filter").dispatchEvent(new Event("change")); });
const breit = matchMedia("(min-width:900px)"), filterOffen = () => { $("#filterkasten").open = breit.matches; }; // am Handy zugeklappt, damit die Häuser oben stehen
breit.addEventListener("change", filterOffen); filterOffen();
$("#filter").addEventListener("submit", e => e.preventDefault());
$("#halt").addEventListener("click", e => { const h = $("#lauf").classList.toggle("halt"); e.currentTarget.textContent = h ? "▶" : "❚❚"; e.currentTarget.setAttribute("aria-label", h ? "Laufband starten" : "Laufband anhalten"); });
$("#neu-laden").addEventListener("click", lade);
addEventListener("online", lade); addEventListener("offline", () => daten && zeichneStand());
document.addEventListener("visibilitychange", () => { if (!document.hidden) lade(); });
setInterval(lade, 6e5);

// ---------- Installation ----------
const alsApp = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
$("#anleitung").hidden = alsApp;
let angebot = null;
addEventListener("beforeinstallprompt", e => { e.preventDefault(); angebot = e; $("#installieren").hidden = false; });
addEventListener("appinstalled", () => { $("#installieren").hidden = true; $("#anleitung").hidden = true; });
$("#installieren").addEventListener("click", async () => { if (!angebot) return; angebot.prompt(); await angebot.userChoice; angebot = null; $("#installieren").hidden = true; });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => { /* App läuft auch ohne, nur nicht offline */ });

weg(); lade();
