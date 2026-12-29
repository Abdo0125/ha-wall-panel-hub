// Wall Panel Hub designer: the panel as it looks on the wall, plus its settings and
// permissions, the project (PINs, defaults, device types) and new-panel setup.
// Layout changes go to a draft on the hub (kept across reloads); "send" applies them.
"use strict";

// This version's files (vendor icons...), where this script came from.
const ASSETS = document.currentScript.src.replace(/[^/]*$/, "");

// ---------- helpers ----------

// Text only: names come from HA and panels, never render them as HTML.
function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(e.dataset, v);
    else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) if (c !== null && c !== undefined && c !== false) e.append(c instanceof Node ? c : String(c));
  if (tag === "input" && attrs.type === "number") numberField(e);
  return e;
}
const $ = (id) => document.getElementById(id);
const clone = (o) => JSON.parse(JSON.stringify(o));
const enc = encodeURIComponent;

async function api(path, options = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  let body = null;
  try { body = await r.json(); } catch (_) { /* empty body */ }
  return { status: r.status, ok: r.ok, body };
}
const put = (path, body) => api(path, { method: "PUT", body: JSON.stringify(body) });

// Settings saved with what the page had for them: the hub refuses (409) a field changed meanwhile, on
// a panel or in another window. The page then shows what is there now, to change again.
async function putSettings(path, changes, had, reload) {
  const before = Object.fromEntries(Object.keys(changes).map((k) => [k, had?.[k] ?? null]));
  const r = await put(path, { ...changes, before });
  if (r.status === 409) {
    alert(t("These settings changed elsewhere meanwhile, on a panel or in another window. The page shows them now: make your change again."));
    await reload();
    render();
  }
  return r;
}
const refused = (r) => r.status !== 409;
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

// [files] to the hub in parts (uploads.py), as Home Assistant refuses a request over 16 MiB: the upload's id, to
// say then what it is. [progress] hears the share sent. A part whose connection was cut is sent again.
async function sendParts(files, progress) {
  const begun = await post("api/uploads");
  if (!begun.ok) throw new Error(t("the hub answered {0}", begun.status));
  const { id, part } = begun.body;
  const all = files.reduce((n, f) => n + f.size, 0) || 1;
  let done = 0;
  const send = (url, data) => new Promise((answer) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.upload.onprogress = (e) => progress(Math.min(1, (done + e.loaded) / all));
    xhr.onload = () => { let body = null; try { body = JSON.parse(xhr.responseText); } catch (_) { /* not JSON */ } answer({ status: xhr.status, body }); };
    xhr.onerror = () => answer({ status: 0 });
    xhr.send(data);
  });
  for (const [n, file] of files.entries()) {
    for (let at = 0; at === 0 || at < file.size; at += part) {
      const data = file.slice(at, at + part);
      let r = { status: 0 };
      for (let tries = 0; tries < 4 && !r.status; tries++) {
        if (tries) await new Promise((go) => setTimeout(go, tries * 1000));
        r = await send(`api/uploads/${id}/${n}?at=${at}`, data);
      }
      if (r.status !== 200) throw new Error(r.status ? r.body?.error || t("the hub answered {0}", r.status) : t("the connection was cut"));
      done += data.size;
    }
  }
  return id;
}

let toastTimer;
// [action]: a button in it, [name, what it does] (Undo); it stays longer then.
function toast(text, action) {
  const box = $("toast");
  box.replaceChildren(text, action ? el("button", { class: "quiet sm", onclick: () => { box.hidden = true; action[1](); } }, action[0]) : "");
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, action ? 6000 : 3500);
}

// ---------- icons (Material Design Icons webfont, same set as the panel) ----------

let CODEPOINTS = {};
function icon(name, attrs = {}) {
  const key = (name || "").replace(/^mdi:/, "");
  const cp = CODEPOINTS[key] ?? CODEPOINTS["help-circle-outline"];
  return el("i", { class: "mdi " + (attrs.class || ""), style: attrs.style }, cp ? String.fromCodePoint(cp) : "?");
}
const validIcon = (name) => /^mdi:[a-z0-9-]+$/.test(name || "") && CODEPOINTS[name.slice(4)] !== undefined;

// ---------- card registry (schema/cards.json, from the hub) ----------

let R = { kinds: {}, cards: {} };
const domainOf = (id) => id.split(".")[0];
const kindOf = (entityId) => Object.keys(R.kinds).find((k) => R.kinds[k].domains.includes(domainOf(entityId)));
const kindOfCard = (type) => type.split(".")[0];
const cardDomains = (type) => R.cards[type]?.entities.domains || R.kinds[kindOfCard(type)]?.domains || [];
// A size a card type takes: one of its sizes, or any WxH up to the grid for a free-size type.
const sizeOk = (spec, size) => spec.sizes.includes(size) || (!!spec.free_size && /^([1-9]|1[0-2])x[1-8]$/.test(size || "")
  && spanOf(size)[0] >= spanOf(spec.min_size || "1x1")[0] && spanOf(size)[1] >= spanOf(spec.min_size || "1x1")[1]);
const sizeOf = (c) => c.size || R.cards[c.card]?.default_size || "1x1";
const area = (s) => s.split("x").reduce((x, y) => x * y, 1);
const smallestSize = (type) => [...(R.cards[type]?.sizes || ["1x1"])].sort((a, b) => area(a) - area(b))[0];

// Plain names: the installer never sees card ids or entity ids. One card per function: what
// the device can do comes from Home Assistant, what the installer chooses is an option.
const SHAPES = {
  light: t("Light"), switch: t("Switch"), cover: t("Shutter"), climate: t("Climate"), fan: t("Fan"), lock: t("Lock"),
  scene: t("Scene"), "scene.bar": t("Scene bar"), script: t("Script"), button: t("Button"),
  sensor: t("Value"), "sensor.multi": t("Several values"), "app.launch": t("App"), camera: t("Camera"), media: t("Media player"), "room.card": t("Room picture"), "room.summary": t("Room details"), "widget.clock": t("Clock"),
  "widget.weather": t("Weather"), "widget.android": t("Android widget"), "widget.temperature": t("Outdoor temperature"), "widget.power": t("Power now"),
  "custom.garage": t("Garage door"),
};
// Sizes in cells, columns × rows, as the panel names them.
// Isolated left to right, so 2×1 reads 2×1 on an Arabic page too.
const SIZES = Object.fromEntries(["1x1", "2x1", "2x2", "4x2", "4x4", "6x4", "8x4"].map((v) => [v, "⁦" + v.replace("x", "×") + "⁩"]));
// Each kind of device pairs with its own app and has its own rules (docs/ui-plan.md, 5.3).
const PLATFORMS = { android: t("Android panel"), esp32: t("ESP32 panel"), phone: t("Phone") };
const TYPES = { android_11: t("Android 11\""), android_4: t("Android 4\""), esp32_4: 'ESP32 4"', phone: t("Phone") };
const OPTION_NAMES = {
  enlarge: t("Tap to enlarge"), speeds: t("Speed buttons"), live: t("Live video"),
  power_entity: t("Power sensor"), package: t("App (package name)"), return_seconds: t("Return after (seconds)"),
  modes: t("Modes on the card"), start_mode: t("Starts on"), show_values: t("Show % and K"),
  lamp_bars: t("Lamp and upright bars"), lamp_look: t("When on"),
  long_press: t("Long press opens the popup"), group_members: t("Group lights in the popup"),
  speaker_pictures: t("Each speaker's picture"), fixture: t("Light fitting"), on_color: t("Colour when on"), on_look: t("When on"), quick_positions: t("Quick positions"),
  curtain_color: t("Curtain colour"), shutter_color: t("Shutter colour"), blind_color: t("Blind colour"),
  hold_to_run: t("Hold to run"), ask_pin: t("Ask for the PIN first"), warn_levels: t("Warn when high"), group_value: t("The group shows"),
  picture: t("Device picture"), cover_type: t("Type"), cover_look: t("Look on the card"), tilt_control: t("Slat tilt control"),
  hvac_shown: t("AC modes"), fan_shown: t("Fan speeds"), swing_control: t("Air direction button"),
  // A custom card's (docs/custom-cards-plan.md).
  start_entity: t("One button for all"), open_entity: t("Open button"), close_entity: t("Close button"), stop_entity: t("Stop button"),
  pulse: t("Short press"), state_entity: t("Door sensor"), state_inverted: t("Invert the sensor"),
};
// A line under a setting's name, where it says more than the name.
const OPTION_NOTES = {
  ask_pin: t("The user's or the installer's PIN, on this panel. The card's devices stay open a minute after the last command; a scene asks each time. With no PIN set nothing works."),
  modes: t("The popup always shows all"), group_members: t("Only for a Home Assistant group"),
  quick_positions: t("Up to 8, comma separated: 75, 50, Privacy:30"),
  cover_type: t("Decides the picture and the drawing. Automatic: as Home Assistant says"), cover_look: t("You can go back to the other at any time"),
  hvac_shown: t("On the card and in the popup, of what the device can do"), fan_shown: t("On the card and in the popup, of what the device can do"),
  start_entity: t("Opens, stops and closes in turn"), pulse: t("The relay turns off after a second, as a finger lets go"),
  state_entity: t("Without one, the card says the state is unknown"), state_inverted: t("If the closed door shows as open"),
};
// A setting's values: their names and icons (a light card's modes).
const OPTION_VALUES = {
  brightness: [t("Brightness"), "mdi:brightness-6"], white: [t("Tone"), "mdi:thermometer"], color: [t("Colour"), "mdi:palette"],
  glow: [t("Glow")], cone: [t("Light cone")],
  average: [t("The average")], min: [t("The lowest")], max: [t("The highest")],
  amber: [t("Amber")], warm: [t("Warm white")], neutral: [t("Neutral white")], cool: [t("Cool white")],
  red: [t("Red")], green: [t("Green")], blue: [t("Blue")], violet: [t("Violet")],
  snow: [t("White")], silver: [t("Silver")], mist: [t("Misty blue")], sage: [t("Sage")], rose: [t("Rose")], lilac: [t("Lilac")],
  stone: [t("Stone")], slate: [t("Slate")], anthracite: [t("Anthracite")], black: [t("Black")],
  titanium: [t("Titanium")], steel: [t("Steel blue")], graphite: [t("Graphite")],
  "3d": [t("3D"), "mdi:cube-outline"], drawn: [t("Current drawing"), "mdi:shape-outline"],
};
// Home Assistant's words for an AC's modes and speeds; any other is shown as it is.
const HA_WORDS = {
  cool: t("Cooling"), heat: t("Heating"), dry: t("Drying"), fan_only: t("Fan only"), auto: t("Automatic"), heat_cool: t("Heat and cool"),
  low: t("Low"), medium: t("Medium"), high: t("High"), quiet: t("Quiet"), turbo: t("Turbo"),
};
const KIND_NAMES = {
  light: t("Lights"), switch: t("Switches"), cover: t("Covers"), climate: t("Climate"), fan: t("Fans"), lock: t("Locks"),
  scene: t("Scenes"), script: t("Scripts"), button: t("Buttons"), sensor: t("Sensors"), camera: t("Cameras"), media: t("Media"),
  custom: t("Custom cards"),
};

// Device types per domain (HA's device_class names), set once for the project.
const DEVICE_TYPES = {
  cover: [["shutter", t("Shutter")], ["shade", t("Roller blind")], ["curtain", t("Curtain")], ["blind", t("Blind")],
          ["window", t("Window")], ["garage", t("Garage")], ["gate", t("Gate")], ["door", t("Door")], ["awning", t("Awning")], ["damper", t("Damper")]],
  switch: [["switch", t("Switch")], ["outlet", t("Outlet")], ["light", t("Lights")], ["heater", t("Heater")], ["boiler", t("Water heater")],
           ["fan", t("Fan")], ["pump", t("Pump")], ["valve", t("Valve")]],
  binary_sensor: [["door", t("Door")], ["window", t("Window")], ["garage_door", t("Garage door")], ["motion", t("Motion")], ["occupancy", t("Presence")],
                  ["smoke", t("Smoke")], ["moisture", t("Water leak")], ["gas", t("Gas")]],
};

function variantsFor(card) {
  return Object.keys(R.cards).filter((type) => {
    const spec = R.cards[type];
    if (kindOfCard(type) !== kindOfCard(card.card)) return false;
    if (card.entities.length < spec.entities.min || card.entities.length > spec.entities.max) return false;
    const domains = cardDomains(type);
    return domains.includes("*") || card.entities.every((e) => domains.includes(domainOf(e)));
  });
}

// Same check as the hub (cards.py); the hub checks again on send.
function cardProblem(c) {
  const spec = R.cards[c.card];
  if (!spec) return t("Unknown card type.");
  const { min, max } = spec.entities;
  if (c.entities.length < min || c.entities.length > max) return t("Takes {0} to {1} devices.", min, max);
  const domains = cardDomains(c.card);
  if (c.entities.some((e) => !domains.includes("*") && !domains.includes(domainOf(e)))) return t("A device does not fit this shape.");
  if (c.size && !sizeOk(spec, c.size)) return t("Size not allowed for this shape.");
  for (const [key, opt] of Object.entries(spec.options || {})) {
    if (opt.required && (c.options?.[key] === undefined || c.options[key] === "")) return t("{0} is required.", OPTION_NAMES[key] || key);
  }
  if (spec.needs_one && !spec.needs_one.some((key) => c.options?.[key])) return t("Choose at least one device: one button, open or close.");
  return null;
}

function setCardType(c, type) {
  const spec = R.cards[type];
  c.card = type;
  if (!sizeOk(spec, c.size)) c.size = spec.default_size;
  for (const key of Object.keys(c.options || {})) if (!spec.options?.[key]) delete c.options[key];
  if (c.options && !Object.keys(c.options).length) delete c.options;
}

// ---------- grid packing (same rule as the app, GridPacking.kt) ----------

// The fine grid (layout format 4): a 10" panel's screen is 12x8 cells, each a quarter of the
// 6x4 grid's cell before it. Each panel lays out its own from its screen (columns by its
// width, rows by its height) and says which (app 0.88.0): the open panel's is drawn here.
let COLS = 12, ROWS = 8;
function useGrid(pid) {
  const g = S.overview.panels.find((p) => p.id === pid)?.grid;
  [COLS, ROWS] = Array.isArray(g) && g.length === 2 ? g : [12, 8];
}
// A screen of the grid, as many columns and rows as the open panel's.
const screenEl = () => el("div", { class: "screen", style: { gridTemplateColumns: `repeat(${COLS}, minmax(0, 1fr))`, gridTemplateRows: `repeat(${ROWS}, minmax(0, 1fr))` } });

function spanOf(size) {
  const [w, h] = (size || "1x1").split("x").map(Number);
  return [Math.min(Math.max(w || 1, 1), COLS), Math.min(Math.max(h || 1, 1), ROWS)];
}

// Cards with a place of their own (pos, free placement on Android panels) go there first
// if they fit; the others take the first free spot that fits, in card order. A card that
// fits nowhere starts the next screen.
function pack(cards) {
  const screens = [];
  const screen = (s) => { while (screens.length <= s) screens.push(Array.from({ length: ROWS }, () => Array(COLS).fill(false))); return screens[s]; };
  const free = (s, c, r, w, h) => {
    if (c < 0 || r < 0 || c + w > COLS || r + h > ROWS) return false;
    const g = screen(s);
    for (let rr = r; rr < r + h; rr++) for (let cc = c; cc < c + w; cc++) if (g[rr][cc]) return false;
    return true;
  };
  const take = (card, s, c, r, w, h) => {
    const g = screen(s);
    for (let rr = r; rr < r + h; rr++) for (let cc = c; cc < c + w; cc++) g[rr][cc] = true;
    return { card, screen: s, col: c, row: r, w, h };
  };
  screen(0);
  const at = new Map();
  for (const card of cards) {
    const pos = card.pos;
    if (!pos) continue;
    const [w, h] = spanOf(sizeOf(card));
    if (free(pos.screen, pos.col, pos.row, w, h)) at.set(card, take(card, pos.screen, pos.col, pos.row, w, h));
  }
  let first = 0;
  for (const card of cards) {
    if (at.has(card)) continue;
    const [w, h] = spanOf(sizeOf(card));
    let placed = null;
    for (let s = first; !placed; s++) {
      search: for (let r = 0; r <= ROWS - h; r++) for (let c = 0; c <= COLS - w; c++) {
        if (free(s, c, r, w, h)) { placed = take(card, s, c, r, w, h); break search; }
      }
    }
    at.set(card, placed);
    first = placed.screen;
  }
  return { placed: cards.map((c) => at.get(c)), screens: screens.length, grids: screens };
}

// Where a card dropped on an empty cell lands, as the panel does it (GridPacking.landing):
// starting there if it fits; else shifted, still covering that cell, as near as can be to
// where it is now (a wide card dragged one cell aside slides over). Its own cells are free.
function landing(placed, moving, screen, col, row) {
  const fits = (c, r) => c >= 0 && r >= 0 && c + moving.w <= COLS && r + moving.h <= ROWS && !placed.some((p) =>
    p !== moving && p.screen === screen && p.col < c + moving.w && c < p.col + p.w && p.row < r + moving.h && r < p.row + p.h);
  let best = null, bestScore = Infinity;
  for (let dy = 0; dy < moving.h; dy++) for (let dx = 0; dx < moving.w; dx++) {
    const c = col - dx, r = row - dy;
    if (!fits(c, r)) continue;
    const score = c === col && r === row ? -1
      : moving.screen === screen ? Math.abs(c - moving.col) + Math.abs(r - moving.row) : c + r;
    if (score < bestScore) { best = { screen, col: c, row: r }; bestScore = score; }
  }
  return best;
}

// Free placement, as the panel does it (GridPacking.place): every card keeps the place it
// shows now; onto another card the two swap, onto empty cells the card goes where landing()
// says. Then the cards are listed in reading order. False when it cannot go there.
function placeCard(cards, index, screen, col, row) {
  const { placed } = pack(cards);
  const moving = placed[index];
  const hit = placed.find((p) => p.screen === screen && col >= p.col && col < p.col + p.w && row >= p.row && row < p.row + p.h);
  if (hit === moving) return false;
  const target = hit ? { screen: hit.screen, col: hit.col, row: hit.row } : landing(placed, moving, screen, col, row);
  if (!target) return false;
  placed.forEach((p) => { p.card.pos = { screen: p.screen, col: p.col, row: p.row }; });
  if (hit) hit.card.pos = { screen: moving.screen, col: moving.col, row: moving.row };
  moving.card.pos = target;
  cards.sort((a, b) => (a.pos.screen - b.pos.screen) || (a.pos.row - b.pos.row) || (a.pos.col - b.pos.col));
  return true;
}

// ---------- state ----------

const S = {
  overview: { panels: [], pending: [], discovered: [] },
  site: null,
  catalog: { floors: [], areas: [], entities: [] },
  catalogError: null,
  editor: {},          // pid -> { sent, draft, area_id, online }
  work: {},            // pid -> { layout, looks, base, unsent, undo, redo }
  configs: {},         // pid -> { config, effective }
  view: { kind: "home" },  // home | panels | pair | panel {pid, tab} | project {tab}
  page: -1,            // my dashboard (DASH), as the panel opens
  menu: false,         // the rooms menu open (over the page), as on the panel
  floorTab: "",        // its floor tab, by floor id ("" for the rooms on no floor)
  sel: null,           // selected card index on the page
};
const W = () => S.work[S.view.pid];
const L = () => W()?.layout;
const entities = () => Object.fromEntries(S.catalog.entities.map((e) => [e.entity_id, e]));
const devices = () => S.site?.devices || {};
const sources = () => S.site?.sources || {};

// An Android widget's name: as allowed on the open panel, else as the panel reported it.
function androidWidgetName(provider) {
  const cfg = S.configs[S.view.pid];
  const w = (cfg?.installed_widgets || []).find((x) => x.provider === provider);
  return w?.label || (provider || "").split("/")[0];
}

// The panel's own cards; all but the clock read one of the project's sources.
const WIDGETS = [
  { card: "widget.clock", icon: "mdi:clock-outline", size: "4x4" },
  { card: "widget.weather", icon: "mdi:weather-partly-cloudy", size: "4x4", source: "weather", domain: "weather" },
  { card: "widget.temperature", icon: "mdi:thermometer", size: "2x2", source: "outdoor_temperature", domain: "sensor", deviceClass: "temperature", units: ["°C", "°F"] },
  { card: "widget.power", icon: "mdi:flash", size: "2x2", source: "power", domain: "sensor", deviceClass: "power", units: ["W", "kW"] },
];

// ---------- how a device looks on its cards (docs/looks-plan.md; the hub's side is looks.py, the
// panel's layout/Looks.kt): one look each, kept by the project, the same on every card about that
// device alone and in every group it is in. A card with a look of its own keeps it, and so does a
// card of several devices: it never gives it to them. ----------

// These show something else than a device.
const APART = ["widget", "room", "app"];
// The options that hold a card's picture: a cover's is what it is (cover_type), or any other picture.
const pictureOptions = (kind) => ({ light: ["fixture"], cover: ["picture", "cover_type"] }[kind] || ["picture"]);
// The one of them that takes this picture.
const optionFor = (kind, picture) => (kind === "cover" && R.cards.cover.options.cover_type.values.includes(picture) ? "cover_type" : pictureOptions(kind)[0]);
// The device a card is about alone, as its own kind of card; null for any other card.
function lookDevice(c) {
  const kind = kindOfCard(c.card);
  return c.entities?.length === 1 && !APART.includes(kind) && kindOf(c.entities[0]) === kind ? c.entities[0] : null;
}
// The look a card holds: {icon, picture, drawn}, those it has; null for none.
function lookOf(c) {
  const all = { icon: c.icon, picture: pictureOptions(kindOfCard(c.card)).map((k) => c.options?.[k]).find(Boolean), drawn: c.options?.cover_look === "drawn" };
  const look = Object.fromEntries(Object.entries(all).filter(([, v]) => v));
  return Object.keys(look).length ? look : null;
}
// A copy of the card with this look, null for none.
function withLook(c, look) {
  const kind = kindOfCard(c.card);
  const { icon: _icon, options: before, ...out } = c;
  const options = Object.fromEntries(Object.entries(before || {}).filter(([k]) => !pictureOptions(kind).includes(k) && k !== "cover_look"));
  if (look?.picture) options[optionFor(kind, look.picture)] = look.picture;
  if (look?.drawn) options.cover_look = "drawn";
  if (look?.icon) out.icon = look.icon;
  if (Object.keys(options).length) out.options = options;
  return out;
}
const sameLook = (a, b) => ["icon", "picture", "drawn"].every((k) => (a?.[k] || null) === (b?.[k] || null));
// A device's look, the one chosen here and not sent yet over the project's; null for its automatic one.
function deviceLook(id) {
  const chosen = W()?.looks?.devices;
  if (chosen && id in chosen) return chosen[id];
  const d = devices()[id] || {};
  const look = Object.fromEntries(["icon", "picture", "drawn"].filter((k) => d[k]).map((k) => [k, d[k]]));
  return Object.keys(look).length ? look : null;
}
// The card with this device's look, unless it has one of its own.
const wearing = (c, id) => { const look = id && !lookOf(c) && deviceLook(id); return look ? withLook(c, look) : c; };
// The card as it is drawn: one device's with that device's look.
const dressed = (c) => wearing(c, lookDevice(c));
// Within [change]: a device's look, null for its automatic one.
function setDeviceLook(id, look) {
  const w = W();
  w.looks.devices[id] = look;
}
// [changed], the card as its settings show it, as it is kept: a look chosen is its device's where it
// is meant everywhere, else the card's own. The device's look is never left on the card: not by
// another change, nor on a card of another shape or of more devices.
function worn(stored, changed, everywhere) {
  const own = lookOf(stored), id = lookDevice(stored), look = id ? deviceLook(id) : null;
  const same = changed.card !== stored.card || JSON.stringify(changed.entities) !== JSON.stringify(stored.entities) || sameLook(lookOf(changed), own || look);
  if (same) return { card: own ? changed : withLook(changed, null) };
  return everywhere ? { card: withLook(changed, null), id, look: lookOf(changed) } : { card: changed };
}
// Whether a look chosen in the selected card's settings is its device's on every card, or this card's alone.
let lookScope = {};
const scopeKey = (c) => `${S.view.pid} ${S.page} ${c.id}`;
const lookEverywhere = (c) => (lookScope.of === scopeKey(c) ? lookScope.all : !lookOf(c));

// A device as the panels show it: the project's name, type and icon over HA's.
function device(id) {
  const e = entities()[id];
  const d = devices()[id] || {};
  return {
    id,
    name: d.name || e?.name || id,
    type: d.type || e?.device_class || null,
    icon: deviceLook(id)?.icon || (e?.icon && e.icon.startsWith("mdi:") ? e.icon : null),
    area: e?.area_id || null,
    known: !!e,
    // What it can do, as the hub says: the drawing here follows it.
    features: e?.features || [],
  };
}

// The modes a light card shows, as the panel draws it: those kept, of those its device has.
function lightCardModes(c) {
  const opt = R.cards.light.options.modes;
  const has = opt.values.filter((v) => c.entities.length !== 1 || device(c.entities[0]).features.includes(opt.value_requires[v]));
  return (c.options?.modes ?? has).filter((v) => has.includes(v));
}

// The icon a card shows (off state), close to the app's cardIcon.
// Light fittings' icons, one source with the panel (schema/fixtures.json, copied here).
let FIXTURES = null;
// The devices' 3D pictures and Home Assistant's icons for the pickers, one source with the
// panel too (schema/devices.json and icons.json, copied here).
let DEVICES = null, ICONS = null;
// A name in the page's language, from the panel's own lists.
const named = (names) => names?.[LANG] || names?.en || "";
const pictureName = (key) => named((FIXTURES?.renders?.pictures[key] || DEVICES?.devices[key])?.names) || key;

// A group's devices, the panel's own (several on one card) or a Home Assistant group's; null for a card of one device.
function membersOf(c) {
  if (c.entities.length > 1) return c.entities;
  const ids = entities()[c.entities[0]]?.attributes?.entity_id;
  return Array.isArray(ids) && ids.length ? ids : null;
}
// The kinds whose card shows each of a group's devices, a Home Assistant group's too (catalog.GROUP_DOMAINS in the hub).
const GROUP_KINDS = ["light", "cover", "media"];
// Those of them the panel can read: of another Home Assistant group, only those with a card of their own.
function readMembers(c) {
  if (c.entities.length > 1) return c.entities;
  if (GROUP_KINDS.includes(kindOfCard(c.card))) return membersOf(c).filter((id) => domainOf(id) === domainOf(c.entities[0]));
  const shown = new Set((L()?.pages || []).flatMap((p) => p.cards.flatMap((x) => x.entities)));
  return membersOf(c).filter((id) => shown.has(id));
}
// What [of] says of every one of them, when it is the same; null when they differ or none says.
function sharedBy(ids, of) {
  const found = new Set(ids.map(of).filter(Boolean));
  return found.size === 1 ? [...found][0] : null;
}
// What Home Assistant and Hue give every light group: nobody chose it, so it is no icon of its own.
const GROUP_ICON = "mdi:lightbulb-group";
const ownIcon = (id) => { const own = device(id).icon; return own === GROUP_ICON ? null : own; };
const fixtureNamed = (name) => FIXTURES.order.find((k) => (FIXTURES.fixtures[k].words || []).some((w) => (name || "").toLowerCase().includes(w.toLowerCase())));

// A light card's fitting, as the panel picks it: the card's own icon first, then its option,
// then HA's icon for the light, else the fitting its name suggests. A group's: what its own name
// says, else the fitting all its lights have, else the first light's that says what it is.
function fixtureOf(c) {
  c = dressed(c);
  if (!FIXTURES || kindOfCard(c.card) !== "light" || !c.entities.length || c.icon) return null;
  const chosen = c.options?.fixture;
  if (FIXTURES.fixtures[chosen] || FIXTURES.renders?.pictures[chosen] || DEVICES?.devices[chosen]) return chosen;
  const alone = c.entities.length === 1;
  if (alone && ownIcon(c.entities[0])) return null;
  return fixtureNamed(c.label || (alone ? device(c.entities[0]).name : ""))
    || (membersOf(c) && (sharedBy(readMembers(c), (id) => fixtureOf({ card: "light", entities: [id] }))
      || readMembers(c).map((id) => !ownIcon(id) && fixtureNamed(device(id).name)).find(Boolean))) || "ceiling";
}

// A light fitting's picture, off (docs/panel-redesign-plan.md §3), or null for a fitting that has none.
function fixturePicture(key, size) {
  const r = FIXTURES?.renders;
  const shown = r?.shows[key] || key;
  if (!r?.pictures[shown]) return null;
  return el("img", { src: ASSETS + "fixtures/" + shown + "_off.webp", alt: "", class: "fixture-pic", decoding: "async",
    style: { width: size, height: size, objectFit: "contain" } });
}

// A room picture card's look, as the panel shows it: the picture chosen for the room, else HA's of
// it, else its kind's (assets/panel/rooms; the hub says the kind), by the panel's theme. {} for a card with none.
function roomLook(type, id) {
  if (type !== "room.card" || !id) return { cls: "", image: "" };
  return roomPictureLook(id, roomPicture(id));
}
const effective = () => S.configs[S.view.pid]?.effective || {};
// The picture chosen for a room, here or before; null for the automatic one.
function roomPicture(id) {
  const chosen = W()?.looks?.rooms;
  return (chosen && id in chosen ? chosen[id] : effective().room_pictures?.[id]) || null;
}
// What a room can be, each with its picture (room_menu.KINDS in the hub).
const roomKinds = () => (MENU?.picker || []).filter((k) => MENU.rooms[k].words || k === "other");
function roomPictureLook(id, kind) {
  const own = S.catalog.areas.find((x) => x.id === id)?.picture;
  if (!kind && own) return { cls: "pic", image: `url("api/editor/area_picture/${enc(id)}?v=${enc(own)}")` };
  const eff = effective(), light = eff.theme !== "dark";
  // Automatic where one was chosen: by the room's icon.
  const by = eff.room_pictures?.[id] ? eff.room_icons?.[id] : eff.room_kinds?.[id];
  const shown = kind || (roomKinds().includes(by) ? by : "other");
  return { cls: light ? "pic day" : "pic", image: `url("${ASSETS}rooms/${shown}_${light ? "light" : "dark"}.webp")` };
}
// A room's picture with its name, and a window to choose another; [done] after a choice.
function roomPictureField(id, done) {
  const kind = roomPicture(id);
  const name = (k) => (k ? MENU.rooms[k].names[LANG] : t("Automatic"));
  const thumb = (k) => el("span", { class: "thumb", style: { backgroundImage: roomPictureLook(id, k).image } });
  const pick = (k) => {
    change(() => {
      const rooms = W().looks.rooms;
      if (k === (effective().room_pictures?.[id] || null)) delete rooms[id]; else rooms[id] = k;
    });
    done?.();
  };
  const open = () => {
    const close = () => layer.remove();
    const layer = el("div", { class: "iconlayer", onclick: (e) => { if (e.target === layer) close(); },
      onkeydown: (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } } },
    el("div", { class: "iconbox" },
      el("div", { class: "row", style: { flexWrap: "nowrap" } }, el("h3", { style: { margin: 0 } }, t("Room picture")), el("span", { class: "spacer" }),
        el("button", { type: "button", onclick: close }, t("Cancel"))),
      el("div", { class: "icongrid rooms" }, [null, ...roomKinds()].map((k) => el("button", { type: "button", class: k === kind ? "on" : "", "aria-pressed": String(k === kind),
        onclick: () => { close(); if (k !== kind) pick(k); } }, thumb(k), el("span", {}, name(k)))))));
    document.body.append(layer);
    layer.querySelector(".on")?.focus();
  };
  return field(t("Room picture"), el("div", {},
    el("button", { type: "button", class: "roompic", onclick: open }, thumb(kind), el("b", { class: "grow" }, name(kind)), icon("mdi:pencil-outline")),
    el("div", { class: "note" }, t("Automatic: Home Assistant's picture if it has one, else by the room's name"))));
}

// A device's picture, or null for none.
function devicePicture(key, size) {
  if (!DEVICES?.devices[key]) return null;
  return el("img", { src: ASSETS + "devices/" + key + ".webp", alt: "", class: "fixture-pic", decoding: "async",
    style: { width: size, height: size, objectFit: "contain" } });
}
// Either: any card may show any of them.
const anyPicture = (key, size) => devicePicture(key, size) || fixturePicture(key, size);
// What the panel shows for a scene's icon (icons.json, scene_pictures): a device's picture, else a drawing; null for none.
function scenePicture(mdi, size) {
  const key = Object.entries(ICONS?.scene_pictures || {}).find(([, icons]) => icons.includes((mdi || "").replace(/^mdi:/, "")))?.[0];
  return key ? devicePicture(key, size) || el("img", { src: ASSETS + "scenes/" + key + "_grn.webp", alt: "", class: "fixture-pic", decoding: "async",
    style: { width: size, height: size, objectFit: "contain" } }) : null;
}
// A scene's icon as the panels show it: its picture, else its icon's, else the icon.
const sceneArt = (mdi, picture, size) => (picture && anyPicture(picture, size + "px")) || scenePicture(mdi, size + "px") || icon(validIcon(mdi) ? mdi : "mdi:palette-outline", { style: { fontSize: Math.round(size * 0.75) + "px", width: size + "px", textAlign: "center", flex: "none" } });
const COVERS_DRAWN = ["curtain", "shutter", "blind", "shade", "garage", "gate"];
// The pictures of devices known by their type, the same as the panel's (ui/DevicePictures.kt).
const SWITCH_PICTURES = { outlet: "socket", heater: "heater", boiler: "boiler", pump: "pump", valve: "valve", fan: "fan_stand" };
const DETECTOR_PICTURES = {
  door: "contact", opening: "contact", garage_door: "garage", window: "window", motion: "motion", occupancy: "presence", presence: "presence",
  smoke: "smoke", gas: "gas", carbon_monoxide: "co", moisture: "leak", vibration: "vibration", tamper: "vibration", lock: "lock",
};
// What a device's name says it is, as the panel reads it (guessed in ui/IconSearch.kt): the first of
// devices.json's guesses with a term whose words are all in the name, each as it is or with an ending.
function guessedPicture(name) {
  const words = wordsOf(name).flatMap(wordForms);
  const said = (term) => words.some((w) => w === term || (term.length >= 4 && w.startsWith(term) && w.length <= term.length + 2));
  return Object.entries(DEVICES?.guess || {}).find(([, terms]) => terms.some((term) => wordsOf(term).every((w) => said(wordForms(w).at(-1)))))?.[0] || null;
}
// What a switch switches: its kind in Home Assistant, what its name says, a measured outlet, else a wall
// switch; none where Home Assistant gives it an icon of its own and nothing else tells. A group's:
// what its name says, else what all its switches are.
function switchPicture(c) {
  if (c.entities.length > 1) return (c.label && guessedPicture(c.label)) || sharedBy(c.entities, (id) => switchPicture({ entities: [id] })) || "switch";
  const id = c.entities[0] || "", d = id ? device(id) : null;
  return SWITCH_PICTURES[d?.type] || guessedPicture(c.label || d?.name || id.split(".").pop())
    || (c.options?.power_entity ? "socket" : d?.icon ? null : "switch");
}
// A speaker's picture, as the panel picks it (speakerPicture in ui/Speakers.kt): a TV's sound bar, else a speaker.
const SOUNDBARS = ["soundbar", "sound bar", "playbar", "playbase", "beam", "ساوند", "barre de son", "barra de sonido", "تلفاز", "تلفزيون"];
function speakerPicture(c) {
  // A group's: the one chosen for all its speakers when it is the same.
  if (membersOf(c)) return lookedAlike(c) || "speaker";
  const d = device(c.entities[0] || ""), name = (c.label || d?.name || "").toLowerCase();
  return d?.type === "tv" || SOUNDBARS.some((w) => name.includes(w)) || /\btv\b/.test(name) ? "soundbar" : "speaker";
}
// The picture every device of a group was given, when it is the same.
function lookedAlike(c) {
  const members = membersOf(c) && readMembers(c);
  const all = new Set((members || []).map((id) => c.options?.speaker_pictures?.[id] || deviceLook(id)?.picture));
  return (all.size === 1 && [...all][0]) || null;
}
// One of a group's devices as a card of its own, with its own look: never the group's. A speaker's
// picture kept on the card by an older panel app goes first.
function memberOf(c, id) {
  const one = { card: R.kinds[kindOf(id)]?.default || kindOfCard(c.card), entities: [id] };
  const picture = c.options?.speaker_pictures?.[id];
  return dressed(picture ? { ...one, options: { picture } } : one);
}
// The 3D picture a card that is no light shows, as the panel picks it: what was chosen, else
// a cover's type or the device's own.
function deviceOf(c) {
  const kind = kindOfCard(c.card);
  // A group of covers with no look of its own: as its first cover.
  const covers = kind === "cover" && ((membersOf(c) && readMembers(c).length === membersOf(c).length ? readMembers(c) : c.entities)[0] || "");
  c = covers && !lookDevice(c) ? wearing(c, covers) : dressed(c);
  if (c.icon) return null;
  if (kind === "custom") return c.options?.picture || "garage";
  if (kind !== "cover") {
    if (c.options?.picture) return c.options.picture;
    if (kind !== "light" && lookedAlike(c)) return lookedAlike(c);
    const id = c.entities[0] || "", type = c.entities.length > 1 ? sharedBy(c.entities, (x) => device(x).type) : device(id)?.type;
    return { lock: "lock", fan: "fan", climate: "ac", switch: kind === "switch" ? switchPicture(c) : null,
      media: kind === "media" && c.entities.length ? speakerPicture(c) : null,
      sensor: domainOf(id) === "binary_sensor" ? DETECTOR_PICTURES[type] : null }[kind] || null;
  }
  if (c.options?.picture) return c.options.picture;
  const type = c.options?.cover_type;
  if (c.options?.cover_look === "drawn" && (!type || COVERS_DRAWN.includes(type))) return null;
  const own = device(covers)?.type;
  return type || (DEVICES?.devices[own] ? own : "shutter");
}

// A picture beside an icon's size: larger, as it fills less of its square.
const pictureSize = (attrs) => `min(calc(${attrs.style?.fontSize || "1em"} * 2.6), 84px)`;
// A card's icon: its light fitting or its device's picture as on the panel, else its Material icon.
function cardGlyph(c, attrs = {}) {
  const shown = deviceOf(c) ? anyPicture(deviceOf(c), pictureSize(attrs))
    : ["scene", "script"].includes(kindOfCard(c.card)) && scenePicture(cardIcon(c), pictureSize(attrs));
  if (shown) return shown;
  const key = fixtureOf(c);
  if (!key) return icon(cardIcon(c), attrs);
  const picture = anyPicture(key, pictureSize(attrs));
  if (picture) return picture;
  const line = FIXTURES.fixtures[key] ? key : FIXTURES.renders.pictures[key].icon;
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: "1em", height: "1em", fill: "none", stroke: "currentColor",
    "stroke-width": "1.6", "stroke-linecap": "round", "stroke-linejoin": "round", class: "mdi fixture " + (attrs.class || "") })) svg.setAttribute(k, v);
  if (attrs.style?.fontSize) svg.style.fontSize = attrs.style.fontSize;
  const p = document.createElementNS(NS, "path");
  p.setAttribute("d", FIXTURES.fixtures[line].path);
  svg.append(p);
  return svg;
}

function cardIcon(c) {
  c = dressed(c);
  if (c.icon) return c.icon;
  const kind = kindOfCard(c.card);
  if (kind === "room") return L()?.pages.find((p) => p.id === c.options?.page)?.icon || "mdi:floor-plan";
  if (kind === "app") return "mdi:apps";
  if (c.card === "widget.android") return "mdi:widgets-outline";
  const widget = WIDGETS.find((w) => w.card === c.card);
  if (widget) return widget.icon;
  if (kind === "custom") return "mdi:garage";
  const d = c.entities[0] ? device(c.entities[0]) : null;
  if (d?.icon && c.entities.length === 1) return d.icon;
  const type = d?.type;
  const m = {
    light: c.entities.length > 1 ? "lightbulb-group-outline" : "lightbulb-outline",
    switch: { outlet: "power-socket-eu", heater: "radiator", boiler: "water-boiler", pump: "pump", fan: "fan", light: "lightbulb-outline", valve: "valve" }[type]
      || (c.options?.power_entity ? "power-socket-eu" : domainOf(c.entities[0] || "") === "input_boolean" ? "toggle-switch-off-outline" : "toggle-switch-variant-off"),
    cover: { blind: "blinds", curtain: "curtains-closed", garage: "garage", gate: "gate", door: "door-closed", window: "window-closed",
             awning: "awning-outline", shade: "roller-shade-closed", damper: "valve-closed" }[type] || "window-shutter",
    climate: "thermostat", fan: "fan", lock: "lock", scene: "palette-outline", script: "script-text-outline",
    button: "gesture-tap-button", camera: "cctv", media: type === "tv" ? "television" : "speaker",
    sensor: domainOf(c.entities[0] || "") === "binary_sensor"
      ? ({ door: "door-closed", garage_door: "garage", window: "window-closed-variant", motion: "motion-sensor", smoke: "smoke-detector-variant", moisture: "water-off", gas: "gas-cylinder" }[type] || "checkbox-blank-circle-outline")
      : ({ temperature: "thermometer", humidity: "water-percent", power: "flash", energy: "lightning-bolt", illuminance: "brightness-5", battery: "battery" }[type] || "gauge"),
  }[kind];
  return "mdi:" + (m || "help-circle-outline");
}

function cardLabel(c) {
  if (c.label) return c.label;
  if (c.card === "widget.android") return androidWidgetName(c.options?.provider);
  if (c.card === "app.launch") return appName(c.options?.package);
  if (kindOfCard(c.card) === "room") return L()?.pages.find((p) => p.id === c.options?.page)?.title || t("Deleted room");
  if (kindOfCard(c.card) === "widget") return SHAPES[c.card] || c.card;
  if (c.entities.length > 1) return `${c.entities.length} × ${KIND_NAMES[kindOfCard(c.card)] || ""}`;
  if (c.entities[0]) return device(c.entities[0]).name;
  return SHAPES[c.card] || c.card;
}

// ---------- loading ----------

async function loadOverview() {
  const r = await api("api/overview");
  if (!r.ok) return;
  S.overview = r.body;
  $("version").textContent = "v" + r.body.version;
  const brand = r.body.channel === "beta" ? "Dar Hub Beta" : "Dar Hub";
  $("brandName").textContent = brand;
  document.title = brand;
  const open = r.body.open_panels || [];
  const pin = $("pinWarning");
  pin.hidden = !open.length;
  const pinText = t("⚠ No installer PIN on {0} of the panels: anyone at them has every permission and can release the full lock. Set it in the project.", open.length);
  // Drawn again only when it changes: a redraw under the pointer can swallow a click.
  if (pin.dataset.text !== pinText) {
    pin.dataset.text = pinText;
    pin.replaceChildren(el("span", {}, pinText), el("button", { class: "sm", onclick: () => { $("notes").hidden = true; openProject("pins"); } }, t("Set the PIN")));
  }
  pin.title = open.join(", ");
  renderSetAside(r.body.set_aside);
  // HA runs the integration it loaded at its last start: the one copied since waits for a restart
  // (docs/audit-10-compat.md, item 5).
  const ig = r.body.integration;
  $("integrationWarning").hidden = !ig || ig.running === ig.carried;
  if (ig) $("integrationWarning").textContent = t("⚠ Home Assistant runs the integration {0}; this add-on carries {1}. Restart Home Assistant to load it.", ig.running || t("before 0.8.0"), ig.carried);
  const missing = appMissing();
  $("appWarning").hidden = !missing || r.body.app.missing?.state === "checking";
  $("appWarning").textContent = "⚠ " + missing;
  updateBell();
}

// The bell in the top bar: how many warnings wait, listed under it.
function updateBell() {
  const n = ["pinWarning", "setAside", "integrationWarning", "appWarning"].filter((id) => !$(id).hidden).length;
  $("bellCount").hidden = !n;
  $("bellCount").textContent = n;
  $("notesNone").hidden = !!n;
}

// Files the hub could not read and moved aside: told until the installer has seen them.
function renderSetAside(files) {
  const box = $("setAside");
  const key = files.join();
  box.hidden = !files.length;
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren();
  if (!files.length) return;
  const text = document.createElement("span");
  text.textContent = t("⚠ Saved files set aside as unreadable: {0}. Their last good copy is in use where there was one.", files.length);
  text.title = files.join("\n");
  const clear = document.createElement("button");
  clear.textContent = t("Delete them");
  clear.onclick = async () => {
    if ((await api("api/set_aside/clear", { method: "POST" })).ok) await loadOverview();
  };
  box.append(text, " ", clear);
}

async function loadEditor() {
  const r = await api("api/editor/state");
  if (!r.ok) return;
  for (const p of r.body.panels) {
    S.editor[p.id] = p;
    if (S.work[p.id]?.unsent) continue;  // keep edits in progress
    if (p.draft) S.work[p.id] = { layout: p.draft.layout, looks: { devices: {}, rooms: {}, ...p.draft.looks }, base: p.draft.base_version, unsent: true, undo: [], redo: [] };
    else S.work[p.id] = { layout: p.sent ? clone(p.sent) : { schema: 5, version: 1, pages: [] }, looks: { devices: {}, rooms: {} }, base: p.sent ? p.sent.version : null, unsent: false, undo: [], redo: [] };
  }
}

async function loadCatalog(refresh) {
  const r = await api("api/editor/catalog" + (refresh ? "?refresh=1" : ""));
  if (r.ok) { S.catalog = r.body; S.catalogError = null; }
  else S.catalogError = r.body?.error || `HTTP ${r.status}`;
}

async function loadSite() {
  const r = await api("api/site");
  if (r.ok) S.site = r.body;
}

async function loadConfig(pid) {
  const r = await api(`api/panels/${enc(pid)}/config`);
  if (r.ok) S.configs[pid] = r.body;
}

// ---------- changes, undo, draft ----------

const saveTimers = {};
// A press that leaves a typed field commits it before the press ends: drawn again only once the
// press is over, else what is pressed would be replaced under it and the click lost.
let pressing = false;
document.addEventListener("pointerdown", () => { pressing = true; }, true);
for (const over of ["pointerup", "pointercancel"]) document.addEventListener(over, () => setTimeout(() => { pressing = false; }), true);
function afterPress(fn) {
  if (!pressing) fn();
  else for (const over of ["pointerup", "pointercancel"]) document.addEventListener(over, () => setTimeout(fn), { once: true, capture: true });
}
// The layout and the looks chosen with it, as one step to undo.
const kept = (w) => JSON.stringify([w.layout, w.looks]);
const back = (w, step) => { [w.layout, w.looks] = JSON.parse(step); lookScope = {}; };
// [typed]: from a field left by typing (see afterPress).
function change(fn, typed) {
  const w = W();
  if (!w) return;
  w.undo.push(kept(w));
  if (w.undo.length > 100) w.undo.shift();
  w.redo = [];
  fn(w.layout);
  w.unsent = true;
  // How many changes are not sent yet (a draft kept from before: not known, 0).
  w.count = (w.count || 0) + 1;
  scheduleSave(S.view.pid);
  if (typed) afterPress(render); else render();
}
function scheduleSave(pid) {
  clearTimeout(saveTimers[pid]);
  saveTimers[pid] = setTimeout(() => saveDraft(pid), 600);
}
async function saveDraft(pid) {
  const w = S.work[pid];
  await put(`api/editor/panels/${enc(pid)}/draft`, { layout: w.layout, base_version: w.base, looks: w.looks });
}
function undo() {
  const w = W();
  if (!w?.undo.length) return;
  w.redo.push(kept(w));
  back(w, w.undo.pop());
  w.count = Math.max(0, (w.count || 0) - 1);
  w.unsent = true; scheduleSave(S.view.pid); render();
}
function redo() {
  const w = W();
  if (!w?.redo.length) return;
  w.undo.push(kept(w));
  back(w, w.redo.pop());
  w.count = (w.count || 0) + 1;
  w.unsent = true; scheduleSave(S.view.pid); render();
}

// A room deleted takes its room cards (on my dashboard, in other rooms) with it; the hub does the same.
// True when one was taken.
function dropLostRooms(layout) {
  const rooms = new Set(layout.pages.map((p) => p.id));
  const keep = (cards) => cards.filter((c) => kindOfCard(c.card) !== "room" || rooms.has(c.options?.page));
  let dropped = false;
  for (const holder of [...layout.pages, ...(layout.dashboard ? [layout.dashboard] : [])]) {
    const kept = keep(holder.cards || []);
    if (kept.length !== (holder.cards || []).length) { holder.cards = kept; dropped = true; }
  }
  return dropped;
}

function problems(layout) {
  const out = [];
  for (const page of layout.pages) {
    if (!page.title?.trim()) out.push(t("A room has no name."));
    for (const c of page.cards) {
      const p = cardProblem(c);
      if (p) out.push(`${page.title} ← ${cardLabel(c)}: ${p}`);
    }
  }
  return out;
}

async function send(force) {
  const pid = S.view.pid;
  // Cards of a room deleted before (an older version kept them): taken off, nothing to ask.
  if (dropLostRooms(JSON.parse(JSON.stringify(L())))) change((lay) => { dropLostRooms(lay); });
  const issues = problems(L());
  if (issues.length) { alert(t("Cannot send:\n") + issues.join("\n")); return; }
  clearTimeout(saveTimers[pid]);
  await saveDraft(pid);
  const r = await post(`api/editor/panels/${enc(pid)}/send`, { force: !!force });
  if (r.status === 409) {
    if (confirm(t("This panel's cards were changed on the panel itself after you started.\nSend your changes over them? (Cancel = discard your changes)"))) return send(true);
    return discard(true);
  }
  if (!r.ok) { alert(t("The hub refused the layout: ") + (r.body?.error || r.status)); return; }
  S.work[pid].unsent = false;
  S.work[pid].count = 0;
  // The looks chosen are the project's now.
  await Promise.all([loadEditor(), loadSite(), loadConfig(pid)]);
  toast(r.body.online ? t("Sent and applied on the panel.") : t("Sent. The panel is offline and will get it when it connects."));
  render();
}

async function discard(noAsk) {
  const pid = S.view.pid;
  if (!noAsk && !confirm(t("Discard all this panel's unsent changes?"))) return;
  clearTimeout(saveTimers[pid]);
  await api(`api/editor/panels/${enc(pid)}/draft`, { method: "DELETE" });
  delete S.work[pid];
  await loadEditor();
  S.page = DASH; S.sel = null;
  render();
}

// ---------- building pages and cards ----------

function nextCardId(layout, extra = []) {
  const taken = new Set([...layout.pages.flatMap((p) => p.cards.map((c) => c.id)), ...(layout.dashboard?.cards || []).map((c) => c.id), ...extra.map((c) => c.id)]);
  let n = 1;
  while (taken.has(`c${n}`)) n++;
  return `c${n}`;
}

function newCard(layout, entityId, extra) {
  const type = R.kinds[kindOf(entityId)].default;
  return { id: nextCardId(layout, extra), card: type, entities: [entityId], size: R.cards[type].default_size };
}

function pageId(wanted, taken) {
  const base = (wanted || "").toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "") || "page";
  if (!taken.has(base)) return base;
  let n = 2;
  while (taken.has(`${base}_${n}`)) n++;
  return `${base}_${n}`;
}

const controlsIn = (areaId) => S.catalog.entities.filter((e) => e.area_id === areaId && e.controllable).map((e) => e.entity_id);

// One page per room, with a default card for each of its devices.
function addRoomPages(layout, areaIds) {
  const areas = Object.fromEntries(S.catalog.areas.map((a) => [a.id, a]));
  for (const id of areaIds) {
    const area = areas[id];
    if (!area || layout.pages.some((p) => p.id === id)) continue;
    const page = { id: pageId(id, new Set(layout.pages.map((p) => p.id))), title: area.name, cards: [] };
    if (/^mdi:[a-z0-9-]+$/.test(area.icon || "")) page.icon = area.icon;
    layout.pages.push(page);
    for (const eid of controlsIn(id)) if (kindOf(eid)) page.cards.push(newCard(layout, eid, page.cards));
  }
}

// ---------- rendering: navigation ----------

function render() {
  renderNav();
  renderView();
}

// A menu row: its icon, its name, and what it counts or marks at its end.
function navItem(label, iconName, on, onclick, ...end) {
  return el("div", { class: "navitem" + (on ? " active" : ""), onclick }, iconName ? icon(iconName) : null, el("span", { class: "grow" }, label), ...end);
}

function renderNav() {
  const nav = $("nav");
  nav.replaceChildren();
  const o = S.overview;
  const v = S.view;
  const go = (view) => { S.view = view; render(); };
  nav.append(el("h2", {}, t("Overview")),
    navItem(t("Home"), "mdi:view-dashboard-outline", v.kind === "home", () => go({ kind: "home" })),
    navItem(t("Panels"), "mdi:tablet-dashboard", v.kind === "panels", () => go({ kind: "panels" }), el("span", { class: "n" }, o.panels.length)));
  for (const p of o.panels) {
    nav.append(el("div", { class: "navitem sub" + (v.kind === "panel" && v.pid === p.id ? " active" : ""), onclick: () => openPanel(p.id) },
      el("span", { class: "st" + (p.online ? " on" : ""), title: p.online ? t("Online") : t("Offline") }),
      el("span", { class: "grow" }, p.name),
      S.work[p.id]?.unsent ? el("span", { title: t("Unsent changes"), style: { color: "var(--accent)" } }, "✱") : null,
      p.app_too_old ? el("span", { class: "badge", title: APP_TOO_OLD() }, "⚠ " + t("update"))
        : p.app?.needs_update ? el("span", { class: "badge", title: appMissing() || t("Update available") }, t("update")) : null,
    ));
  }
  // Nothing to send while the app's file is not on the hub: the bell says why.
  const outdated = appMissing() ? 0 : o.panels.filter((p) => p.app?.needs_update && !p.app?.update).length;
  // One way in: the window with the panels waiting and the ways to install (docs/kiosk-plan.md, 4b).
  nav.append(el("h2", {}, t("Add a panel")),
    navItem(t("Add a panel"), "mdi:plus", v.kind === "pair", addPanelSheet, o.pending.length ? el("span", { class: "cnt" }, o.pending.length) : null),
    ...(outdated ? [navItem(t("Update all ({0})", outdated), "mdi:update", false, async () => { await post("api/app/update_all"); await refresh(); })] : []));
  if (o.discovered.length) {
    nav.append(el("h2", {}, t("Other panels on the network")));
    for (const d of o.discovered) nav.append(el("div", { class: "navitem", title: d.address }, el("span", { class: "st" }), el("span", { class: "grow muted" }, d.name)));
  }
  for (const [title, items] of PROJECT_SECTIONS()) {
    nav.append(el("h2", {}, title));
    for (const s of items) nav.append(navItem(s.label, s.icon, v.kind === "project" && (v.tab || "general") === s.id, () => openProject(s.id)));
  }
  const chip = $("projChip");
  chip.hidden = !S.site;
  chip.replaceChildren(icon("mdi:home-city-outline"), el("span", {}, S.site?.name || ""));
}

async function openPanel(pid, tab = "design") {
  S.view = { kind: "panel", pid, tab };
  // The panel's home page first, as on the panel.
  S.page = DASH; S.sel = null; S.menu = false; S.floorTab = "";
  // The devices' looks too: a panel may have changed them meanwhile.
  await Promise.all([S.configs[pid] ? null : loadConfig(pid), loadSite()]);
  render();
}

function openProject(tab) {
  S.view = { kind: "project", tab };
  // As they are now: a panel may have run or changed one since.
  if (tab === "scenes") S.scenes = null;
  render();
}

function renderView() {
  const view = $("view");
  // Where each scrolled part was, by name: drawn again, it stays there.
  const kept = Object.fromEntries([...view.querySelectorAll("[data-scroll]")].map((n) => [n.dataset.scroll, n.scrollTop]));
  const pageY = window.scrollY;
  view.replaceChildren();
  queueMicrotask(() => {
    for (const n of view.querySelectorAll("[data-scroll]")) if (kept[n.dataset.scroll] !== undefined) n.scrollTop = kept[n.dataset.scroll];
    window.scrollTo(0, pageY);
  });
  if (S.view.kind === "panel" && S.overview.panels.some((p) => p.id === S.view.pid)) return renderPanel(view);
  if (S.view.kind === "project") return renderProject(view);
  if (S.view.kind === "panels") return renderPanels(view);
  if (S.view.kind === "pair") return renderPair(view);
  renderHome(view);
}

// A page's head: its title, a line under it, and its buttons at the end.
function pageHead(title, sub, ...buttons) {
  return el("div", { class: "ph" }, el("div", {}, el("h1", {}, title), sub ? el("p", { class: "sub" }, sub) : null),
    buttons.length ? el("div", { class: "row" }, ...buttons) : null);
}

// How long ago, in the largest whole unit.
function sinceText(seconds) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 90) return t("just now");
  if (s < 5400) return t("{0} minutes ago", Math.round(s / 60));
  if (s < 129600) return t("{0} hours ago", Math.round(s / 3600));
  return t("{0} days ago", Math.round(s / 86400));
}

// Whether a panel is there, as a pill.
function statusPill(p) {
  if (p.online) return el("span", { class: "pill ok" }, t("Online"));
  return el("span", { class: "pill n" }, p.last_seen ? t("Offline, seen {0}", sinceText(Date.now() / 1000 - p.last_seen)) : t("Offline, not seen yet"));
}

// Every panel paired here: whether it is there, its app and its lock.
function renderPanels(view) {
  const panels = S.overview.panels;
  const online = panels.filter((p) => p.online).length;
  view.append(pageHead(t("Panels"), panels.length ? t("{0} of {1} panels online. Pick one to design it or change its settings.", online, panels.length) : null,
    el("button", { class: "primary", onclick: addPanelSheet }, icon("mdi:plus"), t("Add a panel"))));
  // Each panel's own settings come with its config: read once for those not read yet.
  const missing = panels.filter((p) => !S.configs[p.id] && !configsAsked.has(p.id));
  if (missing.length) {
    missing.forEach((p) => configsAsked.add(p.id));
    Promise.all(missing.map((p) => loadConfig(p.id))).then(() => { if (S.view.kind === "panels" && $("veil").hidden) renderView(); });
  }
  view.append(el("div", { class: "box" }, panels.length ? panelsTable(panels, true)
    : el("p", { class: "muted" }, t("No panel is paired yet. Install the app on a new panel, or set one up over adb."))));
}
const configsAsked = new Set();

// The sections where a panel has its own settings, each a mark; none: all from the project.
function ownMarks(p) {
  const cfg = S.configs[p.id]?.config;
  if (!cfg) return el("span", { class: "muted" }, "…");
  const own = cfg.overrides || {};
  const titles = SECTION_TITLES();
  const marks = ["display", "lock"].filter((s) => ownCount(own, s)).map((s) => titles[s]);
  if (cfg.installer_pin_set || cfg.user_pin_set) marks.push(t("PINs"));
  return marks.length ? el("div", { class: "row" }, marks.map((m) => el("span", { class: "own" }, m)))
    : el("span", { class: "muted" }, t("All from the project"));
}

// Panels asking to pair, each with its code; or the steps of the one being set up.
function renderPair(view) {
  const o = S.overview;
  if (S.pairing) return pairSteps(view, S.pairing);
  view.append(pageHead(t("Pair a panel"), t("A new panel on the same network asks to pair with a code on its screen. Check the code here, then name it and pick its rooms."),
    el("button", { onclick: installSheet }, icon("mdi:download"), t("Install the app"))));
  if (!o.pending.length) {
    view.append(el("div", { class: "box" }, el("p", { class: "muted" }, t("No panel is asking to pair. Start the app on a new panel on the same network: it shows here with a code."))));
    return;
  }
  for (const r of o.pending) {
    view.append(el("div", { class: "box" },
      // A code bound to the hub's pin comes a moment after the request (docs/lan-tls-plan.md, 5.2).
      el("h3", {}, r.name),
      r.code ? el("div", { class: "bigcode" }, r.code) : el("p", { class: "muted" }, t("Waiting for the panel…")),
      requestNotes(r),
      el("div", { class: "row", style: { marginTop: "10px" } },
        el("button", { class: "primary", disabled: !r.code, onclick: () => wizard(r) }, t("Set up")),
        el("button", { onclick: async () => { await post(`api/pending/${enc(r.request_id)}/reject`); await refresh(); } }, t("Reject")))));
  }
}

// What a panel is, and where it is mounted.
const deviceLine = (p) => `${TYPES[p.type] || PLATFORMS[p.platform || "android"] || p.platform}${p.model ? " · " + p.model : ""}`;
const areaName = (pid) => S.catalog?.areas.find((a) => a.id === S.editor[pid]?.area_id)?.name;

// The intercom's and AirPlay's state, for Home: read again when older than 20 s.
let servicesAt = 0;
function loadServices() {
  if (Date.now() - servicesAt < 20000) return;
  servicesAt = Date.now();
  Promise.all([loadIntercom(), api("api/airplay").then((r) => { airplay = r.ok ? r.body : { error: r.status }; })])
    .then(() => { if (S.view.kind === "home" && $("veil").hidden) renderView(); });
}

// One row of the services card: its icon, name, a line under it and its state.
function serviceRow(cls, iconName, name, line, pill, onclick) {
  return el("div", { class: "li", style: onclick ? { cursor: "pointer" } : {}, onclick },
    el("span", { class: "ico " + cls }, icon(iconName)), el("div", { class: "m" }, el("b", {}, name), el("span", { class: "muted" }, line)), pill);
}

function servicesCard() {
  const c = S.catalog;
  const ha = S.catalogError ? serviceRow("c", "mdi:home-assistant", "Home Assistant", S.catalogError, el("span", { class: "pill b" }, t("Not connected")))
    : serviceRow("c", "mdi:home-assistant", "Home Assistant", c ? t("{0} devices in {1} rooms", c.entities.length, c.areas.length) : t("Loading…"),
      c ? el("span", { class: "pill ok" }, t("Connected")) : null, () => openProject("devices"));
  const ic = intercom && !intercom.error ? intercom : null;
  const doors = ic ? ic.setup.devices.filter((d) => d.kind === "door") : [];
  const waiting = doors.filter((d) => !d.linked).length;
  const icPill = !ic ? null : !ic.enabled ? el("span", { class: "pill n" }, t("Turned off"))
    : !ic.installed ? el("span", { class: "pill b" }, t("Not installed")) : waiting ? el("span", { class: "pill w" }, t("Check"))
    : ic.running ? el("span", { class: "pill ok" }, t("Running")) : el("span", { class: "pill n" }, t("Starting…"));
  const icLine = !ic ? (intercom?.error ? t("Not available") : t("Loading…"))
    : waiting ? t("{0} doors, {1} not registered yet", doors.length, waiting) : t("{0} doors", doors.length);
  const ap = airplay && !airplay.error ? airplay : null;
  const apOn = ap ? ap.panels.filter((p) => p.enabled).length : 0;
  return el("div", { class: "box" }, el("h3", {}, t("Services")), el("div", { class: "lst" }, ha,
    serviceRow("v", "mdi:doorbell-video", t("Intercom"), icLine, icPill, () => openProject("intercom")),
    serviceRow("g", "mdi:cast-audio", "AirPlay", ap ? t("On for {0} of {1} panels", apOn, ap.panels.length) : (airplay?.error ? t("Not available") : t("Loading…")),
      ap ? el("span", { class: "pill " + (apOn ? "ok" : "n") }, apOn ? t("Running") : t("Turned off")) : null, () => openProject("airplay"))));
}

// The first panel asking to pair, with its code to check; or how to start one.
function pairCard(r) {
  if (!r) {
    return el("div", { class: "box" }, el("h3", {}, t("Pair a panel")),
      el("p", { class: "muted" }, t("No panel is asking to pair. Start the app on a new panel on the same network: it shows here with a code.")),
      el("div", { class: "row" }, el("button", { onclick: installSheet }, icon("mdi:download"), t("Install the app"))));
  }
  const more = S.overview.pending.length - 1;
  return el("div", { class: "box" }, el("h3", {}, t("A panel asks to pair")),
    el("p", { class: "muted" }, r.name, more > 0 ? " · " + t("{0} more waiting", more) : ""),
    r.code ? el("div", { class: "bigcode" }, r.code) : el("p", { class: "muted" }, t("Waiting for the panel…")),
    r.code ? el("p", { class: "muted" }, t("Is it the code on the panel's screen?")) : null,
    requestNotes(r),
    el("div", { class: "row" },
      el("button", { onclick: async () => { await post(`api/pending/${enc(r.request_id)}/reject`); await refresh(); } }, t("Reject")),
      el("button", { class: "primary", disabled: !r.code, onclick: () => pairPanel(r) }, icon("mdi:check"), t("Code matches"))));
}

// The home page: what needs doing, the services, then every panel as a card.
function renderHome(view) {
  const o = S.overview;
  const panels = o.panels;
  loadServices();
  const h = new Date().getHours();
  const hello = h < 12 ? t("Good morning") : h < 18 ? t("Good afternoon") : t("Good evening");
  const haLine = S.catalogError ? t("Home Assistant not connected") : t("Home Assistant connected");
  if (!panels.length) return renderWelcome(view, haLine);
  view.append(pageHead(hello, [S.site?.name || t("Project"), " · ", t("{0} panels", panels.length), " · ", haLine],
    el("button", { class: "primary", onclick: addPanelSheet }, icon("mdi:plus"), t("Add a panel"))));
  const open = o.open_panels || [];
  if (open.length) {
    view.append(el("div", { class: "alert" }, icon("mdi:alert-outline"),
      el("div", { class: "tx" }, t("No installer PIN on {0} of the panels: anyone at them has every permission and can release the full lock.", open.length)),
      el("button", { class: "sm", onclick: () => openProject("pins") }, t("Set the PIN"))));
  }
  view.append(el("div", { class: "grid2" }, pairCard(o.pending[0]), servicesCard()));
  view.append(el("h2", { style: { fontSize: "20px", margin: "22px 0 12px" } }, t("Panels")));
  view.append(el("div", { class: "grid3" }, panels.map(panelCard)));
}

// A panel on Home: its name, what and where it is, and its state as pills.
function panelCard(p) {
  const a = p.app || {};
  const where = areaName(p.id);
  const app = p.app_too_old ? el("span", { class: "pill w" }, t("Too old for this add-on"))
    : a.android_too_old ? el("span", { class: "pill b" }, t("Android too old"))
    : !a.version_name ? null
    : a.needs_update ? el("span", { class: "pill w", title: appMissing() }, appMissing()
      ? t("Update {0} not on the hub yet", S.overview.app?.version_name || "") : t("Update to {0}", S.overview.app?.version_name || ""))
    : el("span", { class: "pill n" }, t("App {0}", a.version_name));
  const lock = !a.version_name ? null : a.device_owner ? el("span", { class: "pill bl" }, icon("mdi:lock"), t("Full lock")) : el("span", { class: "pill n" }, t("No full lock"));
  return el("div", { class: "box pcard", onclick: () => openPanel(p.id) },
    el("div", { class: "ptop" }, el("span", { class: "pscr" }, icon("mdi:view-dashboard-outline")),
      el("div", { style: { minWidth: 0 } }, el("b", {}, p.name, S.work[p.id]?.unsent ? el("span", { title: t("Unsent changes"), style: { color: "var(--accent)" } }, " ✱") : null),
        el("div", { class: "muted" }, deviceLine(p) + (where ? " · " + where : "")))),
    el("div", { class: "row" }, statusPill(p), app, lock),
    connectionNote(p) ? el("div", { class: "muted small" }, connectionNote(p)) : null);
}

// Home with no panel yet: the first panel in three steps, and what can be set before it.
function renderWelcome(view, haLine) {
  const o = S.overview;
  const r = o.pending[0];
  view.append(pageHead(t("Welcome to Dar Hub"), [S.site?.name || t("Project"), " · ", haLine]));
  const step = (n, title, line, wait, ...extra) => el("li", { class: wait ? "wait" : "" }, el("b", {}, n),
    el("div", { class: "tx" }, el("strong", {}, title), el("span", { class: "muted" }, line), ...extra));
  view.append(el("div", { class: "grid2" },
    el("div", { class: "box" }, el("h3", {}, t("Your first panel")),
      el("ol", { class: "firststeps" },
        step(1, t("Install the app on the panel"), t("From the panel's browser or over adb: Add a panel shows the ways."), false,
          el("div", { class: "row", style: { marginTop: "8px" } }, el("button", { class: "primary sm", onclick: addPanelSheet }, icon("mdi:plus"), t("Add a panel")))),
        r ? step(2, t("Check its code"), r.name, false, r.code ? el("div", { class: "bigcode", style: { fontSize: "30px", margin: "6px 0" } }, r.code) : el("div", { class: "muted" }, t("Waiting for the panel…")),
          requestNotes(r),
          el("div", { class: "row" }, el("button", { class: "sm", onclick: async () => { await post(`api/pending/${enc(r.request_id)}/reject`); await refresh(); } }, t("Reject")),
            el("button", { class: "primary sm", disabled: !r.code, onclick: () => pairPanel(r) }, icon("mdi:check"), t("Code matches"))))
          : step(2, t("Check its code"), t("Waiting for a panel on the network… Its code shows here and on its screen."), true),
        step(3, t("Name it and pick its rooms"), t("Then send: the panel shows its rooms' pages, ready to change."), true))),
    servicesCard()));
  if (o.discovered.length) {
    view.append(el("div", { class: "box" }, el("h3", {}, t("Other panels on the network")),
      el("p", { class: "muted" }, t("Panels paired with another hub, seen on this network.")),
      el("div", { class: "lst" }, o.discovered.map((d) => el("div", { class: "li" }, el("span", { class: "ico" }, icon("mdi:tablet")),
        el("div", { class: "m" }, el("b", {}, d.name), el("span", { class: "muted" }, d.address)))))));
  }
  view.append(el("div", { class: "box" }, el("h3", {}, t("Before the first panel")),
    el("p", { class: "muted" }, t("These hold for every panel paired later.")),
    el("div", { class: "row" },
      el("button", { onclick: () => openProject("pins") }, icon("mdi:key-variant"), t("PINs and permissions")),
      el("button", { onclick: () => openProject("devices") }, icon("mdi:devices"), t("Device types")),
      el("button", { onclick: () => openProject("general") }, icon("mdi:information-outline"), t("General")))));
}

// A request whose code matched: on to naming it and its rooms.
function pairPanel(r) {
  wizard(r);
  approvePairing(S.pairing);
}

function panelsTable(panels, full = false) {
  const status = statusPill;
  const appText = (p) => {
    const a = p.app || {};
    if (p.app_too_old) return el("span", { class: "msg warn" }, t("Too old for this add-on"));
    if (a.android_too_old) return el("span", { class: "msg error" }, t("Android too old"));
    if (!a.version_name) return el("span", { class: "muted" }, t("Not known yet"));
    return el("span", {}, a.version_name, a.needs_update ? el("span", { class: "msg warn", title: appMissing() }, " · " + (appMissing()
      ? t("update {0} not on the hub yet", S.overview.app?.version_name || "") : t("update {0}", S.overview.app?.version_name || ""))) : null);
  };
  const lock = (p) => !p.app?.version_name ? "" : p.app.device_owner ? t("Full lock") : t("No full lock");
  const rows = panels.map((p) => el("tr", { class: "clickable", onclick: () => openPanel(p.id) },
    el("td", {}, el("strong", {}, p.name), el("div", { class: "muted" }, [deviceLine(p), areaName(p.id)].filter(Boolean).join(" · ")),
      connectionNote(p) ? el("div", { class: "muted" }, connectionNote(p)) : null),
    el("td", {}, status(p)), el("td", {}, appText(p)), el("td", { class: "muted" }, lock(p)),
    full ? el("td", {}, ownMarks(p)) : null,
    full ? el("td", {}, el("button", { class: "sm", onclick: (e) => { e.stopPropagation(); openPanel(p.id); } }, t("Open"))) : null));
  return el("div", { class: "tablewrap" }, el("table", { class: "home stack" },
    el("tr", {}, el("th", {}, t("Panel")), el("th", {}, t("Status")), el("th", {}, t("App")), el("th", {}, t("Lock")),
      full ? el("th", {}, t("Own settings")) : null, full ? el("th", {}, "") : null), rows));
}

// ---------- rendering: one panel ----------

function renderPanel(view) {
  const pid = S.view.pid;
  const p = S.overview.panels.find((x) => x.id === pid);
  useGrid(pid);
  const w = W();
  const a = p.app || {};
  const tabs = [["design", t("Design"), "mdi:view-dashboard-edit-outline"], ["settings", t("Settings"), "mdi:cog-outline"]];
  const note = connectionNote(p);
  view.append(el("div", { class: "crumb", onclick: () => { S.view = { kind: "panels" }; render(); } }, icon("mdi:chevron-left"), t("Panels")));
  view.append(pageHead(p.name, [statusPill(p), " · ", deviceLine(p), a.version_name ? " · " + t("App {0}", a.version_name) : "", note ? [" · ", note] : null],
    el("div", { class: "tabs" }, tabs.map(([id, label, ic]) =>
      el("button", { class: S.view.tab === id ? "active" : "", onclick: () => { S.view.tab = id; render(); } }, icon(ic), label)))));
  if (p.app_too_old) view.append(el("div", { class: "alert" }, icon("mdi:alert-outline"), el("div", { class: "tx" }, APP_TOO_OLD())));
  if (S.view.tab === "design") {
    // The panel's pages as tabs: my dashboard, each room, the rooms menu.
    const go = (page, menu) => { S.page = page; S.menu = menu; S.sel = null; render(); };
    const pages = w?.layout?.pages || [];
    const tab = (label, iconName, on, onclick) => el("button", { class: "chip" + (on ? " on" : ""), onclick }, icon(iconName), label);
    view.append(el("div", { class: "dtool" },
      el("div", { class: "chips ptabs" },
        tab(t("My dashboard"), "mdi:view-dashboard-outline", !S.menu && S.page === DASH, () => go(DASH, false)),
        pages.map((pg, i) => tab(pg.title || t("Room"), pg.icon || "mdi:floor-plan", !S.menu && S.page === i, () => go(i, false))),
        tab(t("Rooms menu"), "mdi:menu", S.menu, () => go(S.page, true))),
      el("span", { class: "spacer" }),
      el("div", { class: "row dtools" },
        el("button", { class: "undo", disabled: !w?.undo.length, onclick: undo, title: t("Undo") + " (Ctrl+Z)", "aria-label": t("Undo") }, icon("mdi:undo")),
        el("button", { class: "undo", disabled: !w?.redo.length, onclick: redo, title: t("Redo") + " (Ctrl+Y)", "aria-label": t("Redo") }, icon("mdi:redo")),
        w?.unsent ? el("span", { class: "pill w" }, w.count ? t("{0} not sent", w.count) : t("Unsent changes"))
          : el("span", { class: "pill ok" }, t("Same as the panel")),
        el("button", { class: "danger", disabled: !w?.unsent, onclick: () => discard() }, t("Discard")),
        el("button", { class: "primary", onclick: () => send(false) }, icon("mdi:send"), t("Send to panel")))));
  }
  if (S.view.tab === "design") renderDesign(view);
  else renderSettings(view, p);
}

// ---------- my dashboard (S.page === DASH) ----------

const DASH = -1;

// Until it is customized, as the panel shows it: the clock, then the rooms' scenes (copies).
function defaultDashboard(l) {
  const seen = new Set();
  const scenes = l.pages.flatMap((p) => p.cards)
    .filter((c) => kindOfCard(c.card) === "scene" && !seen.has(c.entities.join()) && seen.add(c.entities.join()))
    .map((c) => { const copy = JSON.parse(JSON.stringify(c)); copy.id = "dash_" + c.id; delete copy.pos; return copy; });
  return [{ id: "dash_clock", card: "widget.clock", entities: [], size: "4x4" }, ...scenes];
}

// The open room, or my dashboard as a page.
function curPage(l) {
  if (S.page !== DASH) return l.pages[S.page];
  return { id: "__dashboard", title: t("My dashboard"), icon: "mdi:view-dashboard-outline", cards: l.dashboard ? l.dashboard.cards : defaultDashboard(l) };
}

// The cards a change edits: my dashboard is saved the first time it is changed.
function pageCards(l) {
  if (S.page !== DASH) return l.pages[S.page].cards;
  if (!l.dashboard) l.dashboard = { cards: defaultDashboard(l) };
  return l.dashboard.cards;
}

function renderDesign(view) {
  const layout = L();
  if (!layout) return;
  if (S.catalogError) view.append(el("p", { class: "msg error" }, t("Could not read Home Assistant's devices: ") + S.catalogError));
  const eff = S.configs[S.view.pid]?.effective || {};
  const rtl = eff.lang === "ar";
  if (S.page !== DASH) S.page = Math.min(S.page, Math.max(0, layout.pages.length - 1));
  // No room yet: the rooms menu, where rooms are added.
  if (!layout.pages.length && S.page !== DASH) S.menu = true;
  const page = curPage(layout);

  // Top bar, as on the panel: the page's name with ▾ opens the rooms menu; ⌂ my dashboard.
  const now = new Date();
  const title = S.menu ? t("Rooms") : page?.title || "";
  const top = el("div", { class: "dtop" },
    el("span", { class: "dtitle", title: t("Rooms menu"), onclick: () => { S.menu = !S.menu; S.sel = null; render(); } },
      S.menu ? null : icon(page?.icon || "mdi:home-outline", { style: { fontSize: "20px" } }),
      el("span", {}, title), icon(S.menu ? "mdi:chevron-up" : "mdi:chevron-down", { style: { fontSize: "20px" } })),
    el("span", { class: "clock" }, `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`),
    S.page !== DASH || S.menu
      ? el("span", { class: "dhome", title: t("My dashboard"), onclick: () => { S.page = DASH; S.menu = false; S.sel = null; render(); } }, icon("mdi:home-outline"))
      : null);

  const main = el("div", { class: "dmain" }, top);
  if (S.menu) {
    renderRoomsMenu(main);
  } else {
    const screensBox = el("div", { class: "screens", "data-scroll": `screens:${S.view.pid}:${S.page}` });
    const { placed, screens, grids } = pack(page.cards);
    for (let s = 0; s < screens; s++) {
      const grid = screenEl();
      grid.dataset.screen = String(s);
      grid.style.height = "100%";
      if (screens > 1) grid.append(el("span", { class: "screenlabel" }, t("Screen {0} of {1} (swipe)", s + 1, screens)));
      for (const pl of placed.filter((x) => x.screen === s)) grid.append(cardCell(pl, page));
      emptySquares(grids[s], (col, row, w, h) => grid.append(emptyCell({ screen: s, col, row, w, h })));
      screensBox.append(grid);
    }
    // Room for one more screen after the last, as on the panel in edit mode.
    const grid = screenEl();
    grid.dataset.screen = String(screens);
    grid.append(el("span", { class: "screenlabel" }, t("Screen {0} (new, kept once a card is added)", screens + 1)));
    emptySquares(null, (col, row, w, h) => grid.append(emptyCell({ screen: screens, col, row, w, h })));
    screensBox.append(grid);
    main.append(screensBox);
  }
  // The panel's shape, near enough: its cells a little wider than high, and its top bar.
  const aspect = (COLS * 1.16) / (ROWS + 0.7);
  const device = el("div", { class: "device" + (eff.theme === "dark" ? " dark" : ""), dir: rtl ? "rtl" : "ltr",
    style: { aspectRatio: aspect.toFixed(3), maxWidth: `min(1080px, calc(78vh * ${aspect.toFixed(3)}))` } }, main);
  const selected = !S.menu && S.sel !== null && page?.cards[S.sel] ? S.sel : null;
  if (selected === null) S.sel = null;
  view.append(S.menu ? device : el("div", { class: "stage" }, el("div", { class: "dcol" }, device, gridNote(page)),
    selected !== null ? inspector(page) : addPalette()));
  view.append(el("p", { class: "muted" }, S.menu
    ? t("Floors are tabs: the pencil for name, icon and deleting, + to add a floor. Drag a room to any cell, or onto another to swap them; + in an empty cell adds a room. A room's pencil sets its name, shape and size; tapping it opens it.")
    : t("Tap a card: its settings show beside the screen. Drag it to an empty spot, or onto another card to swap them; drag its edge or corner to resize it. + adds a device, an app or a widget.")));
  const issues = problems(layout);
  for (const m of issues) view.append(el("div", { class: "msg error" }, m));
}

// A group's devices on its card, as the panel shows them at this size (ui/GroupParts.kt): a segment for
// each, then their pictures, then a row for each with its name (covers: their pictures large). Null for a
// strip one unit high, which has no room for them.
function groupMarks(c, pl, ids) {
  const card = kindOfCard(c.card);
  const picture = (id) => cardGlyph(memberOf(c, id), { style: { fontSize: "10px" } });
  const more = (n) => el("span", { class: "more" }, `\u2066+${n}\u2069`);
  const some = (cls, room, draw) => {
    const shown = ids.length > room ? room - 1 : ids.length;
    return el("span", { class: "marks " + cls }, ...ids.slice(0, shown).map(draw), ids.length > shown ? more(ids.length - shown) : null);
  };
  const named = (id) => el("span", {}, picture(id), el("i", {}, device(id)?.name || id));
  if (pl.h >= 4 && pl.w >= 2) {
    if (card === "cover" && pl.w >= 4) return some("tiles", 8, named);
    const two = pl.w >= 4 && ids.length > 4;
    return some(two ? "rows two" : "rows", two ? 8 : pl.w >= 4 ? 4 : 3, named);
  }
  if (pl.w >= 4 && pl.h >= 2 && card !== "media") return some("minis", 5, (id) => el("span", {}, picture(id)));
  return pl.h >= 2 || pl.w < 2 ? el("span", { class: "marks segs" }, ...ids.slice(0, 12).map(() => el("span"))) : null;
}

function cardCell(pl, page) {
  const c = pl.card;
  const index = page.cards.indexOf(c);
  const known = !S.catalog.entities.length || c.entities.every((id) => entities()[id]);
  // As the panel draws it at this size: large a dial, wide a bar across, tall a bar up.
  const single = c.entities.length === 1;
  const dial = pl.w >= 4 && pl.h >= 4 && (c.card === "climate" || (single && ["light", "cover"].includes(c.card)));
  const wide = pl.h <= 2 && pl.w >= 4, tall = pl.w <= 2 && pl.h >= 4;
  const barred = single && ((c.card === "light" && lightCardModes(c).includes("brightness")) || c.card === "cover");
  // A light (but the dial): its pad, the power button and the name, laid out as on the panel.
  const lamp = c.card === "light" && !dial && pl.w >= 2 && pl.h >= 2;
  const padded = lightCardModes(c).length > 0;
  // One cell high or wide: a small icon and the name, side by side when it is two cells wide.
  const tiny = pl.w < 2 || pl.h < 2;
  // One unit high (two cells): no room for the kind tag above the content.
  const small = pl.h <= 2;
  // Its picture fills the card, as on the panel (ui/DeviceCard.kt): over its name, or beside it where the card is wide.
  const shown = deviceOf(c) || fixtureOf(c);
  const pictured = kindOfCard(c.card) !== "climate" && shown && anyPicture(shown, "100%")
    // A light with an icon chosen for it: that, as large.
    || (lamp && dressed(c).icon ? icon(dressed(c).icon, { style: { fontSize: `${Math.min(pl.w, pl.h) * 9 + 26}px` } }) : null);
  const cls = ["cell", "card", pictured ? "pictured" : lamp ? "lamp" : "", pictured && pl.w >= 2 * pl.h ? "across" : "", wide ? "wide" : "", tall ? "tall" : "", dial ? "big" : "",
    tiny ? "tiny" : "", small ? "small" : "", tiny && !wide && pl.w >= 2 ? "row" : "", S.sel === index ? "selected" : "", known ? "" : "missing"].join(" ");
  const members = membersOf(c);
  const marks = pictured && members && GROUP_KINDS.includes(kindOfCard(c.card)) ? groupMarks(c, pl, readMembers(c)) : null;
  // Covers large are their own pictures: no picture of the group beside them.
  const tiles = marks?.classList.contains("tiles");
  const body = pictured
    ? [tiles ? null : el("span", { class: "stage3" }, pictured),
       el("span", { class: "words" }, el("span", { class: "lbl" }, cardLabel(c)), pl.w >= 2 * pl.h ? marks : null),
       pl.w >= 2 * pl.h ? null : marks,
       members && !marks ? el("span", { class: "cnt" }, `\u2066×${members.length}\u2069`) : null,
       lamp ? el("span", { class: "pwr" }, icon("mdi:power")) : null,
       barred && pl.w >= 4 && pl.h >= 4 ? el("span", { class: "bar" }) : null]
    : lamp
    ? [el("span", { class: "pad" }, padded ? el("span", { class: "fill" }) : cardGlyph(c)),
       el("span", { class: "pwr" }, icon("mdi:power")), el("span", { class: "lbl" }, cardLabel(c))]
    : dial
    ? [el("div", { class: "ring" }, icon(cardIcon(c)), el("span", { class: "lbl" }, cardLabel(c)))]
    : wide
      ? [cardGlyph(c, { style: { fontSize: "32px" } }), el("span", { class: "lbl" }, cardLabel(c)), barred ? el("span", { class: "bar" }) : null]
      : tall
        ? [cardGlyph(c), el("span", { class: "lbl" }, cardLabel(c)), barred ? el("span", { class: "vbar" }) : null]
        : [cardGlyph(c), el("span", { class: "lbl" }, cardLabel(c))];
  let roomCls = "", roomBg = "";
  if (kindOfCard(c.card) === "room") {
    const room = L().pages.find((p) => p.id === c.options?.page);
    const look = roomLook(c.card, room?.id);
    body.splice(0, body.length,
      look.cls ? null : icon(cardIcon(c), { class: "ricon" }),
      el("div", { class: "rname" }, el("b", {}, cardLabel(c)), el("span", {}, c.card === "room.summary" && room ? t("{0} cards", room.cards.length) : "")));
    roomCls = ` rtile ${look.cls}`;
    roomBg = look.image;
  }
  if (kindOfCard(c.card) === "camera" && known && c.entities[0]) {
    // The camera's picture now, as the panel shows it; again at most once a minute.
    body.splice(0, body.length, el("div", { class: "rname" }, el("b", {}, cardLabel(c)), el("span", {}, c.options?.live ? t("Live") : "")));
    roomCls = " rtile pic";
    roomBg = `url("api/editor/camera/${enc(c.entities[0])}?m=${Math.floor(Date.now() / 60000)}"), linear-gradient(#3a3f44, #3a3f44)`;
  }
  const selected = S.sel === index;
  const node = el("div", {
    class: cls + roomCls, tabindex: "0", role: "button", "aria-label": `${cardLabel(c)}, ${pl.w} × ${pl.h}`,
    title: known ? (small || lamp ? SHAPES[c.card] || "" : "") : t("Device not in Home Assistant"),
    style: { gridColumn: `${pl.col + 1} / span ${pl.w}`, gridRow: `${pl.row + 1} / span ${pl.h}`, backgroundImage: roomBg },
    dataset: { index: String(index) },
    onpointerdown: (ev) => grabCard(ev, node, pl, page, index),
    onkeydown: (ev) => cardKey(ev, page, index),
  }, el("span", { class: "kind" }, SHAPES[c.card] || ""), ...body,
    el("span", { class: "szb" }, `${pl.w} × ${pl.h}`),
    // Its sides and corners, to resize it from any of them (e: the inline end, the left in right to left).
    // One cell high or wide, its corner alone: the rest is left to drag it by.
    selected ? (tiny ? ["se"] : ["n", "s", "e", "w", "ne", "nw", "se", "sw"]).map((h) => el("span", { class: "rh " + h, "data-rh": h })) : null);
  return node;
}

// ---------- moving and resizing a card on the screen: mouse, pen and finger, by whole cells ----------

const overlaps = (a, b) => a.screen === b.screen && a.col < b.col + b.w && b.col < a.col + a.w && a.row < b.row + b.h && b.row < a.row + a.h;
// Free for [box] on the grid, but for the card [self].
const roomFor = (placed, self, box) => box.col >= 0 && box.row >= 0 && box.col + box.w <= COLS && box.row + box.h <= ROWS
  && !placed.some((p) => p !== self && overlaps(p, box));

// Every card keeps the place it shows now (as placeCard), [card] then where [at] says, in
// reading order after. Its index then.
function pinAll(cards, card, at) {
  pack(cards).placed.forEach((p) => { p.card.pos = { screen: p.screen, col: p.col, row: p.row }; });
  if (at) card.pos = at;
  cards.sort((a, b) => (a.pos.screen - b.pos.screen) || (a.pos.row - b.pos.row) || (a.pos.col - b.pos.col));
  return cards.indexOf(card);
}

// The size a card's shape allows nearest to [w] x [h] from where it is: any from its least
// when its size is free, else the nearest of its sizes. Null when none fits on the grid there.
// [room]: the cells it may take either way (to the grid's end and bottom unless given, as for
// a start or top edge, which keeps the other edge where it is).
function fitSize(c, pl, w, h, room = { w: COLS - pl.col, h: ROWS - pl.row }) {
  const spec = R.cards[c.card];
  if (!spec) return null;
  if (spec.free_size) {
    const [mw, mh] = spanOf(spec.min_size || "1x1");
    w = Math.min(Math.max(w, mw), room.w); h = Math.min(Math.max(h, mh), room.h);
    return w >= mw && h >= mh ? { w, h, size: `${w}x${h}` } : null;
  }
  let best = null;
  for (const size of spec.sizes) {
    const [sw, sh] = spanOf(size);
    if (sw > room.w || sh > room.h) continue;
    const d = Math.abs(sw - w) + Math.abs(sh - h) + (sw === pl.w && sh === pl.h ? -0.5 : 0);
    if (!best || d < best.d) best = { w: sw, h: sh, size, d };
  }
  return best;
}

// The cell of the screens under a point: {screen, col, row}, or null off them.
function cellAt(x, y) {
  for (const grid of document.querySelectorAll(".screens .screen[data-screen]")) {
    const r = grid.getBoundingClientRect();
    if (y < r.top || y > r.bottom || x < r.left || x > r.right) continue;
    const g = gridPitch(grid);
    const fromStart = g.rtl ? r.right - g.end - x : x - r.left - g.start;
    return { screen: Number(grid.dataset.screen), col: Math.min(COLS - 1, Math.max(0, Math.floor(fromStart / g.px))),
      row: Math.min(ROWS - 1, Math.max(0, Math.floor((y - r.top - g.top) / g.py))) };
  }
  return null;
}
function gridPitch(grid) {
  const cs = getComputedStyle(grid), r = grid.getBoundingClientRect();
  const rtl = cs.direction === "rtl";
  const left = parseFloat(cs.paddingLeft) || 0, right = parseFloat(cs.paddingRight) || 0;
  const top = parseFloat(cs.paddingTop) || 0, bottom = parseFloat(cs.paddingBottom) || 0;
  const cg = parseFloat(cs.columnGap) || 0, rg = parseFloat(cs.rowGap) || 0;
  return { rtl, start: rtl ? right : left, end: rtl ? left : right, top,
    px: (r.width - left - right + cg) / COLS, py: (r.height - top - bottom + rg) / ROWS };
}

let grab = null;
function grabCard(ev, node, pl, page, index) {
  if (ev.button > 0 || !node.parentElement) return;
  const handle = ev.target.closest("[data-rh]");
  const at = cellAt(ev.clientX, ev.clientY);
  grab = { node, pl, page, index, mode: handle ? handle.dataset.rh : "move", x: ev.clientX, y: ev.clientY,
    g: gridPitch(node.parentElement), placed: pack(page.cards).placed, moved: false, to: null,
    dc: at ? at.col - pl.col : 0, dr: at ? at.row - pl.row : 0 };
  try { node.setPointerCapture(ev.pointerId); } catch (_) { /* not captured: the document still hears it */ }
  if (handle) ev.preventDefault();
}
document.addEventListener("pointermove", (ev) => {
  if (!grab) return;
  const { node, pl, g } = grab;
  let dx = ev.clientX - grab.x;
  const dy = ev.clientY - grab.y;
  if (!grab.moved && Math.hypot(dx, dy) < 6) return;
  if (!grab.moved) { grab.moved = true; node.classList.add("live"); }
  ev.preventDefault();
  const self = grab.placed[grab.index];
  let to;
  if (grab.mode === "move") {
    const at = cellAt(ev.clientX, ev.clientY);
    if (!at) return;
    const box = { screen: at.screen, col: Math.min(Math.max(at.col - grab.dc, 0), COLS - pl.w),
      row: Math.min(Math.max(at.row - grab.dr, 0), ROWS - pl.h), w: pl.w, h: pl.h };
    // Onto another card: the two swap.
    const hit = grab.placed.find((p) => p !== self && overlaps(p, { ...at, w: 1, h: 1 }));
    to = roomFor(grab.placed, self, box) ? { ...box, ok: true }
      : hit ? { screen: hit.screen, col: hit.col, row: hit.row, w: pl.w, h: pl.h, ok: true, swap: hit } : { ...box, ok: false };
    const grid = document.querySelector(`.screens .screen[data-screen="${to.screen}"]`);
    if (grid && node.parentElement !== grid) grid.append(node);
  } else {
    if (g.rtl) dx = -dx;
    // The sides the handle holds: a start (w) or top (n) one moves where the card starts and
    // keeps its other edge.
    const m = grab.mode, dw = Math.round(dx / g.px), dh = Math.round(dy / g.py);
    const w = pl.w + (m.includes("e") ? dw : m.includes("w") ? -dw : 0);
    const h = pl.h + (m.includes("s") ? dh : m.includes("n") ? -dh : 0);
    const room = { w: m.includes("w") ? pl.col + pl.w : COLS - pl.col, h: m.includes("n") ? pl.row + pl.h : ROWS - pl.row };
    const fit = fitSize(grab.page.cards[grab.index], pl, Math.max(1, w), Math.max(1, h), room) || { w: pl.w, h: pl.h, size: null };
    const box = { screen: pl.screen, col: m.includes("w") ? pl.col + pl.w - fit.w : pl.col,
      row: m.includes("n") ? pl.row + pl.h - fit.h : pl.row, w: fit.w, h: fit.h };
    to = { ...box, size: fit.size, ok: !!fit.size && roomFor(grab.placed, self, box) };
  }
  grab.to = to;
  document.querySelectorAll(".card.swapwith").forEach((n) => n.classList.remove("swapwith"));
  if (to.swap) document.querySelector(`.screens .card[data-index="${grab.placed.indexOf(to.swap)}"]`)?.classList.add("swapwith");
  node.style.gridColumn = `${to.col + 1} / span ${to.w}`;
  node.style.gridRow = `${to.row + 1} / span ${to.h}`;
  node.classList.toggle("bad", !to.ok);
  node.querySelector(".szb").textContent = to.ok ? `${to.w} × ${to.h}` : t("No room");
});
function dropCard(cancelled) {
  if (!grab) return;
  const { pl, index, to, moved } = grab;
  grab = null;
  if (!moved) {
    // A tap: selects the card, its settings beside the panel (below it on a narrow page).
    if (cancelled) return;
    if (S.sel === index) showSettings();
    S.sel = index; render();
    return;
  }
  const same = to && to.screen === pl.screen && to.col === pl.col && to.row === pl.row && to.w === pl.w && to.h === pl.h;
  if (cancelled || !to || !to.ok || same) {
    if (to && !to.ok && !cancelled) toast(t("No room there, so the card went back."));
    render();
    return;
  }
  change((l) => {
    const cards = pageCards(l);
    const card = cards[index];
    if (to.swap) { if (placeCard(cards, index, to.swap.screen, to.swap.col, to.swap.row)) S.sel = cards.indexOf(card); return; }
    if (to.size) {
      // From a start or top edge it starts elsewhere too.
      const moved = to.col !== pl.col || to.row !== pl.row;
      pinAll(cards, card, moved ? { screen: to.screen, col: to.col, row: to.row } : undefined);
      card.size = to.size; S.sel = cards.indexOf(card); return;
    }
    S.sel = pinAll(cards, card, { screen: to.screen, col: to.col, row: to.row });
  });
}
document.addEventListener("pointerup", () => dropCard(false));
document.addEventListener("pointercancel", () => dropCard(true));

// The keyboard on a card: Enter selects it (again: into its settings); the arrows move it a cell,
// with Shift they resize it.
function cardKey(ev, page, index) {
  if (ev.key === "Enter" || ev.key === " ") {
    ev.preventDefault();
    if (S.sel === index) document.querySelector(".inspector input")?.focus(); else { S.sel = index; render(); focusCard(index); }
    return;
  }
  const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key];
  if (!step) return;
  ev.preventDefault();
  let [dx, dy] = step;
  if (getComputedStyle(ev.currentTarget).direction === "rtl") dx = -dx;
  const placed = pack(page.cards).placed;
  const pl = placed[index];
  if (ev.shiftKey) {
    const fit = fitSize(page.cards[index], pl, Math.max(1, pl.w + dx), Math.max(1, pl.h + dy));
    if (!fit || (fit.w === pl.w && fit.h === pl.h) || !roomFor(placed, pl, { ...pl, w: fit.w, h: fit.h })) return;
    change((l) => { const cards = pageCards(l); const card = cards[index]; pinAll(cards, card); card.size = fit.size; S.sel = cards.indexOf(card); });
  } else {
    const box = { ...pl, col: pl.col + dx, row: pl.row + dy };
    if (!roomFor(placed, pl, box)) return;
    change((l) => { const cards = pageCards(l); S.sel = pinAll(cards, cards[index], { screen: box.screen, col: box.col, row: box.row }); });
  }
  focusCard(S.sel);
}
function focusCard(index) {
  document.querySelector(`.screens .card[data-index="${index}"]`)?.focus({ preventScroll: true });
}

// What is beside the panel: the lists to add from, or the selected card's settings; one touch from
// one to the other.
let lastSel = null;  // the card selected before going to the lists, by id
function sideTabs(settings) {
  const cards = curPage(L())?.cards || [];
  const back = settings ? S.sel : cards.findIndex((c) => c.id === lastSel);
  return el("div", { class: "tabs side" },
    el("button", { class: settings ? "" : "active", onclick: () => { if (settings) { lastSel = cards[S.sel]?.id; S.sel = null; render(); } } }, icon("mdi:plus"), t("Add")),
    el("button", { class: settings ? "active" : "", disabled: !settings && back < 0, title: !settings && back < 0 ? t("Tap a card on the screen") : "",
      onclick: () => { if (!settings) { S.sel = back; render(); } } }, icon("mdi:tune-variant"), t("Card settings")));
}
// Below the panel on a narrow page: brought into sight.
function showSettings() {
  if (innerWidth > 1150) return;
  queueMicrotask(() => document.querySelector(".inspector")?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
}

// What the selected card's settings offer is the hub's to say, as it is for the panel: asked when
// it is selected and again after each change; the last answer is shown until the next one comes.
let offer = {};
function offeredFor(c) {
  const of = `${S.view.pid} ${S.page} ${c.id}`;
  const asked = JSON.stringify([c.card, c.entities, c.options, c.size, c.icon]);
  if (offer.of !== of) offer = { of };
  if (offer.asked !== asked) {
    offer.asked = asked;
    const mine = offer;
    api("api/editor/card_options", { method: "POST", body: JSON.stringify({ card: c }) }).then((r) => {
      if (offer !== mine || mine.asked !== asked) return;
      if (!r.ok) toast(t("Could not read this card's settings"));
      mine.got = r.ok ? r.body : {};
      afterPress(() => {
        const node = document.querySelector(".inspector");
        const page = S.view.kind === "panel" && curPage(L());
        if (node && page?.cards[S.sel]?.id === c.id) node.replaceWith(inspector(page));
      });
    });
  }
  return offer.got;
}

// The options about how a card looks, and those that are the installer's; the rest is what it
// controls (the panel's own sections: ui/CardSettings.kt).
const LOOK_OPTIONS = new Set(["on_color", "on_look", "lamp_look", "cover_type", "cover_look", "curtain_color", "shutter_color", "blind_color"]);
const ADVANCED_OPTIONS = new Set(["ask_pin", "long_press", "group_members"]);
// The kinds that act on nothing (CardKind.controllable in PanelLayout.kt, and a camera).
const NO_ACTION = new Set(["sensor", "camera", "widget", "room", "app"]);
// Chosen with the card's icon.
const ICON_OPTIONS = ["fixture", "picture", "speaker_pictures"];

// The selected card's settings, all of them, beside the panel: each change shows on it at once.
// Its name and icon, look and control first, then its size (dragged on the screen too), then
// what few need. Nothing is behind another button.
function inspector(page) {
  const index = S.sel;
  // As the panel shows it, with its device's look; what is changed is kept by the rule of [worn].
  const stored = page.cards[index];
  const c = clone(dressed(stored));
  const everywhere = lookEverywhere(stored);
  const spec = R.cards[c.card] || { sizes: [], options: {} };
  const kind = kindOfCard(c.card);
  const d = c.entities[0] ? device(c.entities[0]) : null;
  // A scene of the project's that asks by itself, on every panel: said, not set on its card.
  const own = c.entities.length === 1 ? d?.features || [] : [];
  const asksItself = own.includes("asks_pin") ? t("This scene asks for the PIN on every panel. Change it where the scene is edited.")
    : own.includes("asks_confirm") ? t("This scene asks to confirm on every panel. Change it where the scene is edited.") : null;
  const got = offeredFor(c);
  const offered = got || {};
  // My dashboard, not customized yet, is saved with this card as it is changed.
  const edit = (fn, typed) => change((l) => { const cards = pageCards(l);
    fn();
    const r = worn(stored, c, everywhere);
    if (r.id) setDeviceLook(r.id, r.look);
    cards[index] = r.card;
  }, typed);
  const section = (name, ...rows) => rows.flat().some(Boolean) ? el("section", {}, el("h4", {}, name), ...rows) : null;
  const options = Object.entries(spec.options || {}).filter(([key]) => key in offered && !ICON_OPTIONS.includes(key));
  const rows = (keys) => options.filter(([key]) => keys(key)).map(([key, opt]) => optionField(c, key, opt, offered, edit));
  const variants = kind === "widget" ? [] : variantsFor(c);
  return el("aside", { class: "inspector box" },
    sideTabs(true),
    el("div", { class: "row head" },
      el("div", { class: "grow" }, el("h3", {}, cardLabel(c)),
        el("div", { class: "muted" }, d ? `${KIND_NAMES[kind] || ""} · ${S.catalog.areas.find((a) => a.id === d.area)?.name || t("No room")}` : SHAPES[c.card] || "")),
      el("button", { class: "undo danger", title: t("Delete card"), "aria-label": t("Delete card"), onclick: () => change((l) => { pageCards(l).splice(index, 1); S.sel = null; }) }, icon("mdi:delete-outline"))),
    field(t("Name on the panel"), el("input", { value: c.label || "", placeholder: d?.name || "",
      onchange: (e) => { const v = e.target.value.trim(); edit(() => { v ? c.label = v : delete c.label; }, true); } })),
    // A room's picture card shows its picture, never an icon.
    c.card === "room.card" ? null : cardIconField(c, offered, edit),
    lookScopeField(stored, index, everywhere),
    memberIconsField(stored, index, offered),
    kind === "room" && L().pages.some((p) => p.id === c.options?.page) ? roomPictureField(c.options.page) : null,
    section(t("Look"),
      variants.length > 1 ? optionRow(t("Shape"), null, chips(variants.map((v) => [v, SHAPES[v] || v]), c.card, (v) => edit(() => setCardType(c, v)))) : null,
      rows((key) => LOOK_OPTIONS.has(key))),
    section(t("Control"), got ? rows((key) => !LOOK_OPTIONS.has(key) && !ADVANCED_OPTIONS.has(key)) : el("p", { class: "muted" }, "…")),
    section(t("Size"), sizeFields(page, index)),
    section(t("Advanced"),
      rows((key) => ADVANCED_OPTIONS.has(key)),
      // Only a card that acts on its device has something to confirm, as on the panel.
      NO_ACTION.has(kind) ? null : asksItself ? el("p", { class: "muted" }, asksItself) : optionRow(t("Ask before acting"), null, chips([["", t("Automatic")], ["true", t("Yes")], ["false", t("No")]], c.confirm === undefined ? "" : String(c.confirm),
        (v) => edit(() => { v === "" ? delete c.confirm : c.confirm = v === "true"; }))),
      moveField(stored, kind)));
}

// Its size: those its shape offers, and any width and height when it is free.
function sizeFields(page, index) {
  const c = page.cards[index];
  const spec = R.cards[c.card] || { sizes: [] };
  const placed = pack(page.cards).placed;
  const pl = placed[index];
  const fits = (w, h) => roomFor(placed, pl, { ...pl, w, h });
  const resize = (size) => change((l) => { const cards = pageCards(l); const card = cards[index]; pinAll(cards, card); card.size = size; S.sel = cards.indexOf(card); });
  const seen = new Set();
  const presets = (spec.free_size ? R.sizes.filter((v) => sizeOk(spec, v)) : spec.sizes)
    .map((v) => [v, ...spanOf(v)]).filter(([, w, h]) => !seen.has(`${w}x${h}`) && seen.add(`${w}x${h}`));
  const box = (w, h) => el("span", { class: "szbox", style: { gridTemplateColumns: `repeat(${Math.min(w, 6)}, 5px)` } },
    Array.from({ length: Math.min(w, 6) * Math.min(h, 4) }, () => el("span")));
  const sizes = el("div", { class: "szs" }, presets.map(([v, w, h]) => {
    const on = w === pl.w && h === pl.h;
    const ok = on || fits(w, h);
    return el("button", { class: on ? "on" : "", disabled: !ok, title: ok ? "" : t("No room here: move the card or the cards beside it."),
      onclick: () => { if (!on) resize(spec.free_size ? `${w}x${h}` : v); } }, box(w, h), `⁦${w}×${h}⁩`);
  }));
  const stepper = (label, value, less, more) => el("div", { class: "stepper" }, el("span", {}, label),
    el("button", { class: "sm", disabled: !less, onclick: less, "aria-label": `${label} −` }, icon("mdi:minus")),
    el("b", {}, value),
    el("button", { class: "sm", disabled: !more, onclick: more, "aria-label": `${label} +` }, icon("mdi:plus")));
  const [mw, mh] = spanOf(spec.min_size || "1x1");
  return [sizes, spec.free_size ? el("div", { class: "row" },
    stepper(t("Width"), pl.w, pl.w > mw ? () => resize(`${pl.w - 1}x${pl.h}`) : null, fits(pl.w + 1, pl.h) ? () => resize(`${pl.w + 1}x${pl.h}`) : null),
    stepper(t("Height"), pl.h, pl.h > mh ? () => resize(`${pl.w}x${pl.h - 1}`) : null, fits(pl.w, pl.h + 1) ? () => resize(`${pl.w}x${pl.h + 1}`) : null)) : null];
}

// A device's card to another room, as on the panel: in its first free cell there.
function moveField(c, kind) {
  if (S.page === DASH || ["app", "widget", "room"].includes(kind) || L().pages.length < 2) return null;
  const sel = selectEl([["", t("— Choose —")], ...L().pages.map((p, i) => [String(i), p.title]).filter(([i]) => Number(i) !== S.page)], "");
  sel.onchange = () => {
    if (!sel.value) return;
    const to = Number(sel.value);
    change((l) => { const cs = pageCards(l); cs.splice(cs.indexOf(c), 1); delete c.pos; l.pages[to].cards.push(c); S.sel = null; });
  };
  return field(t("Move to another room"), sel);
}

// Under the panel: its grid, and the cards that do not fit its first screen.
function gridNote(page) {
  const own = Array.isArray(S.overview.panels.find((p) => p.id === S.view.pid)?.grid);
  const later = pack(page?.cards || []).placed.filter((p) => p.screen > 0).map((p) => cardLabel(p.card));
  return el("div", { class: "gridnote" },
    icon("mdi:grid"),
    el("span", {}, own ? t("Grid {0} × {1}, from this panel's screen.", COLS, ROWS)
      : t("Grid 12 × 8, a 10-inch panel's: this panel tells its own once its app is 0.88.0 or newer.")),
    later.length ? el("span", { class: "pill w", title: later.join(", ") }, t("{0} cards on screen 2 and after: {1}", later.length, later.slice(0, 4).join(", ") + (later.length > 4 ? "…" : ""))) : null);
}

// The free cells of a screen ([taken]: its grid, null when all free) as squares, as the panel's edit
// mode shows them (emptyPlates in PanelHome.kt), by the grid's 2x2 blocks: a block with all four
// free is one; in the others two free cells side by side are one 2x1, and a cell alone one 1x1.
function emptySquares(taken, fn) {
  // An odd count of columns or rows: the last block is one cell wide or high.
  const free = (c, r) => c < COLS && r < ROWS && (!taken || !taken[r][c]);
  for (let r = 0; r < ROWS; r += 2) for (let c = 0; c < COLS; c += 2) {
    if (free(c, r) && free(c + 1, r) && free(c, r + 1) && free(c + 1, r + 1)) { fn(c, r, 2, 2); continue; }
    for (const y of [r, r + 1]) {
      if (free(c, y) && free(c + 1, y)) fn(c, y, 2, 1);
      else for (const x of [c, c + 1]) if (free(x, y)) fn(x, y, 1, 1);
    }
  }
}

const squareStyle = (at) => ({ gridColumn: `${at.col + 1} / span ${at.w}`, gridRow: `${at.row + 1} / span ${at.h}` });
const squareClass = (at) => "cell empty" + (at.w * at.h < 4 ? " little" : "");

// An empty square ([at]: its screen, first cell and size in cells): + adds a card there, and a
// row of the palette can be dropped on it.
function emptyCell(at) {
  const node = el("div", {
    class: squareClass(at), title: t("Add a card"), style: squareStyle(at),
    onclick: () => addSheet(at),
    ondragover: (ev) => { if (paletteMake) { ev.preventDefault(); node.classList.add("over"); } },
    ondragleave: () => node.classList.remove("over"),
    ondrop: (ev) => {
      ev.preventDefault();
      if (!paletteMake) return;
      const make = paletteMake;
      paletteMake = null;
      addCards(make, at);
    },
  }, "+");
  return node;
}

// Where a new card of [size] put in the empty square [at] lands over it; null: no room there.
const newAt = (placed, size, at) => { const [w, h] = spanOf(size); return landing(placed, { screen: -1, w, h }, at.screen, at.col, at.row); };

// The size a new card takes there, by the panel's rule (GridPacking.sizeIn): in a whole 2x2
// square its smallest, as always; in a smaller one the square's own, where the card may be that
// small, else its least; its smallest when none lands over it (the first free spot then).
function newCardSize(type, placed, at) {
  const smallest = smallestSize(type);
  const sizes = [at.w >= 2 && at.h >= 2 ? smallest : null, `${at.w}x${at.h}`, R.cards[type].min_size || "1x1"];
  return sizes.find((v) => v && sizeOk(R.cards[type], v) && newAt(placed, v, at)) || smallest;
}

// ---------- the panel's app and its update (docs/distribution-plan.md, D4) ----------

const stateLine = (color, text) => el("div", { class: "row", style: { gap: "8px", marginTop: "8px" } }, el("span", { style: { color } }, "●"), el("span", {}, text));

// Whether the full lock can apply on [p] (docs/kiosk-plan.md, K3): known once the panel reported.
function ownerLine(p) {
  if (!p.app?.version_name) return null;
  return p.app.device_owner
    ? stateLine("var(--ok)", t("Android device owner: the full lock applies here"))
    : el("div", { class: "row", style: { justifyContent: "space-between", marginBottom: "8px" } },
      stateLine("var(--muted)", t("Not the Android device owner: the basic lock only")),
      el("button", { onclick: () => provisionSheet({ name: p.name, owner: true }) }, icon("mdi:usb-port"), " ", t("Make it the device owner over adb")));
}

// Whether the panel's boot logo could be ours (boot_check.py): the hub only reads its Android, over adb.
const bootBox = (p) => el("div", { class: "box" }, el("h3", {}, t("Boot logo")),
  el("p", { class: "muted" }, t("Your logo in Android's place as the panel starts. The hub checks first whether this panel allows it.")),
  el("button", { onclick: () => bootSheet(p) }, icon("mdi:magnify-scan"), " ", t("Check the panel")));

async function bootSheet(p) {
  const path = `api/panels/${enc(p.id)}/boot`;
  const [now, running] = await Promise.all([api(path), api(`${path}/logo`)]);
  if (running.ok && running.body.state === "running") return bootWork(p, running.body);
  const addr = el("input", { dir: "ltr", placeholder: "192.168.1.30", value: now.body?.address || "" });
  const result = el("div", { "aria-live": "polite" });
  const check = el("button", { class: "primary", onclick: async () => {
    check.disabled = true;
    result.replaceChildren(stateLine("var(--accent)", t("Reading… If the panel asks to allow debugging, tap Allow on it.")));
    const r = await post(path, { address: addr.value });
    check.disabled = false;
    result.replaceChildren(...(r.ok ? bootResult(p, r.body) : [stateLine("var(--danger)", r.body?.error || String(r.status))]));
    const other = p.model && r.body?.model && p.model !== r.body.model;
    const can = r.ok && r.body.build === "open" && !other;
    check.className = can ? "" : "primary";
    if (can) result.append(bootLogo(p, r.body, now.body.logo, addr.value));
  } }, t("Check the panel"));
  sheet(el("h3", {}, t("Boot logo of {0}", p.name)),
    el("p", { class: "muted" }, t("The hub reads the panel's Android over adb, and changes nothing. The panel must be on the hub's network. A panel with the full lock opens its adb by itself for this, and closes it after.")),
    field(t("Panel address"), addr), result,
    el("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px", gap: "8px" } }, el("button", { onclick: closeSheet }, t("Close")), check));
}

const loadPicture = (src) => new Promise((done, fail) => {
  const img = new Image();
  img.onload = () => done(img);
  img.onerror = () => fail(new Error("picture"));
  img.src = src;
});

// The logo to put there: Dar Panel's or the installer's own, drawn here for this panel's screen
// (boot_logo.py). Kept on the hub for the next panel.
function bootLogo(p, found, kept, address) {
  const MAX = 1024;
  const look = { ...kept };
  const [w, h] = found.screen || [1280, 800];
  const own = kept.picture;
  const msg = el("div", { class: "msg", "aria-live": "polite" });
  const preview = el("canvas", { width: w, height: h, role: "img", "aria-label": t("How it will look"),
    style: { width: `min(100%, ${Math.round(260 * w / h)}px)`, aspectRatio: `${w} / ${h}`, display: "block", margin: "10px auto", borderRadius: "10px", border: "1px solid var(--line)" } });
  let img = null;
  // The picture alone, turned, on its background: no larger than the screen.
  const drawn = () => {
    const side = look.turn % 180 !== 0;
    const [iw, ih] = side ? [img.naturalHeight, img.naturalWidth] : [img.naturalWidth, img.naturalHeight];
    const k = Math.min(w / iw, h / ih) * look.size / 100;
    const c = el("canvas", { width: Math.max(16, Math.round(iw * k)), height: Math.max(16, Math.round(ih * k)) });
    const g = c.getContext("2d");
    g.fillStyle = look.background;
    g.fillRect(0, 0, c.width, c.height);
    g.imageSmoothingQuality = "high";
    g.translate(c.width / 2, c.height / 2);
    g.rotate(look.turn * Math.PI / 180);
    const [dw, dh] = side ? [c.height, c.width] : [c.width, c.height];
    g.drawImage(img, -dw / 2, -dh / 2, dw, dh);
    return c;
  };
  const draw = () => {
    if (!img) return;
    const g = preview.getContext("2d"), c = drawn();
    g.fillStyle = look.background;
    g.fillRect(0, 0, w, h);
    g.drawImage(c, Math.round((w - c.width) / 2), Math.round((h - c.height) / 2));
  };
  const show = async () => {
    try { img = await loadPicture(look.picture || ASSETS + "boot-logo.png"); draw(); }
    catch { msg.className = "msg error"; msg.textContent = t("This picture could not be opened."); }
  };
  const file = el("input", { type: "file", accept: "image/png,image/jpeg,image/webp,image/svg+xml", hidden: true });
  file.onchange = async () => {
    const chosen = file.files[0];
    file.value = "";
    if (!chosen) return;
    const url = URL.createObjectURL(chosen);
    try {
      const i = await loadPicture(url);
      const k = Math.min(1, MAX / Math.max(i.naturalWidth, i.naturalHeight));
      const c = el("canvas", { width: Math.max(16, Math.round(i.naturalWidth * k)), height: Math.max(16, Math.round(i.naturalHeight * k)) });
      c.getContext("2d").drawImage(i, 0, 0, c.width, c.height);
      look.picture = c.toDataURL("image/png");
      msg.textContent = "";
      which.value = "own";
      await show();
    } catch { msg.className = "msg error"; msg.textContent = t("This picture could not be opened."); }
    finally { URL.revokeObjectURL(url); }
  };
  const which = el("select", { onchange: () => {
    if (which.value === "dar") { look.picture = null; show(); } else if (own) { look.picture = own; show(); } else { which.value = "dar"; file.click(); }
  } }, el("option", { value: "dar" }, t("Dar Panel's logo")), el("option", { value: "own" }, t("My own logo")));
  which.value = own ? "own" : "dar";
  const size = el("input", { type: "range", min: 10, max: 100, step: 5, value: look.size, style: { accentColor: "var(--accent)", padding: 0 }, oninput: () => { look.size = Number(size.value); draw(); } });
  const back = el("input", { type: "color", value: look.background, style: { width: "72px", height: "40px", padding: "4px" }, oninput: () => { look.background = back.value; draw(); } });
  const turn = el("select", { onchange: () => { look.turn = Number(turn.value); draw(); } },
    ...[0, 90, 180, 270].map((d) => el("option", { value: d }, d ? `${d}°` : t("Not turned"))));
  turn.value = look.turn;
  const go = async (body) => {
    const r = await post(`api/panels/${enc(p.id)}/boot/logo`, { address, ...body });
    if (r.ok) return bootWork(p, r.body);
    msg.className = "msg error"; msg.textContent = r.body?.error || String(r.status);
  };
  const put = el("button", { class: "primary", disabled: !!found.guarded, onclick: () => {
    if (!img || !confirm(t("The panel restarts once or twice, for a few minutes. Do not cut its power. If it does not start again, only its maker's firmware brings it back. Put the logo on \"{0}\"?", p.name))) return;
    go({ action: "put", drawn: drawn().toDataURL("image/png"), picture: look.picture, size: look.size, background: look.background, turn: look.turn });
  } }, found.ours ? t("Change the logo") : t("Put the logo on the panel"));
  const undo = found.ours ? el("button", { onclick: () => {
    if (confirm(t("The panel restarts, and its first logo is back. Go on with \"{0}\"?", p.name))) go({ action: "undo" });
  } }, icon("mdi:undo"), " ", t("Put the first logo back")) : null;
  show();
  return el("div", { style: { borderTop: "1px solid var(--line)", marginTop: "14px", paddingTop: "12px" } },
    el("h4", {}, t("The logo")), preview,
    field(t("Logo"), el("div", { class: "row", style: { gap: "8px" } }, which, el("button", { onclick: () => file.click() }, icon("mdi:upload"), " ", t("Choose a picture")), file)),
    field(t("Size"), size), field(t("Background"), back), field(t("Turned"), turn),
    el("p", { class: "muted" }, t("The maker's first picture, before Android's logo, stays as it is.")),
    el("div", { class: "row", style: { gap: "8px", flexWrap: "wrap" } }, put, undo), msg);
}

const BOOT_STEPS = [["connect", () => t("Connect to the panel")], ["read", () => t("Read the panel")], ["open", () => t("Open its files for writing")],
  ["write", () => t("Write")], ["restart", () => t("Restart the panel")], ["check", () => t("Check the result")]];
function bootWhy(s) {
  return {
    closed: t("The panel is there, but adb is closed on it."),
    unreachable: t("The hub does not reach this address. Is the panel on, and on the hub's network?"),
    timeout: t("The panel did not answer in time."),
    not_allowed: t("The panel did not allow this hub. Try again, tick \"Always allow\" on the panel, and tap Allow. The question stays on the panel from its app 0.115.2."),
    no_answer: t("The panel answered, but not as Android does."),
    other_panel: t("This address is another panel's: {0}.", s.detail || "-"),
    locked_build: t("It protects its files, so the hub cannot change the logo. The panel's maker can."),
    guarded: t("Its start-up is locked, or it does not say so: with changed files it might not start again. The hub stopped, and changed nothing."),
    no_root: t("The panel does not let adb change its files. Nothing was changed."),
    other_place: t("Its maker keeps the logo in a place the hub does not change. Nothing was changed."),
    nothing_there: t("The hub's logo is not on this panel."),
    not_writable: t("Android did not open its files for writing. The logo was not changed."),
    not_written: t("The logo did not fit, or was not written whole. The hub put back what was there."),
    not_back: t("The panel did not come back in five minutes. Look at it: if it is on, check it again here."),
    back_no_adb: t("The panel is up again, but its adb did not open. Look at its logo at the next start, or check again."),
    not_kept: t("After the restart the panel does not hold what was written."),
  }[s.code] || provisionWhy(s);
}

// The work on the panel, step by step. It goes on when the sheet is closed.
function bootWork(p, job) {
  const MARK = { done: ["mdi:check-circle", "var(--ok)"], failed: ["mdi:alert-circle", "var(--danger)"],
    running: ["mdi:progress-clock", "var(--accent)"], pending: ["mdi:circle-outline", "var(--muted)"] };
  const list = el("div", { "aria-live": "polite" });
  const warn = el("p", { class: "muted" }, t("Do not cut the panel's power until this ends."));
  const foot = el("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px", gap: "8px" } });
  const draw = (j) => {
    warn.hidden = j.state !== "running";
    list.replaceChildren(...BOOT_STEPS.map(([key, label]) => {
      const s = j.steps[key];
      return el("div", { class: "row", style: { gap: "8px", alignItems: "flex-start", marginTop: "8px", flexWrap: "nowrap" } },
        icon(MARK[s.state][0], { style: { color: MARK[s.state][1] } }),
        el("div", {}, label(), s.code ? el("div", { class: "muted" }, bootWhy(s)) : null));
    }), j.state === "done" ? el("p", {}, el("b", {}, j.action === "put" ? t("The logo is on the panel. It shows each time the panel starts.") : t("The panel's first logo is back."))) : "");
    foot.replaceChildren(el("button", { onclick: closeSheet }, j.state === "running" ? t("Hide (it goes on)") : t("Close")));
  };
  draw(job);
  sheet(el("h3", {}, t("Boot logo of {0}", p.name)), warn, list, foot);
  const timer = setInterval(async () => {
    if (!list.isConnected) return clearInterval(timer);
    const r = await api(`api/panels/${enc(p.id)}/boot/logo`);
    if (!r.ok) return clearInterval(timer);
    draw(r.body);
    if (r.body.state !== "running") clearInterval(timer);
  }, 1000);
}

// What the hub read, in plain words first, then what it rests on.
function bootResult(p, r) {
  const say = (color, title, text, ...more) => [stateLine(color, el("b", {}, title)), el("p", { class: "muted" }, text), ...more.filter(Boolean)];
  if (r.code) {
    const why = {
      closed: t("The panel is there, but adb is closed on it."),
      unreachable: t("The hub does not reach this address. Is the panel on, and on the hub's network?"),
      timeout: t("The panel did not answer in time."),
      not_allowed: t("The panel did not allow this hub. Try again, tick \"Always allow\" on the panel, and tap Allow. The question stays on the panel from its app 0.115.2."),
      no_answer: t("The panel answered, but not as Android does."),
    }[r.code] || provisionWhy(r);
    return say("var(--danger)", t("Could not read"), why,
      r.code === "closed" && p.app?.device_owner ? el("p", {}, t("The hub opens adb on this panel by itself, while the panel is connected to it. See that the panel is online, and check again.")) : null);
  }
  const rows = [
    [t("Model"), r.model], [t("Android"), r.android], [t("Firmware"), r.firmware], [t("Build type"), r.type],
    [t("Start-up lock"), r.guarded === null ? t("not said") : r.guarded ? t("locked") : t("open")],
    [t("Boot animation file"), r.files.join("\n") || t("not found")],
    ...(r.ours ? [[t("Logo now"), t("The hub's")]] : []),
  ];
  const facts = el("div", { class: "form" }, ...rows.flatMap(([k, v]) => [el("label", {}, k), el("bdi", { style: { whiteSpace: "pre-line", overflowWrap: "anywhere" } }, v || "-")]));
  const other = p.model && r.model && p.model !== r.model
    ? el("p", { style: { color: "var(--danger)" } }, t("This address is another panel's: {0}, not {1}.", r.model, p.model)) : null;
  if (r.build === "open") {
    return say("var(--ok)", t("This Android is open"), r.guarded
      ? t("Its files can be changed, but its start-up is locked. Unlocking it usually erases the panel.")
      : t("Its files can be changed, so our logo has a good chance. Only a real try will prove it."), other, el("details", {}, el("summary", {}, t("Details")), facts));
  }
  if (r.build === "locked") return say("var(--danger)", t("This Android is locked"), t("It protects its files, so the hub cannot change the logo. The panel's maker can."), other, facts);
  return say("var(--muted)", t("Could not tell"), t("The panel did not say which kind of Android it has."), other, facts);
}

// The panel app's file is not on the hub (fetch_app.py): what the hub does about it, and why it is
// not there if that is known. "" when the file is there. Every page that speaks of updates asks here.
function appMissing(app = S.overview.app) {
  if (!app || app.available) return "";
  const m = app.missing;
  if (!m) return t("This add-on came without the panel app.");
  if (m.state === "checking") return t("Checking the panel app's file on the hub…");
  if (m.state === "downloading") return t("The panel app {0} was not on the hub. The hub is downloading it now: {1}%.", app.version_name, m.percent);
  const why = {
    offline: t("no connection to GitHub, or it was cut"),
    not_found: t("the file is not on GitHub yet"),
    http: t("GitHub answered with error {0}", m.detail),
    wrong_file: t("the file that came is not the right one"),
    disk: t("it could not be saved on the hub: {0}", m.detail),
  }[m.reason] || t("an unexpected error; the add-on's log has it");
  // The time in the page's language, kept whole in a right-to-left line.
  const at = "\u2068" + new Date(m.next_at * 1000).toLocaleTimeString(LANG + "-u-nu-latn", { hour: "2-digit", minute: "2-digit" }) + "\u2069";
  return t("The panel app {0} was not downloaded to the hub: {1}. The hub tries again at {2}.", app.version_name, why, at);
}

function appBox(p) {
  const app = p.app || {};
  const carried = S.overview.app || {};
  const line = stateLine;
  let state;
  const u = app.update;
  if (u?.state === "failed") {
    const why = u.detail === "not_allowed" ? t("updates from the hub are not allowed on this panel. Turn them on in its settings, apps page.")
      : u.detail === "remote" ? t("the panel is connected from outside the local network.")
      : u.detail === "busy" ? t("the panel was busy (a call or an edit). Try again.")
      : (u.detail || "");
    state = line("var(--danger)", t("Not updated: {0}", why));
  } else if (u?.state === "downloading") state = line("var(--accent)", t("Downloading on the panel…"));
  else if (u?.state === "confirm") state = line("var(--accent)", t("Waiting for a tap on the panel to install"));
  else if (u?.state === "waiting") state = line("var(--accent)", t("Waiting for the panel to be free (a call or an edit)"));
  else if (u) state = line("var(--accent)", p.online ? t("Sent to the panel") : t("Sent when the panel connects"));
  else if (app.android_too_old) state = line("var(--danger)", t("This panel's Android is too old for the app this add-on carries: it needs Android 9 or later."));
  else if (appMissing()) state = line("var(--warn)", appMissing());
  else if (app.version_name && !app.needs_update) state = line("var(--ok)", t("Up to date ({0})", app.version_name));
  const version = app.version_name ? t("Version {0} on this panel", app.version_name) : t("Version not known yet: the panel says it when it connects.");
  return el("div", { class: "box", id: "appbox" }, el("h3", {}, t("Panel app")),
    el("div", { class: "row", style: { justifyContent: "space-between" } },
      el("div", {}, version, carried.version_name && !appMissing() ? el("div", { class: "muted" }, t("This add-on carries {0}", carried.version_name)) : null),
      app.needs_update && !appMissing() && (!u || u.state === "failed") ? el("button", { class: "primary", onclick: async () => {
        await post(`api/panels/${enc(p.id)}/update`);
        await refresh();
      } }, icon("mdi:update"), " ", t("Update")) : null),
    state);
}

// ---------- install on a new panel (docs/distribution-plan.md, D3) ----------

// The temporary local link the new panel's browser opens, for the app this add-on carries.
async function installSheet() {
  const r = await api("api/app");
  const st = r.body || {};
  if (!st.app?.available) return showInstall(st);
  if (st.link) return showInstall(st);
  const opened = await post("api/app/link");
  showInstall(opened.ok ? opened.body : st);
}

function showInstall(st) {
  const app = st.app || {};
  const end = (...buttons) => el("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px" } }, ...buttons);
  if (!app.available) {
    const said = el("p", { class: "muted" }, appMissing(app));
    // Followed while the window is open: the link comes by itself once the file is on the hub.
    const follow = async () => {
      if (!said.isConnected) return;
      const now = (await api("api/app")).body?.app;
      if (!said.isConnected) return;
      if (now?.available) return installSheet();
      if (now) said.textContent = appMissing(now);
      setTimeout(follow, 3000);
    };
    setTimeout(follow, 3000);
    return sheet(el("h3", {}, t("Install on a new panel")), said, end(el("button", { onclick: closeSheet }, t("Close"))));
  }
  const link = st.link;
  const left = el("div", { class: "muted" });
  let s = link?.seconds_left || 0;
  const tick = () => {
    // The sheet closed, or the link's time is up: the clock stops.
    if (!left.isConnected && s !== link?.seconds_left) return clearInterval(timer);
    if (s <= 0) { clearInterval(timer); left.textContent = t("The link is closed."); return; }
    left.textContent = t("Open for {0} more · this network only", `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`);
    s--;
  };
  const timer = setInterval(tick, 1000);
  tick();
  sheet(el("h3", {}, t("Install on a new panel")),
    el("div", { class: "muted" }, t("Dar Panel app {0} · {1} MB", app.version_name, Math.round((app.size || 0) / 1e6))),
    el("div", { class: "muted", style: { marginTop: "14px" } }, t("On the new panel, open the browser and type:")),
    el("div", { class: "install-link", dir: "ltr" }, link?.url || ""),
    left,
    el("ol", { class: "install-steps" },
      el("li", {}, t("Tap Download, then Install. Android asks once to allow the browser to install apps.")),
      el("li", {}, t("Open Dar Panel. It finds this hub by itself.")),
      el("li", {}, t("Its code shows here under \"Panels asking to pair\": Set up."))),
    end(
      el("button", { onclick: async () => { clearInterval(timer); await api("api/app/link", { method: "DELETE" }); closeSheet(); toast(t("The link is closed.")); } }, t("Close the link")),
      el("button", { onclick: () => { clearInterval(timer); closeSheet(); } }, t("Done"))));
}

// ---------- set up a panel over adb (docs/kiosk-plan.md, K4) ----------

const PROVISION_STEPS = [
  ["connect", () => t("Connect to the panel")],
  ["read", () => t("Read the panel")],
  ["install", () => t("Install the app")],
  ["grant", () => t("Permissions, and the app as Android's home")],
  ["owner", () => t("Android device owner")],
  ["compile", () => t("Compile for this device")],
  ["pair", () => t("Start and pair")],
];

// What a step's code means, for the installer (provision.py says the codes).
function provisionWhy(s) {
  const d = s.detail || "";
  return ({
    allow_on_panel: t("Tap Allow on the panel, to allow debugging from this hub."),
    unreachable: t("Not reached. Is adb on, on port 5555 or with wireless debugging? {0}", d),
    not_allowed: t("The panel did not allow this hub."),
    pair_refused: t("The pairing code was refused: {0}", d),
    no_adb: t("adb is not in this add-on."),
    timeout: t("The panel did not answer in time."),
    up_to_date: t("Installed already, this version or newer."),
    no_app: appMissing() || t("The panel app's file was not on the hub yet. It is there now: set up again."),
    android_too_old: t("The panel app needs Android 9 or later; this panel has Android {0}.", d),
    signed_differently: t("Another build of the app is installed, signed with another key. Removing it deletes its settings on the panel."),
    not_removed: t("The old app was not removed: {0}", d),
    install_failed: t("Not installed: {0}", d),
    partly: t("Done in part: {0}", d),
    not_asked: t("Not asked: the basic lock applies."),
    already: t("The device owner already."),
    accounts: t("Accounts on the panel ({0}): remove them in Android's settings, then set up again. The basic lock applies.", d),
    other_owner: t("Another app is the device owner. The basic lock applies."),
    users: t("The panel has more than one user. The basic lock applies."),
    no_feature: t("This panel's Android has no device owner. The basic lock applies."),
    refused: t("Android refused: {0}. The basic lock applies.", d),
    kept: t("Paired with a hub already: kept as it is."),
    no_answer: t("The app did not answer. Is it this add-on's version?"),
    not_paired: t("The panel did not pair in time."),
  })[s.code] ?? d;
}

// Device owner, in red: what Android needs, and what a factory reset would erase (docs/kiosk-plan.md, 4b).
const ownerWarning = () => el("div", { style: { display: "flex", color: "var(--danger)", fontWeight: "600", gap: "8px", alignItems: "flex-start", marginTop: "10px" } },
  icon("mdi:alert"), el("span", {}, t("Needs a panel with no account at all. If its accounts cannot be removed, a factory reset erases all of the panel's data.")));
// What adb without device owner cannot do, briefly.
const adbLimits = () => el("ul", { class: "muted small", style: { margin: "8px 0 0", paddingInlineStart: "18px" } },
  el("li", {}, t("Basic lock: the bars show with a swipe from the edge.")),
  el("li", {}, t("Each update asks for Confirm on the panel.")),
  el("li", {}, t("adb stays open on the network.")));

// Add a panel: the panels waiting to pair, then the ways to install, the simplest first; device
// owner last, for the advanced, in red (docs/kiosk-plan.md, 4b).
function addPanelSheet() {
  const o = S.overview;
  const go = (open) => () => { closeSheet(); open(); };
  const way = (title, tag, lines, button, red) => el("div", { class: "box addway" + (red ? " red" : ""), style: { margin: "10px 0 0", padding: "14px" } },
    el("div", { class: "row", style: { gap: "10px" } }, el("strong", {}, title), tag),
    lines,
    el("div", { style: { marginTop: "10px" } }, button));
  const waiting = o.pending.map((r) => el("div", { class: "box", style: { margin: "14px 0 0", padding: "12px 14px" } },
    el("div", { class: "row", style: { gap: "14px" } },
      el("div", { class: "grow" }, el("strong", {}, t("Waiting to pair: {0}", r.name)),
        el("div", { class: "muted small" }, r.code ? t("Check that its screen shows the same code.") : t("Waiting for the panel…"))),
      r.code ? el("div", { class: "bigcode", style: { fontSize: "26px", margin: "0" } }, r.code) : null,
      el("button", { class: "primary", disabled: !r.code, onclick: () => { closeSheet(); pairPanel(r); } }, t("Code matches")))));
  sheet(el("h3", {}, t("Add a panel")),
    el("div", { class: "muted small" }, t("Choose how the app reaches the panel. The panel is on the hub's network.")),
    ...waiting,
    el("h4", { class: "muted", style: { margin: "18px 0 0", fontSize: "13px" } }, t("Ways to install")),
    way(t("From the panel's browser"), el("span", { class: "pill ok" }, t("Simplest")),
      el("ul", { class: "muted small", style: { margin: "8px 0 0", paddingInlineStart: "18px" } },
        el("li", {}, t("Open the link on the panel, install the app, then check its code here.")),
        el("li", {}, t("Android asks for taps on the panel, for the permissions and the updates."))),
      el("button", { onclick: go(installSheet) }, icon("mdi:download"), " ", t("Open the link"))),
    way(t("Over adb"), null, adbLimits(),
      el("button", { onclick: go(() => provisionSheet({ owner: false })) }, icon("mdi:usb-port"), " ", t("Set up over adb"))),
    way(t("Over adb, as device owner"), el("span", { class: "pill b" }, t("Advanced")),
      el("div", {}, el("div", { class: "muted small", style: { marginTop: "8px" } }, t("The full lock: no bars and no other apps, silent updates, and adb closed after the setup.")), ownerWarning()),
      el("button", { class: "danger", onclick: go(() => provisionSheet({ owner: true })) }, icon("mdi:shield-lock"), " ", t("Set up as device owner")), true),
    el("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "16px" } }, el("button", { onclick: closeSheet }, t("Close"))));
}

async function provisionSheet(prefill = {}) {
  const st = (await api("api/provision")).body || {};
  const end = (...buttons) => el("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px", gap: "8px" } }, ...buttons);
  if (!st.available) {
    return sheet(el("h3", {}, t("Set up a panel over adb")), el("p", { class: "muted" }, t("adb is not in this add-on.")),
      end(el("button", { onclick: closeSheet }, t("Close"))));
  }
  const addr = el("input", { dir: "ltr", placeholder: "192.168.1.30" });
  const pairAddr = el("input", { dir: "ltr", placeholder: "192.168.1.30:37123" });
  const pairCode = el("input", { dir: "ltr", inputmode: "numeric", maxlength: 6, placeholder: "123456" });
  // The way chosen in Add a panel: device owner (the full lock), or not (the basic lock).
  const owner = { checked: prefill.owner !== false };
  const found = el("div", { class: "row", style: { flexWrap: "wrap", gap: "6px" } });
  const error = el("div", { style: { color: "var(--danger)", marginTop: "8px" } });
  const search = el("button", { onclick: async () => {
    search.disabled = true;
    found.replaceChildren(el("span", { class: "muted" }, t("Searching…")));
    const r = await post("api/provision/scan");
    search.disabled = false;
    const list = r.body?.found || [];
    found.replaceChildren(...(list.length ? list.map((a) => el("button", { dir: "ltr", onclick: () => { addr.value = a; } }, a))
      : [el("span", { class: "muted" }, t("No panel with adb open on port 5555 on this network."))]));
  } }, icon("mdi:magnify"), " ", t("Search"));
  const go = async (replace = false) => {
    const body = { address: addr.value, owner: owner.checked, replace, name: prefill.name || "" };
    if (pairCode.value.trim()) Object.assign(body, { pair_address: pairAddr.value, pair_code: pairCode.value.trim() });
    const r = await post("api/provision", body);
    if (!r.ok) { error.textContent = r.body?.error || String(r.status); return; }
    provisionProgress(r.body, () => go(true));
  };
  sheet(el("h3", {}, owner.checked ? t("Over adb, as device owner") : t("Over adb")),
    el("p", { class: "muted" }, owner.checked
      ? t("The hub installs the app, makes it Android's device owner, and pairs it, with no touch on the panel.")
      : t("The hub installs the app, gives it its permissions, and pairs it, with no touch on the panel.")),
    owner.checked ? ownerWarning() : adbLimits(),
    el("ol", { class: "install-steps" },
      owner.checked ? el("li", {}, t("Remove every account from the panel (Android's settings, Accounts).")) : null,
      el("li", {}, t("Turn adb on, on the panel: network adb on port 5555, or Wireless debugging on Android 11 and later."))),
    field(t("Panel address"), el("div", { class: "row", style: { gap: "6px" } }, addr, search)),
    found,
    el("details", { style: { marginTop: "10px" } }, el("summary", {}, t("Wireless debugging (Android 11 and later): pair with a code")),
      el("p", { class: "muted" }, t("On the panel: Wireless debugging, then Pair device with pairing code. Type the address and port shown with the code here, and the address on the Wireless debugging page above.")),
      field(t("Pairing address and port"), pairAddr), field(t("Pairing code"), pairCode)),
    error,
    end(el("button", { onclick: closeSheet }, t("Cancel")), el("button", { class: "primary", onclick: () => go() }, t("Set up"))));
}

// The setup's steps as they go; [again]: the same setup, removing an app signed with another key.
function provisionProgress(job, again) {
  const list = el("div", {});
  const foot = el("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "14px", gap: "8px" } });
  const MARK = { done: ["mdi:check-circle", "var(--ok)"], skipped: ["mdi:minus-circle-outline", "var(--muted)"],
    failed: ["mdi:alert-circle", "var(--danger)"], running: ["mdi:progress-clock", "var(--accent)"], pending: ["mdi:circle-outline", "var(--muted)"] };
  const draw = (j) => {
    list.replaceChildren(...PROVISION_STEPS.map(([key, label]) => {
      const s = j.steps[key] || { state: "pending" };
      const why = s.code || s.detail ? provisionWhy(s) : "";
      return el("div", { class: "row", style: { gap: "8px", alignItems: "flex-start", marginTop: "8px" } },
        icon(MARK[s.state][0], { style: { color: MARK[s.state][1] } }),
        el("div", {}, label(), why ? el("div", { class: "muted" }, why) : null));
    }));
    foot.replaceChildren();
    if (j.state === "running") return foot.append(el("button", { onclick: closeSheet }, t("Hide (it goes on)")));
    if (j.steps.install?.code === "signed_differently") {
      foot.append(el("button", { class: "danger", onclick: () => {
        if (confirm(t("Remove the installed app and its settings from the panel, then install this add-on's?"))) again();
      } }, t("Remove and install")));
    }
    if (j.panel_id) {
      foot.append(el("button", { class: "primary", onclick: async () => {
        closeSheet(); await refresh(); wizard({ panel_id: j.panel_id, name: j.name }, 2);
      } }, t("Next: name and rooms")));
    }
    foot.append(el("button", { onclick: () => { closeSheet(); refresh(); } }, t("Close")));
  };
  draw(job);
  sheet(el("h3", {}, t("Setting up {0}", job.address)), list, foot);
  const timer = setInterval(async () => {
    if (!list.isConnected) return clearInterval(timer);
    const r = await api(`api/provision/${enc(job.id)}`);
    if (!r.ok) return clearInterval(timer);
    draw(r.body);
    if (r.body.state !== "running") clearInterval(timer);
  }, 1000);
}

// ---------- sheets ----------

function sheet(...content) {
  const veil = $("veil");
  veil.className = "veil";
  veil.replaceChildren(el("div", { class: "sheet", onclick: (ev) => ev.stopPropagation() }, ...content));
  veil.hidden = false;
  veil.onclick = closeSheet;
}
// A sheet at the side of the page, for what is edited on the panel's preview.
function drawer(...content) {
  sheet(...content);
  $("veil").className = "veil drawer";
}
function closeSheet() { $("veil").hidden = true; $("veil").replaceChildren(); }
function field(label, input) { return el("div", { class: "field" }, el("label", {}, label), input); }
// On or off, as the panel's switch.
function toggle(on, onChange) {
  return el("button", { class: "switch" + (on ? " on" : ""), role: "switch", "aria-checked": String(on), onclick: () => onChange(!on) });
}
// A setting as a row, as on the panel: its name (and a note) on one side, its control on the other.
function optionRow(label, note, control) {
  return el("div", { class: "optrow" }, el("div", { class: "lbl" }, label, note ? el("div", { class: "note" }, note) : null), control);
}
function valueChip(v, on, disabled, onClick) {
  const [name, ic] = OPTION_VALUES[v] || [v];
  return el("span", { class: "chip" + (on ? " on" : "") + (disabled ? " off" : ""), onclick: () => { if (!disabled) onClick(); } }, ic ? icon(ic) : null, name);
}
function chips(options, value, onPick) {
  return el("div", { class: "chips" }, options.map(([v, label, disabled]) =>
    el("span", { class: "chip" + (v === value ? " on" : "") + (disabled ? " off" : ""), onclick: () => { if (!disabled) onPick(v); } }, label)));
}
// An icon: shown, with its name, and chosen in the icon picker. [placeholder]: the one shown
// when none is set; [onCommit] gets "mdi:name", or "" for that default.
function iconInput(value, placeholder, onCommit) {
  const shown = value && validIcon(value) ? value : placeholder;
  return el("div", { class: "row", style: { flexWrap: "nowrap" } },
    icon(shown, { class: "icon-preview" }),
    el("span", { class: "muted", dir: "ltr", style: { fontSize: "13px" } }, shown),
    el("span", { class: "spacer" }),
    el("button", { type: "button", onclick: () => iconPicker(value, onCommit) }, t("Choose icon")),
    value ? el("button", { type: "button", title: t("Back to the default icon"), onclick: () => onCommit("") }, t("Default")) : null);
}

// A word as it is searched, as the panel does (ui/IconSearch.kt): no accents, one form of each Arabic letter.
const plainWord = (text) => text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f\u0640\u064b-\u0655]/g, "")
  .replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي");
const wordForms = (w) => { const m = /^(?:وال|بال|لل|ال|و)(.{2,})$/.exec(w); return m ? [w, m[1]] : [w]; };
const wordsOf = (text) => plainWord(text).split(/[\s\-_:،,()]+/).filter(Boolean);
// Whether what is typed finds these words: each word of it starts one of them.
const finds = (typed, words) => wordsOf(typed).every((w) => wordForms(w).some((f) => words.some((x) => x.startsWith(f))));
// The icons a search finds: by their English name, or a word of the page's languages for it.
function searchIcons(typed, names) {
  const parts = wordsOf(typed.trim().replace(/^mdi:/, "")).map((w) => [w, ...wordForms(w).flatMap((f) =>
    Object.entries(ICONS?.words || {}).filter(([k]) => f.startsWith(plainWord(k)) || (f.length > 1 && plainWord(k).startsWith(f))).flatMap(([, v]) => v.split(" ")))]);
  return names.filter((n) => parts.every((any) => any.some((x) => n.includes(x))));
}

// A picker over the page or a sheet: a search and categories over a grid. [find] gives what a
// search shows, [tile] a choice's button; categories are [key, name, has(item)].
// [other]: another list to go to instead, [name, icon, open()].
function pickerLayer(title, hint, categories, find, tile, start = "", other = null) {
  let category = start;
  const grid = el("div", { class: "icongrid" });
  const bar = el("div", { class: "chips pickcats" });
  const search = el("input", { placeholder: hint, oninput: () => { category = ""; fill(); } });
  const close = () => layer.remove();
  const fill = () => {
    const found = find(search.value);
    const of = (key) => key ? found.filter(categories.find(([k]) => k === key)[2]) : found;
    bar.replaceChildren(...[["", t("All")], ...categories].map(([key, name]) =>
      el("span", { class: "chip" + (key === category ? " on" : ""), onclick: () => { category = key; fill(); } }, name, el("small", {}, String(of(key).length)))));
    const shown = of(category);
    grid.replaceChildren(...(shown.length ? shown.map((x) => tile(x, close)) : [el("p", { class: "muted" }, t("No icon found."))]));
  };
  const layer = el("div", { class: "iconlayer", onclick: (e) => { if (e.target === layer) close(); },
    onkeydown: (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } } },
    el("div", { class: "iconbox" },
      el("div", { class: "row pickbar" }, el("h3", { style: { margin: 0 } }, title), el("span", { class: "spacer" }),
        other ? el("button", { type: "button", onclick: () => { close(); other[2](); } }, icon(other[1]), other[0]) : null,
        el("button", { type: "button", onclick: close }, t("Cancel"))),
      search, bar, grid));
  fill();
  document.body.append(layer);
  search.focus();
}

// What is run: the scenes' own pictures come first.
const RUN_KINDS = ["scene", "script", "button"];
// The 3D pictures a card of this kind may take ([keys], the hub's to say; null: all), its own kind's
// first, as on the panel (PictureList in ui/DevicePictures.kt).
function picturePicker(kind, keys, current, onPick, start = "", other = null) {
  const light = kind === "light";
  const devices = Object.entries(DEVICES.devices), fittings = FIXTURES.renders.order.map((k) => [k, FIXTURES.renders.pictures[k]]);
  const list = light ? [...fittings, ...devices]
    : [...(RUN_KINDS.includes(kind) ? [...devices].sort(([, a], [, b]) => (b.cat === "sc") - (a.cat === "sc")) : devices), ...fittings];
  const items = Object.fromEntries(list.filter(([k]) => !keys || keys.includes(k)));
  const all = Object.keys(items);
  const words = Object.fromEntries(all.map((k) => [k, wordsOf([...Object.values(items[k].names), items[k].words || "", k].join(" ")).flatMap(wordForms)]));
  // The outdoors is a category of both.
  const names = { ...DEVICES.categories, ...FIXTURES.renders.categories };
  const categories = [...new Set(all.map((k) => items[k].cat))].map((c) => [c, named(names[c]), (k) => items[k].cat === c]);
  pickerLayer(t("3D icons"), light ? t("Search: tree, chandelier, magnetic…") : t("Search: curtain, lock, fridge…"), categories,
    (q) => all.filter((k) => finds(q, words[k])),
    (k, close) => el("button", { type: "button", class: "pic" + (k === current ? " on" : ""), title: named(items[k].names), onclick: () => { close(); onPick(k); } },
      anyPicture(k, "72px"), el("span", {}, named(items[k].names))),
    items[current]?.cat === start || !items[current] ? start : "", other);
}
// Where the 3D pictures open for a card, while the one it shows is there, as on the panel (PICTURE_CATEGORY in ui/CardSettings.kt).
const PICTURE_CATEGORY = { media: "me", custom: "ga" };

// Under a card's icon: whether the one chosen shows on every card of the device or on this one alone;
// a group's is its own.
function lookScopeField(stored, index, everywhere) {
  const kind = kindOfCard(stored.card), id = lookDevice(stored);
  if (APART.includes(kind)) return null;
  if (kind === "custom") return el("div", { class: "note" }, t("This card's icon only: its devices keep theirs"));
  if (!id) return stored.entities.length > 1 ? el("div", { class: "note" }, t("The group's icon only: its devices keep theirs")) : null;
  const pick = (all) => {
    if (all === everywhere) return;
    const own = lookOf(stored);
    // What this card has becomes the device's.
    if (all && own) change((l) => { setDeviceLook(id, own); pageCards(l)[index] = withLook(stored, null); });
    lookScope = { of: scopeKey(stored), all };
    render();
  };
  return el("div", { class: "lookscope" },
    chips([[true, t("Everywhere")], [false, t("This card only")]], everywhere, pick),
    el("div", { class: "note" }, everywhere ? t("The device has this icon in its room, on my dashboard, in its groups and on every panel")
      : t("This icon is this card's alone; elsewhere the device keeps its own")));
}

// A group's devices, each with its icon: a touch on one shows what it can be changed to, everywhere.
let memberOpen = "";
// A group of a whole home would push the card's other settings far down: this many first, and the rest at a touch.
const MEMBERS_LISTED = 12;
let membersAll = "";
function memberIconsField(stored, index, offered) {
  const kind = kindOfCard(stored.card);
  const ids = APART.includes(kind) ? null : membersOf(stored)?.filter((id) => R.cards[R.kinds[kindOf(id)]?.default]?.options?.[pictureOptions(kindOf(id))[0]]);
  if (!ids?.length) return null;
  const listed = ids.length > MEMBERS_LISTED && membersAll !== scopeKey(stored) ? ids.slice(0, MEMBERS_LISTED) : ids;
  return field(t("The devices' icons"), el("div", { class: "speakers" },
    el("div", { class: "note" }, t("Tap a device to change its icon everywhere")),
    listed.map((id) => {
      const one = clone(memberOf(stored, id)), key = `${scopeKey(stored)} ${id}`, open = memberOpen === key;
      const options = R.cards[one.card].options;
      const mine = kindOf(id) === kind ? offered : {};
      const edit = (fn) => change((l) => {
        fn();
        setDeviceLook(id, lookOf(one));
        // One kept on the card by an older panel app would hide it.
        const { [id]: old, ...rest } = stored.options?.speaker_pictures || {};
        if (old) {
          const { speaker_pictures: _all, ...others } = stored.options;
          pageCards(l)[index] = { ...stored, options: Object.keys(rest).length ? { ...others, speaker_pictures: rest } : others };
        }
      });
      return el("div", {},
        el("div", { class: "speaker" }, el("button", { type: "button", "aria-expanded": String(open), onclick: () => { memberOpen = open ? "" : key; render(); } },
          el("span", { class: "mpic" }, cardGlyph(one, { style: { fontSize: "17px" } })),
          el("span", { class: "grow" }, el("span", {}, device(id).name), el("small", { class: "muted" }, lookCaption(one))),
          icon(open ? "mdi:chevron-up" : "mdi:pencil-outline"))),
        open ? iconChoices(one, { ...options, ...mine }, edit) : null);
    }),
    listed.length < ids.length ? el("button", { type: "button", class: "chip", onclick: () => { membersAll = scopeKey(stored); render(); } }, t("Show all {0} devices", ids.length)) : null));
}

// A card's icon: its picture large with its name, and what it can be changed to: a 3D picture,
// a cover's own drawing, or an icon of Home Assistant's.
const ICON_CATEGORY = { light: "light", cover: "cover", climate: "climate", fan: "climate", media: "media", lock: "security", switch: "power", custom: "cover" };
// The picture a card shows, by its key; null for an icon or a drawing.
function shownPicture(c) {
  const fitting = fixtureOf(c);
  return deviceOf(c) || (fitting && (FIXTURES.renders.pictures[fitting] || DEVICES?.devices[fitting] ? fitting : FIXTURES.renders.shows[fitting])) || null;
}
const isDrawn = (c) => kindOfCard(c.card) === "cover" && !c.icon && !shownPicture(c);
function lookCaption(c) {
  const shown = shownPicture(c);
  if (!shown && !c.icon && ["scene", "script"].includes(kindOfCard(c.card)) && scenePicture(cardIcon(c), "1em")) return t("3D");
  return shown ? `${t("3D")} · ${pictureName(shown)}` : isDrawn(c) ? t("Current drawing") : `Home Assistant · ${cardIcon(c).replace("mdi:", "")}`;
}
function iconChoices(c, offered, edit) {
  const kind = kindOfCard(c.card);
  const may = pictureOptions(kind).flatMap((key) => offered[key]?.values || []);
  // The card with this look in place of its own.
  const wear = (look) => edit(() => { const { icon: _icon, options: _options, ...kept } = c, next = withLook(c, look); for (const k of Object.keys(c)) if (!(k in kept)) delete c[k]; Object.assign(c, next); });
  const shown = shownPicture(c), drawn = isDrawn(c);
  const pictures = () => picturePicker(kind, may, shown, (picture) => wear({ picture }), PICTURE_CATEGORY[kind]);
  return el("div", { class: "chips" },
    may.length ? el("span", { class: "chip" + (shown ? " on" : ""), onclick: pictures }, icon("mdi:cube-outline"), t("3D")) : null,
    // Drawn as what it was said to be; a picture of anything else has no drawing.
    offered.cover_look ? el("span", { class: "chip" + (drawn ? " on" : ""), onclick: () => wear({ picture: c.options?.cover_type, drawn: true }) },
      icon("mdi:shape-outline"), t("Current drawing")) : null,
    el("span", { class: "chip" + (c.icon ? " on" : ""), onclick: () => iconPicker(c.icon, (v) => edit(() => { c.icon = v; }), ICON_CATEGORY[kind]) },
      icon("mdi:home-assistant"), t("Home Assistant icons")),
    lookOf(c) ? el("span", { class: "chip", onclick: () => wear(null) }, icon("mdi:restore"), t("Default")) : null);
}
function cardIconField(c, offered, edit) {
  return el("div", { class: "cardicon" },
    el("div", { class: "big" }, cardGlyph(c, { style: { fontSize: "46px" } })),
    el("div", { class: "grow" }, el("div", { class: "muted" }, lookCaption(c)), iconChoices(c, offered, edit)));
}

// The icon picker: the icons a home needs by category (schema/icons.json, as on the panel), a
// search over every icon in the page's languages.
function iconPicker(current, onPick, start, other = null) {
  const common = [...new Set((ICONS?.categories || []).flatMap((c) => c.icons))].filter((n) => CODEPOINTS[n] !== undefined);
  const all = Object.keys(CODEPOINTS).sort();
  pickerLayer(t("Home Assistant icons"), t("Search: fan, curtain, lamp…"), (ICONS?.categories || []).map((c) => [c.key, named(c.names), (n) => c.icons.includes(n)]),
    (q) => q.trim() ? [...new Set([...searchIcons(q, common), ...searchIcons(q, all)])].slice(0, 400) : common,
    (n, close) => el("button", { type: "button", class: "mdi:" + n === current ? "on" : "", title: n,
      onclick: () => { close(); onPick("mdi:" + n); } }, icon("mdi:" + n), el("span", {}, n)), current ? "" : start, other);
}

// A free size: width and height in cells, each up to the grid's.
// Width and height in cells, any up to the grid, none below the card's minimum ([min], e.g. "2x1").
function freeSizeFields(size, set, min = "1x1") {
  const [w, h] = spanOf(size);
  const [mw, mh] = spanOf(min);
  const n = (count, least) => Array.from({ length: count }, (_, i) => [String(i + 1), String(i + 1), i + 1 < least]);
  return el("div", {},
    field(t("Width"), chips(n(COLS, mw), String(w), (v) => set(`${v}x${h}`))),
    field(t("Height"), chips(n(ROWS, mh), String(h), (v) => set(`${w}x${v}`))));
}

const DOOR_TYPES = ["garage_door", "door", "opening", "window"];
// One option the hub offers, drawn by its type; a value equal to its default is left out of the layout.
function optionField(c, key, opt, offered, edit) {
  const value = c.options?.[key];
  const set = (v, typed) => edit(() => {
    if (v === undefined) { if (c.options) delete c.options[key]; if (c.options && !Object.keys(c.options).length) delete c.options; }
    else c.options = { ...(c.options || {}), [key]: v };
  }, typed);
  const label = OPTION_NAMES[key] || key;
  const note = OPTION_NOTES[key];
  // On or off, the default shown; the default is left out of the layout.
  if (opt.type === "bool") return optionRow(label, note, toggle(value ?? opt.default ?? false, (on) => set(on === opt.default ? undefined : on)));
  // Some of the values (all those the device can use when none is set: left out of the layout).
  if (opt.type === "set") {
    const fit = offered[key].values;
    const now = value ?? fit;
    return optionRow(label, note, el("div", { class: "chips" }, fit.map((v) => valueChip(v, now.includes(v), false, () => {
      const next = fit.filter((x) => (x === v ? !now.includes(v) : now.includes(x)));
      set(next.length === fit.length ? undefined : next);
    }))));
  }
  // The device's own values (an AC's modes): all of them when none is stored, never none.
  if (opt.type === "list") {
    const fit = offered[key].values;
    const kept = (value || []).filter((v) => fit.includes(v));
    const now = kept.length ? kept : fit;
    return optionRow(label, note, el("div", { class: "chips" }, fit.map((v) => el("span", { class: "chip" + (now.includes(v) ? " on" : ""), onclick: () => {
      const next = fit.filter((x) => (x === v ? !now.includes(v) : now.includes(x)));
      if (next.length) set(next.length === fit.length ? undefined : next);
    } }, HA_WORDS[v] || v))));
  }
  // With an icon of Home Assistant's, neither look: choosing one takes the icon off.
  if (key === "cover_look") {
    const now = c.icon ? null : value ?? opt.default;
    return optionRow(label, note, el("div", { class: "chips" }, offered[key].values.map((v) => valueChip(v, v === now, false, () => {
      delete c.icon;
      // Drawn as what it is said to be: any other picture chosen goes.
      if (v !== opt.default && c.options) delete c.options.picture;
      set(v === opt.default ? undefined : v);
    }))));
  }
  // One of the values; drawn from a set ("of"): only those chosen there.
  if (opt.type === "enum" && opt.of) {
    const { values: fit, enabled: among } = offered[key];
    const now = value ?? opt.default;
    return optionRow(label, note, el("div", { class: "chips" }, fit.map((v) =>
      valueChip(v, v === now, !among.includes(v), () => set(v === opt.default ? undefined : v)))));
  }
  // The values the hub offers (a retired one is left out), the stored one kept in the list.
  if (opt.type === "enum") {
    const fit = offered[key].values || opt.values;
    const shown = value && !fit.includes(value) ? [...fit, value] : fit;
    const labelOf = (v) => key === "cover_type" ? pictureName(v) : (OPTION_VALUES[v] || [v])[0];
    // What a cover is takes the place of any other picture chosen for it.
    const other = key === "cover_type" && c.options?.picture;
    return field(label, chips([["", opt.default ? t("Default") : t("Automatic")], ...shown.map((v) => [v, labelOf(v)])], other ? null : value ?? "", (v) => { if (other) delete c.options.picture; set(!v || v === opt.default ? undefined : v); }));
  }
  if (opt.type === "int") return field(label, el("input", { type: "number", min: opt.min, max: opt.max, value: value ?? "", placeholder: opt.default ?? "",
    onchange: (e) => set(e.target.value === "" ? undefined : Number(e.target.value), true) }));
  if (opt.type === "entity") {
    // Doors' sensors before any other for a door's state: which one it is, the installer knows.
    const doors = (e) => key === "state_entity" && !DOOR_TYPES.includes(device(e.entity_id).type);
    const s = el("select", { onchange: (e) => set(e.target.value || undefined) },
      el("option", { value: "" }, t("— None —")),
      S.catalog.entities.filter((e) => opt.domains.includes(domainOf(e.entity_id))).sort((x, y) => doors(x) - doors(y)).map((e) =>
        el("option", { value: e.entity_id, selected: e.entity_id === value }, device(e.entity_id).name)));
    return field(label, note ? el("div", {}, s, el("div", { class: "note" }, note)) : s);
  }
  return field(label, el("input", { value: value ?? "", dir: "ltr", onchange: (e) => set(e.target.value.trim() || undefined, true) }));
}

// ---------- adding a card: one window, a list per kind (rooms, devices, apps, widgets) ----------

const ADD_TABS = [
  ["rooms", t("Rooms"), "mdi:floor-plan"],
  ["devices", t("Devices"), "mdi:lightbulb-group-outline"],
  ["apps", t("Apps"), "mdi:apps"],
  ["widgets", t("Widgets"), "mdi:widgets-outline"],
];
ADD_TABS.splice(2, 0, ["roomcards", t("Room cards"), "mdi:image-multiple-outline"]);
ADD_TABS.push(["custom", t("Custom cards"), "mdi:puzzle-outline"]);
// The templates of custom cards (docs/custom-cards-plan.md): their devices are chosen in their settings.
const TEMPLATES = [["custom.garage", "mdi:garage", t("Relays or buttons, with a sensor or without")]];
// The window remembers where it was between openings.
const addState = { tab: "rooms", room: null, kind: "", area: "", control: true, wkind: "" };

// An allowed app's name: as set in the add-on, else as the panel reported it.
function appName(pkg) {
  const cfg = S.configs[S.view.pid];
  return (cfg?.effective.apps || []).find((a) => a.package === pkg)?.label
    || (cfg?.installed_apps || []).find((a) => a.package === pkg)?.label || pkg;
}

// New cards made by [make] in the empty square [at], the next ones in the first free spots after
// it; without one, in the first free spots. One card added is selected: its settings show beside.
function addCards(make, at) {
  let elsewhere = false;
  change((l) => {
    const cards = pageCards(l);
    const made = [].concat(make(l, cards));
    if (at) pinAll(cards);
    made.forEach((m, i) => {
      // A custom card at the size that shows its buttons, where that fits.
      const own = kindOfCard(m.card) === "custom" && m.size;
      m.size = own || smallestSize(m.card);
      if (at) {
        const placed = pack(cards).placed;
        if (i === 0) {
          if (!own || !newAt(placed, own, at)) m.size = newCardSize(m.card, placed, at);
          m.pos = newAt(placed, m.size, at);
          if (!m.pos) { delete m.pos; elsewhere = true; }
        } else m.pos = nextFree(placed, m.size, at);
      }
      cards.push(m);
    });
    if (at) pinAll(cards);
    S.sel = made.length === 1 ? cards.indexOf(made[0]) : null;
  });
  if (elsewhere) toast(t("No room there: added in the first free place."));
}
// The first free spot for [size] from the square [at] on, in reading order, then on the next screens.
function nextFree(placed, size, at) {
  const [w, h] = spanOf(size);
  for (let screen = at.screen, i = at.row * COLS + at.col; ; screen++, i = 0)
    for (; i < COLS * ROWS; i++) {
      const pos = { screen, col: i % COLS, row: Math.floor(i / COLS) };
      if (roomFor(placed, null, { ...pos, w, h })) return pos;
    }
}

// What is being dragged from the side palette: how to make its card(s), else null.
let paletteMake = null;

// + in an empty square: the add lists in a window; a pick goes there, its settings beside the panel.
function addSheet(at) {
  const browser = addBrowser({ pick: (make) => { closeSheet(); addCards(make, at); showSettings(); } });
  sheet(el("div", { class: "addwin" },
    el("div", { class: "addtop" }, el("h3", {}, t("Add a card")), browser.search),
    browser.main,
    el("div", { class: "actions" }, el("span", { class: "spacer" }), el("button", { onclick: closeSheet }, t("Close")))));
  $("veil").firstChild.classList.add("wide");
  browser.search.focus();
}

// Beside the panel: the same lists, each row dragged onto an empty cell (or tapped: the
// first free one). One added shows its settings in the same place.
function addPalette() {
  const browser = addBrowser({ docked: true, pick: (make) => addCards(make) });
  return el("aside", { class: "palette addwin" },
    el("div", { class: "addtop" }, sideTabs(false), browser.search),
    browser.main,
    el("p", { class: "muted small" }, t("Drag onto an empty cell, or tap to add in the first free one.")));
}

// The add lists (rooms, devices, room cards, apps, widgets) with their search and filters.
function addBrowser({ pick, docked = false }) {
  const page = curPage(L());
  const cfg = S.configs[S.view.pid];
  if (!cfg) loadConfig(S.view.pid).then(() => draw());
  const areaName = Object.fromEntries(S.catalog.areas.map((a) => [a.id, a.name]));
  // Another page opened: its own room first.
  if (addState.page !== page.id || !areaName[addState.room]) addState.room = areaName[page.id] ? page.id : addState.room || S.catalog.areas[0]?.id || "";
  addState.page = page.id;
  // Docked, the search outlives the page being drawn again after each change.
  const search = el("input", { placeholder: "", value: docked ? addState.q || "" : "", oninput: () => { if (docked) addState.q = search.value; fillList(); } });
  const nav = el("ul", { class: "addnav" });
  const filters = el("div", { class: "addfilters" });
  const body = el("div", { class: "addbody", "data-scroll": docked ? "palette" : null });

  const add = (make) => pick(make);
  // A row that adds a card: tapped, or dragged from the palette onto a cell.
  const drag = (make) => docked ? {
    draggable: "true",
    ondragstart: (ev) => { paletteMake = make; ev.dataTransfer.effectAllowed = "copy"; ev.dataTransfer.setData("text/plain", "new"); },
    ondragend: () => { paletteMake = null; },
  } : {};
  const entityCard = (e) => (l, cards) => newCard(l, e.entity_id, cards);
  const onPage = () => new Set(page.cards.flatMap((c) => c.entities));
  const q = () => search.value.trim().toLowerCase();
  const hits = (...texts) => !q() || texts.some((t) => (t || "").toLowerCase().includes(q()));

  const row_ = (iconName, name, note, make, off) => el("li", { class: off ? "off" : "", onclick: off || !make ? null : () => add(make), ...(off || !make ? {} : drag(make)) },
    icon(iconName), el("span", { class: "grow" }, name), el("span", { class: "muted" }, note || ""));
  const listOf = (items, empty) => items.length ? el("ul", { class: "picklist" }, items) : el("p", { class: "muted" }, q() ? t("No results.") : empty);
  const entityRow = (e, note) => row_(cardIcon({ card: R.kinds[kindOf(e.entity_id)].default, entities: [e.entity_id] }),
    device(e.entity_id).name, note, entityCard(e));
  const kinds = (list) => {
    const n = {};
    for (const e of list) { const k = kindOf(e.entity_id); n[k] = (n[k] || 0) + 1; }
    return Object.keys(KIND_NAMES).filter((k) => n[k]).map((k) => [k, `${KIND_NAMES[k]} ${n[k]}`]);
  };
  const kindChips = (list, onPick) => chips([["", t("All {0}", list.length)], ...kinds(list)], addState.kind, (v) => { addState.kind = v; onPick(); });

  // The entities that can still go on this page.
  const free = () => { const have = onPage(); return S.catalog.entities.filter((e) => kindOf(e.entity_id) && kindOf(e.entity_id) !== "widget" && !have.has(e.entity_id)); };
  const androids = () => {
    const c = S.configs[S.view.pid];
    const allowed = new Set((c?.effective.apps || []).map((a) => a.package));
    return (c?.installed_widgets || []).filter((w) => allowed.has(w.provider.split("/")[0]) && !page.cards.some((x) => x.options?.provider === w.provider));
  };
  const apps = () => (S.configs[S.view.pid]?.effective.apps || []);
  const builtins = () => WIDGETS.filter((w) => !page.cards.some((c) => c.card === w.card));
  const counts = {
    rooms: () => S.catalog.areas.length,
    devices: () => free().filter((e) => !addState.control || e.controllable).length,
    apps: () => apps().filter((a) => !page.cards.some((c) => c.options?.package === a.package)).length,
    roomcards: () => L().pages.filter((p) => p.id !== page.id).length,
    widgets: () => builtins().length + androids().length,
    custom: () => TEMPLATES.length,
  };

  function draw() {
    nav.replaceChildren(...ADD_TABS.map(([id, label, ic]) => el("li", { class: addState.tab === id ? "on" : "", onclick: () => { addState.tab = id; search.value = ""; draw(); } },
      icon(ic), el("span", { class: "grow" }, label), el("span", { class: "n" }, String(counts[id]())))));
    search.placeholder = { rooms: t("Search by room or device"), devices: t("Search by device"), roomcards: t("Search by room"), apps: t("Search by app"), widgets: t("Search by widget"), custom: t("Search") }[addState.tab];
    fillList();
  }

  function fillList() {
    const tab = addState.tab;
    filters.replaceChildren();
    if (tab === "rooms") {
      // Rooms on one side, the chosen room's devices on the other.
      const ents = free();
      const inRoom = (id) => ents.filter((e) => e.area_id === id);
      const rooms = S.catalog.areas.filter((a) => hits(a.name) || inRoom(a.id).some((e) => hits(device(e.entity_id).name)))
        // This room first.
        .sort((x, y) => (y.id === page.id) - (x.id === page.id));
      if (rooms.length && !rooms.some((a) => a.id === addState.room)) addState.room = rooms[0].id;
      const roomList = el("ul", { class: "picklist rooms", "data-scroll": docked ? "palette-rooms" : null }, rooms.map((a) => el("li", { class: a.id === addState.room ? "on" : "", onclick: () => { addState.room = a.id; addState.kind = ""; fillList(); } },
        icon(/^mdi:[a-z0-9-]+$/.test(a.icon || "") ? a.icon : "mdi:floor-plan"), el("span", { class: "grow" }, a.name),
        el("span", { class: "muted" }, a.id === page.id ? t("This room") : String(inRoom(a.id).filter((e) => !addState.control || e.controllable).length)))));
      const all = inRoom(addState.room).filter((e) => !addState.control || e.controllable);
      const shown = all.filter((e) => (!addState.kind || kindOf(e.entity_id) === addState.kind) && (hits(device(e.entity_id).name, e.entity_id) || hits(areaName[addState.room])));
      filters.append(kindChips(all, fillList), controlToggle());
      const addAll = shown.length > 1 ? el("button", { onclick: () => add((l, cards) => {
        const out = [];
        for (const e of shown) out.push(newCard(l, e.entity_id, [...cards, ...out]));
        return out;
      }) }, t("Add all ({0})", shown.length)) : null;
      body.replaceChildren(el("div", { class: "addsplit" },
        rooms.length ? roomList : el("p", { class: "muted" }, t("No rooms.")),
        el("div", {}, el("div", { class: "addhead" }, el("h4", {}, areaName[addState.room] || ""), addAll),
          listOf([...shown.map((e) => entityRow(e)), ...soon((e) => e.area_id === addState.room)], t("All this room's devices are on the page.")))));
    } else if (tab === "devices") {
      const sel = el("select", { onchange: (ev) => { addState.area = ev.target.value; fillList(); } },
        [["", t("All rooms")], ["-", t("No room")], ...S.catalog.areas.map((a) => [a.id, a.name])].map(([v, l]) => el("option", { value: v, selected: v === addState.area }, l)));
      const inArea = free().filter((e) => (!addState.control || e.controllable) &&
        (!addState.area || (addState.area === "-" ? !e.area_id : e.area_id === addState.area)));
      const shown = inArea.filter((e) => (!addState.kind || kindOf(e.entity_id) === addState.kind) && hits(device(e.entity_id).name, e.entity_id, areaName[e.area_id]))
        // This room's first.
        .sort((x, y) => (y.area_id === page.id) - (x.area_id === page.id));
      filters.append(kindChips(inArea, fillList), el("div", { class: "row" }, sel, controlToggle()));
      body.replaceChildren(listOf([...shown.slice(0, 300).map((e) => entityRow(e, areaName[e.area_id] || t("No room"))),
        ...soon((e) => !addState.area || (addState.area === "-" ? !e.area_id : e.area_id === addState.area))], t("No other devices.")));
    } else if (tab === "roomcards") {
      // The panel's rooms, as a card here: its picture, or its details.
      const rooms = L().pages.filter((p) => p.id !== page.id && hits(p.title));
      const roomCard = (p, type) => (l) => ({ id: nextCardId(l), card: type, entities: [], options: { page: p.id } });
      body.replaceChildren(listOf(rooms.map((p) => el("li", {},
        icon(p.icon || "mdi:floor-plan"), el("span", { class: "grow" }, p.title),
        el("button", { onclick: () => add(roomCard(p, "room.card")), ...drag(roomCard(p, "room.card")) }, t("Room picture")),
        el("button", { onclick: () => add(roomCard(p, "room.summary")), ...drag(roomCard(p, "room.summary")) }, t("Details")))), t("No other rooms on this panel.")));
    } else if (tab === "custom") {
      body.replaceChildren(
        listOf(TEMPLATES.filter(([type]) => hits(SHAPES[type])).map(([type, ic, note]) =>
          row_(ic, SHAPES[type], note, (l, cards) => ({ id: nextCardId(l, cards), card: type, entities: [], size: R.cards[type].default_size }))), ""),
        el("p", { class: "muted small" }, t("One card for devices that are apart in Home Assistant. Nothing changes there.")));
    } else if (tab === "apps") {
      const list = apps().filter((a) => hits(appName(a.package), a.package));
      body.replaceChildren(
        listOf(list.map((a) => {
          const there = page.cards.some((c) => c.options?.package === a.package);
          return row_("mdi:apps", appName(a.package), there ? t("On the page") : "", (l) => (
            { id: nextCardId(l), card: "app.launch", entities: [], size: "2x2", options: { package: a.package } }), there);
        }), t("No apps allowed on this panel.")),
        el("p", { class: "muted small" }, t("Allowed apps are set in the panel's settings.")));
    } else {
      filters.append(chips([["", t("All")], ["builtin", t("Panel widgets")], ["android", t("Android widgets")]], addState.wkind, (v) => { addState.wkind = v; fillList(); }));
      const items = [];
      if (addState.wkind !== "android") {
        for (const w of builtins().filter((w) => hits(SHAPES[w.card]))) {
          const src = w.source ? sources()[w.source] : null;
          const missing = w.source && !src;
          items.push(row_(w.icon, SHAPES[w.card], missing ? t("Set its source in Project → Widgets") : src ? device(src).name : "",
            (l) => ({ id: nextCardId(l), card: w.card, entities: src ? [src] : [], size: w.size }), missing));
        }
      }
      if (addState.wkind !== "builtin") {
        for (const w of androids().filter((w) => hits(w.label, w.provider))) {
          items.push(row_("mdi:widgets-outline", w.label || w.provider, t("Bound on the panel"),
            (l) => ({ id: nextCardId(l), card: "widget.android", entities: [], size: "4x4", options: { provider: w.provider } })));
        }
      }
      body.replaceChildren(listOf(items, t("No widgets available. Android widgets come from the allowed apps.")));
    }
  }

  // Devices the panels have no card for yet: shown greyed, not added.
  function soon(where) {
    return (S.catalog.upcoming || []).filter((e) => where(e) && hits(e.name, e.entity_id))
      .map((e) => row_("mdi:clock-outline", e.name, t("Coming soon"), null, true));
  }

  function controlToggle() {
    return chips([["1", t("Controls")], ["0", t("With sensors")]], addState.control ? "1" : "0", (v) => { addState.control = v === "1"; addState.kind = ""; draw(); });
  }

  draw();
  return { search, main: el("div", { class: "addmain" }, nav, el("div", { class: "addpane" }, filters, body)) };
}

// ---------- the rooms menu, as on the panel: floors as tabs, rooms as cards ----------

// The panel's floors: HA's under the names given to them, then those added on the panels.
function effFloors() {
  const f = S.configs[S.view.pid]?.effective?.floors;
  if (f) return f;
  return S.catalog.floors.map((x) => ({ ...x, areas: S.catalog.areas.filter((a) => a.floor_id === x.id).map((a) => a.id) }));
}

// The tabs (as RoomGroups on the panel): a floor's rooms, its own or shown there too (also),
// the floors shown empty (layout floors), then the rooms on no floor.
function roomGroups(l) {
  const floors = effFloors();
  const ids = new Set(floors.map((f) => f.id));
  const own = (p) => (p.floor && ids.has(p.floor) ? p.floor : floors.find((f) => (f.areas || []).includes(p.id))?.id) || null;
  const shown = l.floors || [];
  const groups = [];
  for (const f of floors) {
    const pages = [], also = new Set();
    l.pages.forEach((p, i) => {
      if (own(p) === f.id) pages.push(i);
      else if ((p.also || []).some((a) => a.floor === f.id)) { pages.push(i); also.add(i); }
    });
    if (pages.length || shown.includes(f.id)) groups.push({ id: f.id, name: f.name, icon: f.icon, pages, also });
  }
  const rest = l.pages.map((_, i) => i).filter((i) => own(l.pages[i]) === null);
  if (rest.length || !groups.length) groups.push({ id: null, name: groups.length ? t("Other") : t("Rooms"), pages: rest, also: new Set() });
  return groups;
}

// What holds a room's card on a floor: the room itself, or its "shown here too" entry.
function tileHolder(l, g, i) {
  const p = l.pages[i];
  return g.also.has(i) ? p.also.find((a) => a.floor === g.id) : p;
}

// A room as a card of the menu's grid: its shape, size and place on that floor (picture, 2x1).
function menuCard(l, g, i) {
  const tile = tileHolder(l, g, i)?.tile || {};
  return { id: l.pages[i].id, card: tile.card || "room.card", size: tile.size || "4x2", pos: tile.pos, entities: [], _i: i };
}

function setTile(l, g, i, values) {
  const h = tileHolder(l, g, i);
  h.tile = { card: "room.card", size: "4x2", ...(h.tile || {}), ...values };
  if (!h.tile.pos) delete h.tile.pos;
  // On its own floor the default (picture at 2x1, in order) is left out, as the panel does.
  if (h === l.pages[i] && h.tile.card === "room.card" && h.tile.size === "4x2" && !h.tile.pos) delete h.tile;
}

// Every room of the tab fixed where it shows, so what is added or moved moves no other.
function pinGroup(l, g) {
  const { placed } = pack(g.pages.map((i) => menuCard(l, g, i)));
  for (const pl of placed) if (!pl.card.pos) setTile(l, g, pl.card._i, { pos: { screen: pl.screen, col: pl.col, row: pl.row } });
}

function currentGroup(l) {
  const groups = roomGroups(l);
  return { groups, g: groups.find((x) => (x.id || "") === S.floorTab) || groups[0] };
}

let roomDrag = null;

function renderRoomsMenu(main) {
  const l = L();
  const { groups, g } = currentGroup(l);
  S.floorTab = g.id || "";
  main.append(el("div", { class: "ftabs" },
    groups.map((x) => el("div", { class: "ftab" + (x === g ? " on" : ""), onclick: () => { S.floorTab = x.id || ""; render(); } },
      x.icon ? icon(x.icon) : null, el("span", { class: "fname" }, x.name),
      x.id ? el("span", { class: "fedit", title: t("The floor's name and icon, or delete it"), onclick: (ev) => { ev.stopPropagation(); floorSheet(x.id, x.name, x.icon, false); } }, icon("mdi:pencil-outline")) : null)),
    el("div", { class: "ftab add", title: t("Add a floor"), onclick: addFloorSheet }, icon("mdi:plus"))));

  const cards = g.pages.map((i) => menuCard(l, g, i));
  const { placed, screens, grids } = pack(cards);
  const box = el("div", { class: "screens" });
  for (let s = 0; s <= screens; s++) {
    const grid = screenEl();
    if (s === screens) grid.append(el("span", { class: "screenlabel" }, t("Screen {0} (new)", screens + 1)));
    else if (screens > 1) grid.append(el("span", { class: "screenlabel" }, t("Screen {0} of {1}", s + 1, screens)));
    for (const pl of placed.filter((x) => x.screen === s)) grid.append(roomTile(pl, g));
    emptySquares(s < screens ? grids[s] : null, (col, row, w, h) => grid.append(roomCell(g, placed, { screen: s, col, row, w, h })));
    box.append(grid);
  }
  main.append(box);
}

function roomTile(pl, g) {
  const l = L();
  const i = pl.card._i;
  const p = l.pages[i];
  const look = roomLook(pl.card.card, p.id);
  const devices = p.cards.filter((c) => kindOfCard(c.card) !== "app" && kindOfCard(c.card) !== "widget").length;
  const node = el("div", {
    class: ["cell", "rtile", look.cls, g.also.has(i) ? "also" : "", i === S.page ? "current" : ""].join(" "),
    draggable: "true",
    title: g.also.has(i) ? t("Shown here too") : "",
    style: {
      gridColumn: `${pl.col + 1} / span ${pl.w}`, gridRow: `${pl.row + 1} / span ${pl.h}`,
      backgroundImage: look.image,
    },
    onclick: () => { S.page = i; S.menu = false; S.sel = null; render(); },
    ondragstart: (ev) => { roomDrag = p.id; ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", p.id); node.classList.add("dragging"); },
    ondragend: () => { roomDrag = null; node.classList.remove("dragging"); },
    ondragover: (ev) => { if (roomDrag && roomDrag !== p.id) { ev.preventDefault(); node.classList.add("over"); } },
    ondragleave: () => node.classList.remove("over"),
    ondrop: (ev) => { ev.preventDefault(); moveRoom(g, roomDrag, pl.screen, pl.col, pl.row); },
  },
  look.cls ? null : icon(p.icon || "mdi:floor-plan", { class: "ricon" }),
  el("div", { class: "rname" }, el("b", {}, p.title),
    el("span", {}, pl.card.card === "room.summary" ? t("{0} devices", devices) : "")),
  el("span", { class: "redit", title: t("Edit room"), onclick: (ev) => { ev.stopPropagation(); roomTileSheet(i, g.id); } }, icon("mdi:pencil-outline")));
  return node;
}

// An empty cell of the menu: a dragged room goes there; a 2x2 block's + adds a room there.
function roomCell(g, placed, at) {
  // A room takes 2x2 at least: + where one can stand over the square.
  const open = !!newAt(placed, "2x2", at);
  const node = el("div", {
    class: open ? squareClass(at) : "cell gap", title: open ? t("Add a room here") : "", style: squareStyle(at),
    onclick: () => { if (open) roomAddSheet(g, placed, at); },
    ondragover: (ev) => { if (roomDrag) { ev.preventDefault(); node.classList.add("over"); } },
    ondragleave: () => node.classList.remove("over"),
    ondrop: (ev) => { ev.preventDefault(); moveRoom(g, roomDrag, at.screen, at.col, at.row); },
  }, open ? "+" : "");
  return node;
}

// Onto a room the two swap places; onto empty cells it goes there (as cards do).
function moveRoom(g, id, screen, col, row) {
  if (!id) return;
  const l = L();
  const cards = g.pages.map((i) => menuCard(l, g, i));
  const index = cards.findIndex((c) => c.id === id);
  if (index < 0 || !placeCard(cards, index, screen, col, row)) return;
  change((lay) => { for (const c of cards) setTile(lay, g, c._i, { pos: c.pos }); });
}

// + in an empty cell: a room of this panel on another floor (shown here too), one of HA's,
// a whole floor of HA's, or an empty one. One room goes in the cell touched: its picture at
// 4x2, or 2x2 where 4x2 does not fit.
function roomAddSheet(g, placed, at) {
  const size = newAt(placed, "4x2", at) ? "4x2" : "2x2";
  const spot = { card: "room.card", size, pos: newAt(placed, size, at) };
  const l = L();
  const have = new Set(l.pages.map((p) => p.id));
  const list = el("ul", { class: "picklist" });

  // The panel's rooms on other floors: the same room, shown on this floor too.
  if (g.id) {
    const here = new Set(g.pages);
    const others = roomGroups(l).filter((x) => x.id !== g.id)
      .map((x) => [x.name, x.pages.filter((i) => !here.has(i) && !x.also.has(i))]).filter(([, ps]) => ps.length);
    if (others.length) list.append(el("div", { class: "floorhead" }, el("h4", { class: "grow" }, t("This panel's rooms on other floors (shown here too)"))));
    for (const [name, ps] of others) {
      list.append(el("div", { class: "muted", style: { margin: "6px 4px 2px" } }, name));
      for (const i of ps) {
        const p = l.pages[i];
        list.append(el("li", { onclick: () => {
          change((lay) => { pinGroup(lay, g); (lay.pages[i].also ||= []).push({ floor: g.id, tile: spot }); });
          closeSheet();
        } }, icon(p.icon || "mdi:floor-plan"), el("span", { class: "grow" }, p.title), icon("mdi:layers-plus")));
      }
    }
  }

  // HA's rooms not on the panel, by floor: one, or a whole floor.
  const addAreas = (ids, one) => {
    change((lay) => {
      pinGroup(lay, g);
      const at = lay.pages.length;
      addRoomPages(lay, ids);
      for (const p of lay.pages.slice(at)) if (g.id) p.floor = g.id;
      if (one && lay.pages.length > at) lay.pages[at].tile = spot;
    });
    closeSheet();
    if (one) roomTileSheet(L().pages.length - 1, g.id);
  };
  const floors = [...S.catalog.floors, { id: null, name: t("No floor") }];
  let haRooms = 0;
  for (const f of floors) {
    const areas = S.catalog.areas.filter((a) => (a.floor_id || null) === f.id && !have.has(a.id));
    if (!areas.length) continue;
    haRooms += areas.length;
    list.append(el("div", { class: "floorhead" }, el("h4", { class: "grow" }, `Home Assistant · ${f.name}`),
      areas.length > 1 ? el("button", { onclick: () => addAreas(areas.map((a) => a.id), false) }, t("+ Whole floor ({0})", areas.length)) : null));
    for (const a of areas) {
      list.append(el("li", { onclick: () => addAreas([a.id], true) },
        icon(a.icon || "mdi:floor-plan"), el("span", { class: "grow" }, a.name), el("span", { class: "muted" }, t("{0} devices", controlsIn(a.id).length))));
    }
  }
  sheet(
    el("h3", {}, t("Add a room · {0}", g.name)),
    el("p", { class: "muted" }, t("A room of Home Assistant's comes with all its devices, in the cell you tapped.")),
    list.children.length ? list : null,
    !haRooms ? el("p", { class: "muted" }, t("All of Home Assistant's rooms are added.")) : null,
    el("div", { class: "actions" },
      el("button", { onclick: () => {
        change((lay) => {
          pinGroup(lay, g);
          const page = { id: pageId("room", new Set(lay.pages.map((p) => p.id))), title: t("New room"), cards: [], tile: spot };
          if (g.id) page.floor = g.id;
          lay.pages.push(page);
        });
        closeSheet();
        roomTileSheet(L().pages.length - 1, g.id);
      } }, t("+ Empty room")),
      el("span", { class: "spacer" }),
      el("button", { onclick: closeSheet }, t("Close"))),
  );
}

// A room's pencil, on a floor: name, icon, its card there (shape, size), its own floor, or
// taking it off a floor it is shown on too; deleting it.
function roomTileSheet(i, floorId) {
  const l = L();
  const p = l.pages[i];
  if (!p) return;
  const g = roomGroups(l).find((x) => x.id === floorId && x.pages.includes(i)) || { id: null, also: new Set(), pages: [i] };
  const isAlso = g.also.has(i);
  const tile = tileHolder(l, g, i)?.tile || {};
  const shape = tile.card || "room.card", size = tile.size || "4x2";
  const edit = (fn) => { change((lay) => fn(lay)); roomTileSheet(i, floorId); };
  const sizes = shape === "room.summary" ? ["2x2", "4x2"] : ["2x2", "4x2", "4x4"];
  const ownFloor = roomGroups(l).find((x) => x.pages.includes(i) && !x.also.has(i))?.name;
  drawer(
    el("h3", {}, p.title),
    isAlso ? el("p", { class: "muted" }, t("Shown here too. Its floor: {0}", ownFloor || "—")) : null,
    field(t("Name"), el("input", { value: p.title, onchange: (e) => { const v = e.target.value.trim(); if (v) edit((lay) => { lay.pages[i].title = v; }); } })),
    field(t("Icon"), iconInput(p.icon, "mdi:floor-plan", (v) => edit((lay) => { v && validIcon(v) ? lay.pages[i].icon = v : delete lay.pages[i].icon; }))),
    roomPictureField(p.id, () => roomTileSheet(i, floorId)),
    field(t("Its card in the rooms menu"), chips([["room.card", t("Room picture")], ["room.summary", t("Details")]], shape,
      (v) => edit((lay) => setTile(lay, g, i, { card: v, size: v === "room.summary" && !["2x2", "4x2"].includes(size) ? "4x2" : size })))),
    shape === "room.card" ? freeSizeFields(size, (v) => edit((lay) => setTile(lay, g, i, { size: v })), R.cards["room.card"]?.min_size)
      : field(t("Size"), chips(sizes.map((v) => [v, SIZES[v] || v]), size, (v) => edit((lay) => setTile(lay, g, i, { size: v })))),
    !isAlso && effFloors().length ? field(t("Floor on this panel"), (() => {
      const haFloor = effFloors().find((f) => (f.areas || []).includes(p.id))?.name;
      const s = selectEl([["", t("From HA ({0})", haFloor || t("No floor"))], ...effFloors().map((f) => [f.id, f.name])], p.floor || "");
      s.onchange = () => { change((lay) => { s.value ? lay.pages[i].floor = s.value : delete lay.pages[i].floor; }); closeSheet(); };
      return s;
    })()) : null,
    el("div", { class: "actions" },
      el("button", { class: "primary", onclick: closeSheet }, t("Done")),
      el("button", { onclick: () => { closeSheet(); S.page = i; S.menu = false; S.sel = null; render(); } }, t("Open room")),
      el("span", { class: "spacer" }),
      isAlso ? el("button", { onclick: () => {
        change((lay) => { lay.pages[i].also = lay.pages[i].also.filter((a) => a.floor !== g.id); if (!lay.pages[i].also.length) delete lay.pages[i].also; });
        closeSheet();
      } }, t("Remove from this floor")) : null,
      el("button", { class: "danger", onclick: () => {
        if (!confirm(t("Delete the room \"{0}\" and all its cards from this panel?", p.title))) return;
        change((lay) => { lay.pages.splice(i, 1); dropLostRooms(lay); S.page = DASH; S.sel = null; });
        closeSheet();
      } }, t("Delete room"))),
  );
}

// A floor's name and icon, saved at once for this panel or for all panels (as on the panel);
// a new floor (not in HA) shows on this panel once named. Deleting it takes its rooms off
// this panel; a room shown on another floor too stays there.
function floorSheet(id, name, iconName, isNew) {
  const pid = S.view.pid;
  let text = isNew ? "" : name, chosen = iconName || "";
  const msg = el("div", { class: "msg error" });
  const save = async (all) => {
    if (isNew && !text.trim()) { msg.textContent = t("Enter the floor's name."); return; }
    const r = await post(`api/panels/${enc(pid)}/floor`, { floor_id: id, name: text.trim(), icon: chosen || null, all });
    if (!r.ok) { msg.textContent = t("Not saved: ") + (r.body?.error || r.status); return; }
    await loadConfig(pid);
    if (isNew) { S.floorTab = id; change((l) => { l.floors = [...new Set([...(l.floors || []), id])]; }); }
    closeSheet();
    render();
  };
  const g = roomGroups(L()).find((x) => x.id === id);
  sheet(
    el("h3", {}, isNew ? t("New floor") : name),
    field(t("Floor name"), el("input", { value: text, placeholder: isNew ? t("Garden") : t("Blank: Home Assistant's name"), oninput: (e) => { text = e.target.value; } })),
    field(t("Icon"), iconInput(chosen, "mdi:home-floor-l", (v) => { chosen = v && validIcon(v) ? v : ""; })),
    msg,
    el("div", { class: "actions" },
      el("button", { class: "solid", onclick: () => save(false) }, t("This panel")),
      el("button", { onclick: () => save(true) }, t("Copy to all panels")),
      el("span", { class: "spacer" }),
      !isNew ? el("button", { class: "danger", onclick: () => {
        const n = g ? g.pages.length : 0;
        if (!confirm(t("Delete the floor from this panel with its rooms ({0}) and all their cards?", n))) return;
        change((l) => deleteFloor(l, id));
        S.floorTab = "";
        closeSheet();
      } }, t("Delete floor")) : null,
      el("button", { onclick: closeSheet }, t("Cancel"))),
  );
}

function deleteFloor(l, id) {
  const g = roomGroups(l).find((x) => x.id === id);
  const rooms = new Set(g ? g.pages : []);
  const also = g ? g.also : new Set();
  const out = [];
  l.pages.forEach((p, i) => {
    const rest = (p.also || []).filter((a) => a.floor !== id);
    if (!rooms.has(i) || also.has(i)) { out.push(Object.assign(p, { also: rest })); }
    else if (rest.length) {
      // Its own floor goes: it stays on the next floor it shows on.
      const [next, ...more] = rest;
      p.floor = next.floor;
      if (next.tile) p.tile = next.tile; else delete p.tile;
      out.push(Object.assign(p, { also: more }));
    }
  });
  for (const p of out) if (!p.also?.length) delete p.also;
  l.pages = out;
  l.floors = (l.floors || []).filter((f) => f !== id);
  if (!l.floors.length) delete l.floors;
  S.page = DASH;
}

// + after the floor tabs: one of the floors not shown yet, empty or with its rooms of HA's,
// or a new floor.
function addFloorSheet() {
  const l = L();
  const shown = new Set(roomGroups(l).map((x) => x.id).filter(Boolean));
  const have = new Set(l.pages.map((p) => p.id));
  const list = el("ul", { class: "picklist" });
  for (const f of effFloors().filter((x) => !shown.has(x.id))) {
    const fresh = (f.areas || []).filter((a) => !have.has(a) && S.catalog.areas.some((x) => x.id === a));
    list.append(el("li", {}, icon(f.icon || "mdi:home-floor-l"), el("span", { class: "grow" }, f.name),
      // The floor added is the tab shown.
      el("button", { onclick: () => { S.floorTab = f.id; change((lay) => { lay.floors = [...new Set([...(lay.floors || []), f.id])]; }); closeSheet(); } }, t("Empty")),
      fresh.length ? el("button", { class: "solid", onclick: () => {
        S.floorTab = f.id;
        change((lay) => {
          lay.floors = [...new Set([...(lay.floors || []), f.id])];
          const at = lay.pages.length;
          addRoomPages(lay, fresh);
          for (const p of lay.pages.slice(at)) p.floor = f.id;
        });
        closeSheet();
      } }, t("With its rooms ({0})", fresh.length)) : null));
  }
  sheet(
    el("h3", {}, t("Add a floor")),
    list.children.length ? list : el("p", { class: "muted" }, t("All floors are shown.")),
    el("div", { class: "actions" },
      el("button", { class: "solid", onclick: () => floorSheet("wp_" + Math.random().toString(36).slice(2, 10), "", null, true) }, t("+ New floor")),
      el("span", { class: "spacer" }),
      el("button", { onclick: closeSheet }, t("Close"))),
  );
}

// ---------- settings and permissions ----------

// The panel app's languages, each in its own name.
const PANEL_LANGS = [["en", "English"], ["ar", "العربية"], ["fr", "Français"], ["es", "Español"]];
const THEMES = [["light", t("Light")], ["dark", t("Dark")]];
const ROLES = [["guest", t("No PIN")], ["user", t("User PIN")], ["installer", t("Installer PIN")]];
const CAPS = [["control", t("Control")], ["apps", t("Apps")], ["edit_cards", t("Edit cards")], ["reorder", t("Rearrange")], ["dashboard", t("Customise my dashboard")], ["add_widgets", t("Add apps and widgets")],
  ["connection", t("Connection page")], ["display", t("Display page")], ["brightness", t("Brightness")], ["system", t("System buttons")],
  ["rooms", t("Rooms and floors")], ["devices", t("Devices")], ["panel", t("Panel settings")], ["project", t("Project")]];
// Pages of the panel's settings screen: the guest never opens it.
const PAGE_CAPS = new Set(["connection", "display", "brightness", "system"]);
const BUILT_IN = { lang: "en", theme: "light", screensaver: { idle_seconds: 60, dim_brightness: 10, style: "sky", weather: true, moon: true }, app_return_seconds: 300,
  kiosk_lock: true, maintenance_minutes: 10, adb_open: false, home_title: "" };
const LOCKS = [["on", t("Locked")], ["off", t("Not locked")]];
const SAVER_STYLES = [["sky", t("Sky by time of day")], ["clock", t("Clock only")]];
const SHOWN = [["on", t("Shown")], ["off", t("Hidden")]];
const ADBS = [["closed", t("Closed")], ["open", t("Open")]];

// A choice, as on the panel: a few in a joined bar; more folded to the chosen one, opening
// to a list with a search when long. Read and set as a <select> is: .value and "change".
function selectEl(options, value) {
  const box = el("div", { class: options.length > 4 ? "fold" : "seg" });
  let current = value;
  let open = false;
  Object.defineProperty(box, "value", { get: () => current, set: (v) => { current = v; draw(); } });
  const choose = (v) => {
    open = false;
    if (v !== current) { current = v; box.dispatchEvent(new Event("change")); }
    draw();
  };
  function draw() {
    if (box.className === "seg") {
      box.replaceChildren(...options.map(([v, label, note]) => el("button", { type: "button", class: v === current ? "on" : "", title: note || "", onclick: () => choose(v) }, label, note ? el("small", {}, note) : null)));
      return;
    }
    const chosen = options.find(([v]) => v === current) || options[0];
    const head = el("div", { class: "foldhead", onclick: () => { open = !open; draw(); } },
      el("span", { class: "grow" + (current ? " on" : "") }, chosen ? chosen[1] : "", chosen?.[2] ? el("small", {}, chosen[2]) : null),
      icon(open ? "mdi:chevron-up" : "mdi:chevron-down"));
    if (!open) { box.replaceChildren(head); return; }
    const list = el("ul", { class: "foldlist" });
    const search = options.length > 8 ? el("input", { placeholder: t("Search {0}", options.length), oninput: () => fill() }) : null;
    const fill = () => {
      const q = (search?.value || "").trim().toLowerCase();
      const shown = options.filter(([, label, note]) => !q || `${label} ${note || ""}`.toLowerCase().includes(q));
      list.replaceChildren(...(shown.length ? shown.map(([v, label, note]) => el("li", { class: v === current ? "on" : "", onclick: () => choose(v) },
        icon(v === current ? "mdi:check" : "mdi:circle-small"), el("span", {}, label, note ? el("small", {}, note) : null))) : [el("li", { class: "off" }, t("No results."))]));
    };
    fill();
    box.replaceChildren(head, search, list);
    search?.focus();
  }
  draw();
  return box;
}

// ---------- settings: one row per setting, in sections (docs/ui-plan.md §5.4) ----------

// Every setting a panel takes from the project unless it has its own, in its section: one list
// for the panel's page and the project's. A [key] may be nested ("screensaver.idle_seconds").
const SETTING_FIELDS = [
  { section: "display", key: "home_title", label: () => t("Home page title"), text: 40, empty: () => t("My dashboard") },
  { section: "display", key: "lang", label: () => t("Language"), options: () => PANEL_LANGS },
  { section: "display", key: "theme", label: () => t("Theme"), options: () => THEMES },
  { section: "display", key: "screensaver.idle_seconds", label: () => t("Screensaver after (seconds)"), min: 10 },
  { section: "display", key: "screensaver.dim_brightness", label: () => t("Dimmed brightness (%)"), min: 0, max: 100 },
  // The screensaver's sky (docs/panel-redesign-plan.md §11), as on the panel's Display page.
  { section: "display", key: "screensaver.style", label: () => t("Screensaver style"), options: () => SAVER_STYLES },
  { section: "display", key: "screensaver.weather", label: () => t("Weather on the screensaver"), options: () => SHOWN, yes: "on" },
  { section: "display", key: "screensaver.moon", label: () => t("Moon on the screensaver"), options: () => SHOWN, yes: "on" },
  // In Apps, as on the panel: when the panel comes back from an app it opened.
  { section: "apps", key: "app_return_seconds", label: () => t("Back from other apps after (seconds)"), min: 30, max: 3600 },
  // The full lock, where the panel's app is the Android device owner (docs/kiosk-plan.md, K3).
  { section: "lock", key: "kiosk_lock", label: () => t("Full lock (device owner panels)"), options: () => LOCKS, yes: "on" },
  { section: "lock", key: "maintenance_minutes", label: () => t("Maintenance lifts the lock for (minutes)"), min: 1, max: 120 },
  // adb after a device owner panel's setup (docs/kiosk-plan.md, K4): maintenance opens it.
  { section: "lock", key: "adb_open", label: () => t("adb on device owner panels"), options: () => ADBS, yes: "open" },
];
const valueAt = (obj, key) => key.split(".").reduce((o, k) => o?.[k], obj);
function putAt(obj, key, value) {
  const keys = key.split(".");
  let o = obj;
  for (const k of keys.slice(0, -1)) o = o[k] ??= {};
  o[keys[keys.length - 1]] = value;
}
const sectionFields = (section) => SETTING_FIELDS.filter((f) => f.section === section);
// How many settings of [section] [values] holds: a panel's own, shown beside the section.
const ownCount = (values, section) => sectionFields(section).filter((f) => valueAt(values, f.key) !== undefined).length;

// [all] (a panel's overrides, or the project's defaults) with [section]'s settings from [own]:
// the other sections' stay as they are.
function withSection(all, section, own) {
  const out = { ...(all || {}) };
  for (const f of sectionFields(section)) delete out[f.key.split(".")[0]];
  return { ...out, ...own };
}

// [section]'s settings as rows. Blank means [inherited]'s, named [inheritLabel]; [marked]: each
// row says whether it is this panel's own, with a way back to the project's.
function settingRows(section, values, inherited, inheritLabel, marked) {
  const rows = el("div", { class: "fields" });
  const reads = [];
  for (const f of sectionFields(section)) {
    const v = valueAt(values, f.key);
    const inh = valueAt(inherited, f.key);
    let ctl, read;
    if (f.options) {
      const opts = f.options();
      const no = opts.find(([k]) => k !== f.yes)?.[0];
      const asChoice = (x) => (f.yes ? (x ? f.yes : no) : x);
      const name = (x) => opts.find(([k]) => k === x)?.[1] ?? x;
      ctl = selectEl([["", `${inheritLabel} (${name(asChoice(inh))})`], ...opts], v === undefined ? "" : asChoice(v));
      read = () => (ctl.value === "" ? undefined : f.yes ? ctl.value === f.yes : ctl.value);
    } else if (f.text) {
      ctl = el("input", { maxlength: f.text, value: v ?? "", placeholder: inh || f.empty?.() || "" });
      read = () => ctl.value.trim() || undefined;
    } else {
      ctl = el("input", { type: "number", min: f.min, max: f.max, value: v ?? "", placeholder: inh });
      read = () => (ctl.value === "" ? undefined : Number(ctl.value));
    }
    reads.push([f.key, read]);
    const mark = el("span");
    const shown = f.options ? (() => { const opts = f.options(); const no = opts.find(([k]) => k !== f.yes)?.[0];
      const x = f.yes ? (inh ? f.yes : no) : inh; return opts.find(([k]) => k === x)?.[1] ?? x; })() : (inh ?? f.empty?.() ?? "");
    const draw = () => mark.replaceChildren(read() === undefined
      ? el("span", { class: "from", title: String(shown) }, icon("mdi:link-variant"), t("From the project"))
      : el("span", { class: "own" }, icon("mdi:pencil"), t("Own setting"),
        el("button", { type: "button", onclick: () => { ctl.value = ""; draw(); } }, t("Use the project value"))));
    if (marked) {
      ctl.addEventListener("input", draw);
      ctl.addEventListener("change", draw);
      draw();
    }
    rows.append(el("div", { class: "fld" }, el("label", {}, f.label()), ctl, marked ? mark : null));
  }
  return {
    rows,
    read: () => {
      const out = {};
      for (const [key, read] of reads) { const x = read(); if (x !== undefined) putAt(out, key, x); }
      return out;
    },
  };
}

// Guidance only, nothing refused: a panel keeps the PIN's hash to work offline, so a long PIN of this
// project alone is what keeps it from being guessed (docs/audit-9-security.md, item 5).
const pinHint = () => el("p", { class: "muted" }, t("4 to 8 digits. Tip: for the installer PIN, 6 or more is safer, and not the PIN of another project."));

function pinRow(label, isSet, setText, onSet, onRemove, removeLabel) {
  const input = el("input", { type: "password", inputmode: "numeric", maxlength: 8, placeholder: t("4 to 8 digits"), autocomplete: "new-password", style: { width: "140px" } });
  return el("div", { class: "row", style: { margin: "6px 0" } },
    el("span", { style: { minWidth: "130px" } }, label),
    el("span", { class: isSet ? "dot on" : "dot off", style: { minWidth: "110px", fontSize: "13px" } }, setText),
    input,
    el("button", { class: "primary", onclick: async () => {
      if (!/^[0-9]{4,8}$/.test(input.value)) { alert(t("The PIN has 4 to 8 digits.")); return; }
      await onSet(input.value); input.value = "";
    } }, isSet ? t("Change") : t("Set")),
    isSet ? el("button", { class: "danger", onclick: onRemove }, removeLabel) : null,
  );
}

function inheritedDisplay() {
  const d = S.site?.defaults || {};
  return {
    lang: d.lang || BUILT_IN.lang, theme: d.theme || BUILT_IN.theme,
    screensaver: { ...BUILT_IN.screensaver, ...(d.screensaver || {}) },
    app_return_seconds: d.app_return_seconds ?? BUILT_IN.app_return_seconds,
    kiosk_lock: d.kiosk_lock ?? BUILT_IN.kiosk_lock,
    maintenance_minutes: d.maintenance_minutes ?? BUILT_IN.maintenance_minutes,
    adb_open: d.adb_open ?? BUILT_IN.adb_open,
    home_title: d.home_title ?? BUILT_IN.home_title,
  };
}

// A page's sections as chips across its top, one open at a time (each saved on its own,
// docs/ui-plan.md 5.4), with how many settings of its own each holds. [groups]: [title, items].
// Returns where the open section is drawn.
function sectionPage(view, groups, current, open) {
  const bar = el("div", { class: "chips secchips" });
  for (const [, items] of groups) {
    for (const s of items) {
      bar.append(el("span", { class: "chip" + (s.id === current ? " on" : ""), dataset: { sec: s.id }, onclick: () => open(s.id) },
        icon(s.icon), s.label, s.badge ? el("span", { class: "own" }, s.badge) : null));
    }
  }
  const body = el("div", { class: "secbody" });
  view.append(bar, body);
  return body;
}

const SECTION_TITLES = () => ({ display: t("Display"), apps: t("Apps"), lock: t("Panel lock") });

// ---------- one panel's settings ----------

const PANEL_SECTIONS = (p) => [
  { id: "panel", icon: "mdi:tablet-dashboard", label: t("Panel") },
  { id: "display", icon: "mdi:monitor", label: t("Display") },
  { id: "menu", icon: p.menu?.bottom ? "mdi:dock-bottom" : "mdi:dock-left", label: menuTitle(p) },
  { id: "apps", icon: "mdi:apps", label: t("Apps") },
  { id: "lock", icon: "mdi:lock", label: t("Panel lock") },
  { id: "security", icon: "mdi:shield-lock", label: t("PINs and permissions") },
];

function renderSettings(view, p) {
  const cfg = S.configs[p.id];
  if (!cfg) { loadConfig(p.id).then(render); return; }
  const own = cfg.config.overrides || {};
  const current = S.view.section || "panel";
  const ownPins = [cfg.config.installer_pin_set, cfg.config.user_pin_set].filter(Boolean).length;
  const count = (id) => (id === "security" ? ownPins : ownCount(own, id));
  const items = PANEL_SECTIONS(p).map((s) => ({ ...s, badge: s.id === "menu" ? roomCount(cfg.effective.menu_rooms.length) : count(s.id) ? t("{0} own", count(s.id)) : "" }));
  const body = sectionPage(view, [["", items]], current, (id) => { S.view.section = id; render(); });
  if (current === "panel") panelSection(body, p);
  else if (current === "security") securitySection(body, p, cfg);
  else if (current === "menu") menuSection(body, p);
  else body.append(panelSettingsBox(p, cfg, current));
}

// ---------- a panel's menu (docs/side-menu-plan.md) ----------

// The menu's icons (schema/menu_icons.json, as on the panel): a line over a soft fill, or filled.
let MENU = null;
function menuGlyph(ic, open) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  if (!ic) return svg;
  const [x, y, side] = ic.box;
  svg.setAttribute("viewBox", `${x} ${y} ${side} ${side}`);
  svg.setAttribute("class", "mg");
  svg.setAttribute("aria-hidden", "true");
  for (const [d, o] of open ? [[ic.fill, 1]] : [[ic.soft, 0.2], [ic.line, 1]]) {
    if (!d) continue;
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", d);
    if (o !== 1) path.setAttribute("opacity", o);
    svg.append(path);
  }
  return svg;
}
const roomGlyph = (key, open) => menuGlyph(MENU?.rooms[key] || MENU?.rooms.other, open);
const menuTitle = (p) => (p.menu?.bottom ? t("Bottom menu") : t("Side menu"));

// The rooms in this panel's menu, in their order, and every room to choose from; each touch is saved
// at once. How many fit is the panel's to say (it reports it): an older app does not.
function menuSection(body, p) {
  const pid = p.id;
  const box = el("div", { id: "menubox" });
  body.append(box);
  let choosing = null;
  const state = () => {
    const cfg = S.configs[pid];
    const rooms = cfg.rooms.map((r) => ({ ...r, icon: cfg.effective.room_icons[r.id] }));
    const pins = cfg.effective.menu_rooms.map((id) => rooms.find((r) => r.id === id)).filter(Boolean);
    return { rooms, pins, fit: p.menu ? p.menu.fit : null };
  };
  const save = async (change) => {
    const eff = S.configs[pid].effective;
    const before = eff.menu_rooms;
    // Shown at once, then as the hub has it.
    if (change.rooms) eff.menu_rooms = change.rooms;
    draw();
    const r = await post(`api/panels/${enc(pid)}/menu`, change.rooms ? { ...change, before } : change);
    if (r.ok) Object.assign(eff, r.body);
    else {
      toast(r.status === 409 ? t("The menu was changed on the panel meanwhile. It is shown as it is now.") : t("Not saved: ") + (r.body?.error || r.status));
      await loadConfig(pid);
    }
    draw();
    if (r.ok) renderChips();
  };
  const renderChips = () => { const own = document.querySelector("[data-sec=menu] .own"); if (own) own.textContent = roomCount(state().pins.length); };
  const setRooms = (rooms) => save({ rooms });
  const draw = () => {
    const { rooms, pins, fit } = state();
    const ids = pins.map((r) => r.id);
    const cap = fit ?? Infinity;
    const full = pins.length >= cap;
    const shown = pins.slice(0, cap);
    const icons = shown.map((r) => r.icon);
    const note = !pins.length || pins.length > cap ? null
      : full ? [t("Full. Remove a room to add another."), true]
      : new Set(icons).size < icons.length ? [t("Two rooms share one icon. Tap an icon to change it."), true]
      : pins.length > 1 ? [t("Drag the dots to change the order."), false] : null;
    const row = (r, i) => el("div", { class: "mnr" + (i >= cap ? " off" : ""), dataset: { id: r.id } },
      el("button", { class: "mng", disabled: pins.length < 2, "aria-label": t("Move {0}", r.title), onpointerdown: (e) => drag(e, i),
        onkeydown: (e) => {
          const to = i + (e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0);
          if (to === i || to < 0 || to >= ids.length) return;
          e.preventDefault();
          setRooms(movedTo(ids, i, to));
          box.querySelectorAll(".mng")[to]?.focus();
        } }, icon("mdi:drag-vertical")),
      el("button", { class: "mnk", "aria-expanded": String(choosing === r.id), "aria-label": t("Icon of {0}", r.title), onclick: () => { choosing = choosing === r.id ? null : r.id; draw(); } },
        roomGlyph(r.icon), el("span", { class: "pen" }, icon("mdi:pencil"))),
      el("b", {}, r.title),
      el("button", { class: "mng", "aria-label": t("Remove {0}", r.title), onclick: () => {
        choosing = null;
        setRooms(ids.filter((x) => x !== r.id));
        toast(t("Removed “{0}”", r.title), [t("Undo"), () => setRooms(ids)]);
      } }, icon("mdi:close")),
      choosing === r.id ? el("div", { class: "mni" }, (MENU?.picker || []).map((key) =>
        el("button", { class: key === r.icon ? "on" : "", "aria-pressed": String(key === r.icon), title: MENU.rooms[key].names[LANG], "aria-label": MENU.rooms[key].names[LANG],
          onclick: () => { choosing = null; S.configs[pid].effective.room_icons[r.id] = key; save({ room: r.id, icon: key }); } }, roomGlyph(key)))) : null);
    const list = el("div", { class: "mnl" });
    pins.forEach((r, i) => {
      if (i === cap) list.append(el("div", { class: "mnd" }, t("No space on this panel. Open them from Rooms.")));
      list.append(row(r, i));
    });
    const tile = (r) => {
      const at = ids.indexOf(r.id);
      return el("button", { class: "mnt" + (at < 0 ? (full ? " no" : "") : at < cap ? " in" : " wait"), "aria-pressed": String(at >= 0), onclick: () => {
        choosing = null;
        if (at >= 0) setRooms(ids.filter((x) => x !== r.id));
        else if (!full) setRooms([...ids, r.id]);
        else { const n = box.querySelector(".mnn"); n?.classList.remove("shake"); void n?.offsetWidth; n?.classList.add("shake"); }
      } }, roomGlyph(r.icon, at >= 0 && at < cap), el("b", {}, r.title), el("span", { class: "bd" }, at >= 0 ? at + 1 : icon("mdi:plus")));
    };
    box.replaceChildren(...[
      el("p", { class: "muted" }, t("Rooms that open with one tap on this panel. The panel changes as you go.")),
      fit === null ? el("div", { class: "alert" }, icon("mdi:information-outline"), el("div", { class: "tx" },
        t("This panel has not said how many rooms fit. It does once its app is 0.101.0 or newer and it has connected; until then its menu shows none."))) : null,
      el("div", { class: "mns" },
        el("div", { class: "box" },
          el("div", { class: "mnh" }, el("h3", {}, t("In the menu")), el("span", { class: "muted" }, fit === null ? shown.length : t("{0} of {1}", shown.length, fit))),
          fit ? el("div", { class: "mnm" }, Array.from({ length: fit }, (_, i) => el("i", { class: i < shown.length ? "on" : "" }))) : null,
          note ? el("p", { class: "mnn" + (note[1] ? " hot" : "") }, note[0]) : null,
          pins.length ? list : el("div", { class: "mne" }, el("span", {}, menuGlyph(MENU?.bar.rooms)), el("b", {}, t("No rooms in the menu")),
            el("p", { class: "muted" }, t("The Rooms button opens every room. Tap a room to add it here.")))),
        el("div", { class: "box" },
          el("div", { class: "mnh" }, el("h3", {}, t("Choose rooms")), el("span", { class: "muted" }, t("Tap to add or remove"))),
          rooms.length ? el("div", { class: "mngrid" }, rooms.map(tile)) : el("p", { class: "muted" }, t("This panel has no rooms yet."))),
        p.menu && p.screen ? el("div", { class: "box" }, el("div", { class: "mnh" }, el("h3", {}, t("As it looks on the panel"))), menuPreview(p, shown)) : null),
    ].filter(Boolean));
  };
  const drag = (e, from) => {
    if (choosing) { choosing = null; draw(); }
    dragRows(e, box, from, (to) => (to === from ? draw() : setRooms(movedTo(S.configs[pid].effective.menu_rooms, from, to))));
  };
  // A change on the panel shows here too.
  box.redraw = draw;
  draw();
}

const movedTo = (ids, from, to) => { const out = [...ids]; out.splice(to, 0, out.splice(from, 1)[0]); return out; };
// A list's row (.mnr of [box]) follows the finger from [from], the others make room; [done] hears its new
// place when it lifts, or its own when it was let go.
function dragRows(e, box, from, done) {
  if (e.button) return;
  e.preventDefault();
  const rows = [...box.querySelectorAll(".mnr")];
  const tops = rows.map((r) => r.offsetTop);
  const held = rows[from], y0 = e.clientY;
  let to = from;
  held.classList.add("held");
  box.dataset.busy = "1";
  const move = (ev) => {
    const dy = Math.max(tops[0] - tops[from], Math.min(tops.at(-1) - tops[from], ev.clientY - y0));
    held.style.transform = `translateY(${dy}px)`;
    const at = tops[from] + dy;
    to = tops.reduce((best, top, i) => (Math.abs(top - at) < Math.abs(tops[best] - at) ? i : best), 0);
    rows.forEach((r, i) => {
      if (i === from) return;
      const slot = i > from && i <= to ? i - 1 : i < from && i >= to ? i + 1 : i;
      r.style.transform = `translateY(${tops[slot] - tops[i]}px)`;
    });
  };
  const end = (ev) => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", end);
    window.removeEventListener("pointercancel", end);
    delete box.dataset.busy;
    done(ev.type === "pointerup" ? to : from);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", end);
  window.addEventListener("pointercancel", end);
}

const roomCount = (n) => (n === 1 ? t("1 room") : t("{0} rooms", n));

// The panel's screen in small, its menu as the panel draws it (ui/MenuMetrics.kt), its cards as blocks.
function menuPreview(p, pins) {
  const [w, h] = p.screen;
  const bottom = p.menu.bottom;
  const compact = Math.min(w, h) < 600;
  const small = bottom ? compact : w < 900;
  // On its side: the screen's start, where the menu is, as wide as the box; upright: all of it.
  const zoom = bottom ? Math.min(270 / w, 440 / h) : 440 / h;
  const place = (ic, name, on, low) => el("div", { class: "mpi" + (on ? " on" : "") + (low ? " low" : "") }, menuGlyph(ic, on), on ? el("b", {}, name) : null);
  const menu = el("div", { class: "mpm" + (bottom ? " bottom" : "") + (small ? " small" : "") },
    place(MENU?.bar.home, t("Home"), true),
    el("div", { class: "mpr" }, menuGlyph(MENU?.bar.rooms), el("b", {}, t("Rooms"))),
    pins.map((r) => place(MENU?.rooms[r.icon] || MENU?.rooms.other)),
    bottom ? null : el("span", { class: "gap" }), el("hr"),
    place(MENU?.bar.intercom, "", false, true), el("hr"), place(MENU?.bar.settings, "", false, true));
  const [cols, rows] = (p.grid || [12, 8]).map((n) => n / 2);
  const cards = el("div", { class: "mpc", style: { gridTemplate: `repeat(${rows}, 1fr) / repeat(${cols}, 1fr)`, gap: (compact ? 8 : 12) + "px", padding: `${compact ? 52 : 64}px ${compact ? 10 : 16}px 20px` } },
    Array.from({ length: Math.round(cols * rows) }, () => el("i")));
  const screen = el("div", { class: "mps" + (bottom ? " bottom" : ""), style: { width: w + "px", height: h + "px", transform: `scale(${zoom})` } }, bottom ? [cards, menu] : [menu, cards]);
  return el("div", { class: "mpv", "aria-hidden": "true", style: { width: w * zoom + "px", maxWidth: "100%", height: h * zoom + "px" } }, screen);
}

const savedToast = (p) => toast(p.online ? t("Saved and on the panel.") : t("Saved. The panel gets it when it connects."));

// Its name, where it is, its app; and unpairing.
function panelSection(body, p) {
  const pid = p.id;
  const msg = el("div", { class: "msg" });
  const name = el("input", { value: p.name });
  const place = selectEl([["", t("— None —")], ...S.catalog.areas.map((a) => [a.id, a.name])], S.editor[pid]?.area_id || "");
  body.append(
    el("div", { class: "box" }, el("h3", {}, t("Panel")),
      el("div", { class: "form" }, el("label", {}, t("Panel name")), name, el("label", {}, t("Where it is mounted")), place,
        el("label", {}, t("Device type")), el("div", { class: "muted" }, deviceLine(p))),
      el("div", { class: "row", style: { marginTop: "14px" } }, el("button", { class: "solid", onclick: async () => {
        const newName = name.value.trim();
        if (newName && newName !== p.name) await post(`api/panels/${enc(pid)}/rename`, { name: newName });
        if ((S.editor[pid]?.area_id || "") !== place.value) {
          const r = await post(`api/panels/${enc(pid)}/area`, { area_id: place.value || null });
          if (!r.ok) { msg.className = "msg error"; msg.textContent = t("Not saved: ") + (r.body?.error || r.status); return; }
          if (S.editor[pid]) S.editor[pid].area_id = place.value || null;
        }
        await refresh();
        savedToast(p);
        render();
      } }, t("Save"))), msg),
    appBox(p),
    // The Beta add-on's only (panel_app.boot_logo).
    ...(S.overview.boot_logo ? [bootBox(p)] : []),
    el("div", { class: "box" }, el("h3", {}, t("Unpair")),
      el("p", { class: "muted" }, t("The panel is cut off from Home Assistant at once and must be paired again.")),
      el("button", { class: "danger", onclick: async () => {
        if (!confirm(t("Unpair \"{0}\"?", p.name))) return;
        await post(`api/panels/${enc(pid)}/revoke`);
        S.view = { kind: "home" };
        await refresh();
      } }, t("Unpair the panel"))),
  );
}

const PANEL_NOTES = () => ({
  display: t("What the panel shows, and when it dims. A blank setting takes the project's."),
  apps: t("The apps on this panel, and those it may open."),
  lock: t("Where the panel's app is Android's device owner: the panel stays in front, and Android's bars and other apps are closed."),
});

// A section of a panel's own settings: the project's unless set here. Its save leaves the
// other sections as they are.
function panelSettingsBox(p, cfg, section) {
  const pid = p.id;
  const msg = el("div", { class: "msg" });
  const fail = (r) => { msg.className = "msg error"; msg.textContent = t("Not saved: ") + (r.body?.error || r.status); };
  const fields = settingRows(section, cfg.config.overrides || {}, inheritedDisplay(), t("From the project"), true);
  const apps = section === "apps" ? panelApps(p, cfg) : null;
  const save = async () => {
    const changes = { overrides: withSection(cfg.config.overrides, section, fields.read()) };
    if (apps) changes.apps = apps.value();
    const r = await putSettings(`api/panels/${enc(pid)}/config`, changes, cfg.config, () => loadConfig(pid));
    if (!r.ok) { if (refused(r)) fail(r); return; }
    if (apps && !(await apps.saveLibrary())) return;
    await refresh(); await loadConfig(pid);
    savedToast(p);
    render();
  };
  const toProject = async () => {
    const own = fields.read();
    if (!Object.keys(own).length) { alert(t("This panel has no settings of its own to copy.")); return; }
    if (!confirm(t("These become the project's settings, replacing every panel's own. Continue?"))) return;
    const r = await post("api/site/display_all", { display: own });
    if (!r.ok) { fail(r); return; }
    await loadSite(); await loadConfig(pid);
    toast(r.body.replaced ? t("Copied to all panels; {0} panels' own settings replaced.", r.body.replaced) : t("Copied to all panels."));
    render();
  };
  return el("div", { class: "box" }, el("h3", {}, SECTION_TITLES()[section]),
    el("p", { class: "muted" }, PANEL_NOTES()[section]),
    section === "lock" ? ownerLine(p) : null,
    fields.rows,
    apps ? apps.node : null,
    el("div", { class: "row", style: { marginTop: "14px" } },
      el("button", { class: "solid", onclick: save }, t("Save")),
      el("span", { class: "spacer" }),
      sectionFields(section).length ? el("button", { onclick: toProject }, t("Make these the project's")) : null),
    msg);
}

// The apps of one panel, one row each: from the project's app library, those installed on
// it (it reports them when it connects), or typed by package name. Two lists stay apart:
// "Installed" is the library's (which panels get an app), "Allowed to open" the panel's own
// apps list, saved with its section. An app not in the library has no Installed switch.
function panelApps(p, cfg) {
  const pid = p.id;
  const apps = (cfg.config.apps || []).map((a) => ({ ...a }));
  const installed = cfg.installed_apps || [];
  const lib = (S.packages?.apps || []).filter((a) => !a.remove);
  const targets = (a) => (a.panels === null ? S.overview.panels.map((x) => x.id) : a.panels);
  // What Installed will be on Save, by package: only those changed here.
  const want = {};
  const nameOf = (pkg) => apps.find((a) => a.package === pkg)?.label || S.packages?.names?.[pkg] || installed.find((a) => a.package === pkg)?.label || pkg;
  const rowsOf = () => {
    const seen = new Set();
    const out = [];
    for (const a of lib) { seen.add(a.package); out.push({ pkg: a.package, lib: a }); }
    for (const a of installed) if (!seen.has(a.package)) { seen.add(a.package); out.push({ pkg: a.package }); }
    for (const a of apps) if (!seen.has(a.package)) { seen.add(a.package); out.push({ pkg: a.package }); }
    return out.sort((x, y) => nameOf(x.pkg).localeCompare(nameOf(y.pkg)));
  };
  const list = el("div");
  const search = el("input", { placeholder: t("Search apps"), oninput: () => draw() });
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const rows = rowsOf().filter((r) => !q || nameOf(r.pkg).toLowerCase().includes(q) || r.pkg.toLowerCase().includes(q));
    list.replaceChildren(...(rows.length ? rows.map((r) => {
      const allowed = apps.find((a) => a.package === r.pkg);
      const isOn = r.lib ? (want[r.pkg] ?? targets(r.lib).includes(pid)) : false;
      const state = r.lib && r.lib.on?.[pid] && want[r.pkg] === undefined ? pkgStateText(r.lib, r.lib.on[pid], p) : null;
      return el("div", { class: "approw" },
        el("div", { class: "grow", style: { minWidth: "160px" } },
          el("div", { style: { fontWeight: "600" } }, nameOf(r.pkg)),
          el("div", { class: "pkg", dir: "ltr" }, r.pkg),
          state ? stateLine(state.color, state.text) : null),
        r.lib ? el("label", { class: "row" }, el("span", { class: "muted" }, r.lib.managed_only ? t("Managed") : t("Installed")),
          toggle(isOn, (v) => { want[r.pkg] = v; draw(); })) : null,
        el("label", { class: "row" }, el("span", { class: "muted" }, t("Allowed to open")),
          toggle(!!allowed, (v) => { if (v) apps.push({ package: r.pkg }); else apps.splice(apps.indexOf(allowed), 1); draw(); })),
        allowed ? el("input", { type: "number", min: 30, max: 3600, value: allowed.return_seconds ?? "", placeholder: t("{0} s", cfg.effective.app_return_seconds),
          style: { width: "110px" }, title: t("Back to the panel after (seconds)"),
          oninput: (e) => { allowed.return_seconds = e.target.value === "" ? undefined : Number(e.target.value); } }) : null);
    }) : [el("p", { class: "muted" }, installed.length || lib.length ? t("No app found.") : t("No apps yet: the panel sends its apps when it connects."))]));
  };
  if (!S.packages) loadPackages().then(draw);
  draw();
  const typed = el("input", { placeholder: t("Another app: its package name, com.example.app"), style: { width: "280px", direction: "ltr" } });
  const add = () => {
    const pkg = typed.value.trim();
    if (!pkg) return;
    if (!/^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/.test(pkg)) { alert(t("Not a valid package name.")); return; }
    if (!apps.some((a) => a.package === pkg)) apps.push({ package: pkg });
    typed.value = "";
    draw();
  };
  // How the library's apps reach this panel (docs/kiosk-plan.md, decision 2 as of 2026-12-18).
  const how = p.app?.version_name ? (p.app.device_owner
    ? stateLine("var(--ok)", t("Android device owner: apps install with no tap."))
    : stateLine("var(--accent)", t("Not the device owner: each install or update shows Confirm on the panel."))) : null;
  const node = el("div", {},
    el("div", { class: "row", style: { justifyContent: "space-between" } }, how || el("span"),
      el("button", { class: "quiet sm", onclick: () => openProject("apps") }, icon("mdi:book-open-variant"), " ", t("Open the library"))),
    el("p", { class: "muted" }, t("Installed: the app from the project's library goes on this panel. Allowed to open: it shows on the panel's apps page, and its widgets are added from +. A blank time takes the one on the Display page.")),
    search, list,
    el("div", { class: "row", style: { marginTop: "10px" } }, typed, el("button", { onclick: add }, t("Add"))));
  const value = () => apps.map((a) => Object.fromEntries(Object.entries(a).filter(([, v]) => v !== undefined && v !== "")));
  // The library's side, after the panel's own list is saved: each app changed here.
  const saveLibrary = async () => {
    for (const [pkg, on] of Object.entries(want)) {
      const a = lib.find((x) => x.package === pkg);
      const now = targets(a);
      if (on === now.includes(pid)) continue;
      const panels = on ? [...now, pid] : now.filter((x) => x !== pid);
      const r = await put(`api/packages/${enc(pkg)}`, { panels });
      if (!r.ok) { alert(t("Not saved: ") + (r.body?.error || r.status)); return false; }
    }
    await loadPackages();
    return true;
  };
  return { node, value, saveLibrary };
}

// One of a panel's PINs: the project's until one is set here. The field shows only when
// one is being set.
function panelPinRow(label, isSet, onSet, onRemove) {
  const input = el("input", { type: "password", inputmode: "numeric", maxlength: 8, placeholder: t("4 to 8 digits"), autocomplete: "new-password", style: { width: "140px" } });
  const editor = el("div", { class: "row", style: { margin: "4px 0 6px", display: "none" } }, input,
    el("button", { class: "primary", onclick: async () => {
      if (!/^[0-9]{4,8}$/.test(input.value)) { alert(t("The PIN has 4 to 8 digits.")); return; }
      await onSet(input.value); input.value = "";
    } }, t("Set")),
    el("button", { onclick: () => { input.value = ""; editor.style.display = "none"; } }, t("Cancel")));
  const open = () => { editor.style.display = ""; input.focus(); };
  return el("div", {},
    el("div", { class: "row", style: { margin: "6px 0" } },
      el("span", { style: { minWidth: "130px" } }, label),
      el("span", { class: isSet ? "dot on" : "muted", style: { fontSize: "13px" } }, isSet ? t("● This panel only") : t("Uses the project PIN")),
      el("span", { class: "spacer" }),
      isSet ? [el("button", { onclick: open }, t("Change")), el("button", { onclick: onRemove }, t("Use the project PIN"))]
        : el("button", { onclick: open }, icon("mdi:lock-plus-outline"), " ", t("Set a PIN for this panel only"))),
    editor);
}

// The panel's own PINs, and what each PIN allows on it.
function securitySection(body, p, cfg) {
  const pid = p.id;
  const reload = async () => { await loadConfig(pid); render(); };
  const setPin = (role) => async (pin) => { await post(`api/panels/${enc(pid)}/pin`, { role, pin }); reload(); };
  const dropPin = (role) => async () => { await post(`api/panels/${enc(pid)}/pin`, { role, pin: null }); reload(); };
  body.append(
    el("div", { class: "box" }, el("h3", {}, t("PINs")),
      el("p", { class: "muted" }, t("Without its own PIN the panel uses the project's.")),
      pinHint(),
      panelPinRow(t("Installer PIN"), cfg.config.installer_pin_set, setPin("installer"), dropPin("installer")),
      panelPinRow(t("User PIN"), cfg.config.user_pin_set, setPin("user"), dropPin("user"))),
    accessBox(p, cfg));
}

// Presets for a PIN's permissions, each the hub's default for one role (access_presets).
const PRESETS = [["guest", () => t("Guest")], ["user", () => t("Family")], ["installer", () => t("Installer")]];
let accessTable = false;

function accessBox(p, cfg) {
  const pid = p.id;
  const presets = cfg.access_presets || {};
  const table = el("table", { class: "access" });
  table.append(el("tr", {}, el("th", {}, ""), ...CAPS.map(([, label]) => el("th", {}, label))));
  const boxes = {};
  const allowedFor = (role, cap) => cap === "control" || !(role === "guest" && PAGE_CAPS.has(cap));
  // Which preset a PIN's boxes match, if any.
  const presetOf = (role) => PRESETS.find(([k]) => presets[k] && CAPS.every(([cap]) =>
    !allowedFor(role, cap) || boxes[role + ":" + cap].checked === (cap === "control" || presets[k].includes(cap))))?.[0] || "";
  const chipRows = {};
  const drawChips = (role) => chipRows[role].replaceChildren(...PRESETS.map(([k, name]) =>
    el("span", { class: "chip" + (presetOf(role) === k ? " on" : ""), onclick: () => {
      for (const [cap] of CAPS) if (allowedFor(role, cap) && cap !== "control") boxes[role + ":" + cap].checked = presets[k].includes(cap);
      drawChips(role);
    } }, name())),
    ...(presetOf(role) ? [] : [el("span", { class: "chip on" }, t("Custom"))]));
  for (const [role, label] of ROLES) {
    const tr = el("tr", {}, el("td", {}, label));
    for (const [cap] of CAPS) {
      const guestPage = role === "guest" && PAGE_CAPS.has(cap);
      const cb = el("input", { type: "checkbox", checked: !guestPage && cfg.effective.access[role].includes(cap),
                               disabled: cap === "control" || guestPage, onchange: () => drawChips(role) });
      boxes[role + ":" + cap] = cb;
      tr.append(el("td", {}, cb));
    }
    table.append(tr);
  }
  const levels = el("div", {}, ROLES.map(([role, label]) => {
    chipRows[role] = el("div", { class: "chips" });
    drawChips(role);
    return el("div", { class: "row", style: { justifyContent: "space-between", padding: "8px 0", borderTop: "1px solid var(--line)" } },
      el("strong", {}, label), chipRows[role]);
  }));
  const wrap = el("div", { class: "tablewrap", style: { display: accessTable ? "" : "none" } }, table);
  const toggle = el("button", { type: "button", onclick: () => {
    accessTable = !accessTable;
    wrap.style.display = accessTable ? "" : "none";
    toggle.textContent = accessTable ? t("Hide the table") : t("Show every permission");
  } }, accessTable ? t("Hide the table") : t("Show every permission"));
  return el("div", { class: "box" },
    el("h3", {}, t("What is allowed on this panel")),
    el("p", { class: "muted" }, t("Pick a preset for each PIN; the table is for anything special. Control is always allowed.")),
    levels,
    el("div", { style: { marginTop: "10px" } }, toggle),
    wrap,
    el("p", { class: "muted" }, t("The panel's settings pages follow these permissions; the security page always shows. Without a PIN the settings do not open.")),
    el("div", { class: "row", style: { marginTop: "14px" } }, el("button", { class: "solid", onclick: async () => {
      const access = {};
      for (const [role] of ROLES) access[role] = CAPS.map(([c]) => c).filter((c) => boxes[role + ":" + c].checked);
      const r = await putSettings(`api/panels/${enc(pid)}/config`, { access, access_known: CAPS.map(([c]) => c) }, S.configs[pid]?.config, () => loadConfig(pid));
      if (!r.ok) { if (refused(r)) alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
      await loadConfig(pid);
      savedToast(p);
    } }, t("Save"))));
}

// ---------- project ----------

// The project's pages, in the side menu's groups.
const PROJECT_SECTIONS = () => [
  [t("Project"), [
    { id: "general", icon: "mdi:information-outline", label: t("General") },
    { id: "display", icon: "mdi:monitor", label: t("Display") },
    { id: "scenes", icon: "mdi:palette-outline", label: t("Scenes") },
    { id: "apps", icon: "mdi:apps", label: t("Apps") },
    ...(S.overview?.place3d ? [{ id: "place3d", icon: "mdi:cube-outline", label: t("3D place") }] : []),
    { id: "lock", icon: "mdi:lock", label: t("Panel lock") },
    { id: "pins", icon: "mdi:key-variant", label: t("PINs and permissions") }]],
  ["Home Assistant", [
    { id: "devices", icon: "mdi:devices", label: t("Device types") },
    { id: "widgets", icon: "mdi:widgets", label: t("Widget sources") }]],
  [t("Sound and calls"), [
    { id: "intercom", icon: "mdi:doorbell-video", label: t("Intercom") },
    { id: "airplay", icon: "mdi:cast-audio", label: "AirPlay" }]],
];

function renderProject(view) {
  if (!S.site) { loadSite().then(render); return; }
  const current = S.view.tab || "general";
  const section = PROJECT_SECTIONS().flatMap(([, items]) => items).find((s) => s.id === current);
  // The Apps page's one add button (docs/ui-plan.md: one, at the top): F-Droid and GitHub
  // (docs/app-repos-plan.md). A file of the installer's own goes in the Add an app file box.
  const actions = current === "apps" ? [el("button", { class: "primary", onclick: () => repoSheet() },
    icon("mdi:source-repository"), " ", t("Add from a repository"))]
    : current === "scenes" && S.scenes ? [el("button", { class: "primary", onclick: () => sceneSheet(null) }, icon("mdi:plus"), " ", t("New scene"))]
    : current === "intercom" && intercom && !intercom.error ? intercomActions() : [];
  view.append(pageHead(section?.label || t("Project"), [icon("mdi:home-city-outline"), " ", S.site.name || t("Project"), " · ",
    ["display", "apps", "lock", "pins"].includes(current) ? t("for every panel, unless a panel has its own") : t("for the whole project")], ...actions));
  const body = el("div", {});
  view.append(body);
  if (current === "general") return projectGeneral(body);
  if (current === "pins") return body.append(projectPins());
  if (current === "devices") return renderDevices(body);
  if (current === "scenes") return renderScenes(body);
  if (current === "widgets") return renderSources(body);
  if (current === "intercom") return renderIntercom(body);
  if (current === "airplay") return renderAirPlay(body);
  if (current === "apps") { body.append(projectSettingsBox("apps")); return managedApps(body); }
  if (current === "place3d") return placePage(body);
  body.append(projectSettingsBox(current));
}

// ---------- the project's own scenes (scenes.py, docs/scenes-plan.md) ----------
// Kept in the hub; nothing is made or changed in Home Assistant, whose own scenes are only listed.

const SCENE_ICONS = ["mdi:palette-outline", "mdi:movie-open", "mdi:silverware-fork-knife", "mdi:weather-night", "mdi:weather-sunny", "mdi:home", "mdi:lock", "mdi:sofa", "mdi:bed"];
const SCENE_WHY = {
  missing: t("No longer in Home Assistant"), unavailable: t("Not available now"), refused: t("Home Assistant refused the command"),
  no_answer: t("No response"), opener: t("Opens a door: in no scene"),
};
// What a scene asks before it runs (scenes.ASKS): its name, its icon, and what it means.
const SCENE_ASKS = {
  none: [t("Run at once"), "mdi:play", t("With one touch, no question.")],
  confirm: [t("Ask to confirm"), "mdi:help-circle-outline", t("A Yes or Cancel window opens, on every panel.")],
  pin: [t("Ask for the PIN"), "mdi:lock-outline", t("The user's or the installer's PIN, each time and on every panel. With no PIN set the scene does not run.")],
};
// A mode of an AC, in words.
const modeText = (m) => (m === "off" ? t("Off") : HA_WORDS[m] || m);
const countDevices = (n) => (n === 1 ? t("1 device") : t("{0} devices", n));

// What a device does in a scene, as the panel says it (sceneValue in ui/SceneSheets.kt).
function sceneValueText(id, v) {
  const percent = (key) => (v[key] === undefined ? null : `⁦${Math.round(v[key])}%⁩`);
  const parts = {
    light: () => (v.on ? [t("On"), percent("brightness"), v.kelvin ? `⁦${v.kelvin}K⁩` : null, v.hs ? t("Colour") : null] : [t("Off")]),
    fan: () => [v.on ? t("On") : t("Off"), percent("percentage")],
    cover: () => {
      const at = v.position ?? (v.open === undefined ? null : v.open ? 100 : 0);
      return [at === null ? null : at === 0 ? t("Closed") : at === 100 ? t("Open") : t("{0}% open", at), v.tilt === undefined ? null : t("tilt {0}%", v.tilt)];
    },
    climate: () => [modeText(v.mode), v.mode === "off" ? null : v.temperature !== undefined ? `⁦${v.temperature}°⁩` : v.low !== undefined ? `⁦${v.low}–${v.high}°⁩` : null, v.mode === "off" || !v.fan ? null : HA_WORDS[v.fan] || v.fan],
    media_player: () => (v.on ? [t("Playing"), v.volume === undefined ? null : t("volume {0}%", v.volume)] : [t("Off")]),
    lock: () => [t("Locked")],
  }[domainOf(id)] || (() => [v.on ? t("On") : t("Off")]);
  return parts().filter(Boolean).join(" · ");
}

// The level a device's bar sets: its key, or none (SceneValue.levelKey on the panel).
const levelKeyOf = (id, can) => ({ light: "dimming", fan: "speeds", media_player: "volume" }[domainOf(id)] || "") in Object.fromEntries((can || []).map((f) => [f, 1]))
  ? { light: "brightness", fan: "percentage", media_player: "volume" }[domainOf(id)] : null;

// All that turns off is off; covers and locks as they were.
function allOffValue(id, v) {
  if (["cover", "lock"].includes(domainOf(id))) return v;
  return domainOf(id) === "climate" ? { mode: "off" } : { on: false };
}

async function loadScenes() {
  const r = await api("api/scenes");
  if (r.ok) S.scenes = r.body.scenes;
  return r.ok;
}
const areaNameOf = (id) => S.catalog?.areas.find((a) => a.id === id)?.name || t("No room");

function renderScenes(view) {
  if (!S.scenes || !S.catalog) {
    if (S.catalogError) { view.append(el("div", { class: "box" }, el("p", { class: "muted" }, S.catalogError))); return; }
    view.append(el("div", { class: "box" }, el("p", { class: "muted" }, t("Loading Home Assistant's devices…"))));
    Promise.all([S.scenes ? null : loadScenes(), S.catalog ? null : loadCatalog()]).then(() => { if (S.scenes && (S.catalog || S.catalogError)) render(); });
    return;
  }
  const row = (s) => {
    const troubles = s.devices.map((d) => [d.name, d.problem || s.missed[d.entity_id]]).filter(([, why]) => why);
    const on = s.panels.map((pid) => S.overview.panels.find((p) => p.id === pid)?.name).filter(Boolean);
    return el("div", { class: "scenerow" },
      sceneArt(s.icon, s.picture, 40),
      el("div", { class: "grow" },
        el("div", {}, el("b", {}, s.name), s.hold ? el("span", { class: "pill n" }, t("Hold to run")) : null,
          s.ask !== "none" ? el("span", { class: "pill n" }, SCENE_ASKS[s.ask][0]) : null),
        el("div", { class: "muted" }, countDevices(s.devices.length), " · ", s.ran ? t("Last run {0}", sinceText((Date.now() - Date.parse(s.ran)) / 1000)) : t("Never run")),
        el("div", { class: "muted" }, on.length ? t("On: {0}", on.join(", ")) : t("On no panel yet: add its card in a panel's design")),
        troubles.length ? el("div", { class: "bad" }, t("To check: {0}", troubles.slice(0, 4).map(([n]) => n).join(", ") + (troubles.length > 4 ? ` +${troubles.length - 4}` : ""))) : null),
      el("button", { onclick: async (e) => {
        e.target.disabled = true;
        const r = await post(`api/scenes/${enc(s.id)}/run`);
        await loadScenes();
        render();
        toast(r.ok ? t("\"{0}\" ran", s.name) : t("Not run: ") + (r.body?.error || r.status));
      } }, icon("mdi:play"), t("Run")),
      el("button", { onclick: () => sceneSheet(s) }, icon("mdi:pencil-outline"), t("Edit")));
  };
  view.append(el("div", { class: "box", style: { maxWidth: "1000px" } },
    el("p", { class: "muted", style: { marginTop: 0 } }, t("Kept in Dar Hub for every panel; nothing is made in Home Assistant.")),
    S.scenes.length ? S.scenes.map(row) : el("p", { class: "muted" }, t("No scenes made yet."))));
  const theirs = S.catalog.entities.filter((e) => domainOf(e.entity_id) === "scene" && !(e.features || []).includes("own"));
  if (theirs.length) view.append(el("div", { class: "box", style: { maxWidth: "1000px" } },
    el("h3", {}, t("Home Assistant's scenes")),
    el("p", { class: "muted" }, t("Run as they are by their cards; changed in Home Assistant only.")),
    theirs.map((e) => el("div", { class: "scenerow" }, sceneArt(deviceLook(e.entity_id)?.icon || e.icon, deviceLook(e.entity_id)?.picture, 30),
      el("div", { class: "grow" }, e.name), e.area_id ? el("span", { class: "muted" }, areaNameOf(e.area_id)) : null))));
}

// A scene made or changed: its devices ticked with their values of now, then its name and what it sets.
function sceneSheet(saved) {
  const draft = { name: saved?.name || "", icon: saved?.icon || SCENE_ICONS[0], picture: saved?.picture || null, hold: !!saved?.hold, ask: saved?.ask,
    devices: new Map((saved?.devices || []).map((d) => [d.entity_id, d.value])) };
  const names = new Map((saved?.devices || []).map((d) => [d.entity_id, d]));
  let now = null, picking = !saved, note = "", bad = false, query = "";
  const box = el("div", { class: "addwin" });
  const nameOf = (id) => names.get(id)?.name || id;
  const roomOf = (id) => areaNameOf(names.get(id)?.area_id);
  // Rooms by name, what is in none at the end.
  const byRoom = (rows, room) => {
    const groups = new Map();
    for (const r of rows) groups.set(room(r), [...(groups.get(room(r)) || []), r]);
    return [...groups].sort(([a], [b]) => (a === t("No room")) - (b === t("No room")) || a.localeCompare(b));
  };
  // As chosen; a new scene that opens a garage, a gate or a door starts by asking (SceneDraft.asks on the panel).
  const asks = () => draft.ask || ([...draft.devices].some(([id, v]) => names.get(id)?.door && (v.open === true || v.position > 0)) ? "confirm" : "none");
  const read = async (capture) => {
    const r = await api("api/scenes/devices");
    bad = !r.ok;
    if (bad) { note = t("Home Assistant's devices could not be read: ") + (r.body?.error || r.status); return draw(); }
    now = r.body;
    note = "";
    for (const d of now.devices) names.set(d.entity_id, d);
    if (capture) {
      for (const d of now.devices) if (draft.devices.has(d.entity_id) && d.value) draft.devices.set(d.entity_id, d.value);
      if (!picking) note = t("The values of now were taken. They are kept with Save.");
    }
    draw();
  };
  const bar = (title, start, end) => el("div", { class: "addtop" }, start, el("h3", { class: "grow", style: { textAlign: "center" } }, title), end);
  const said = () => (note ? el("p", { class: bad ? "bad" : "muted" }, note) : null);

  function drawPick() {
    const next = el("button", { class: "primary", onclick: () => { picking = false; note = ""; draw(); } }, saved ? t("Done") : t("Next"));
    const count = el("b", {});
    const list = el("div", { class: "addbody", "data-keep": "pick" });
    const recount = () => { count.textContent = now ? t("{0} of {1}", draft.devices.size, now.most) : ""; next.disabled = !draft.devices.size || draft.devices.size > (now?.most || 0); };
    const tick = (ids, on) => {
      for (const id of ids) {
        const d = names.get(id);
        if (!on) draft.devices.delete(id);
        else if (!draft.devices.has(id) && d?.value && draft.devices.size < now.most) draft.devices.set(id, d.value);
      }
      fill();
    };
    // A head's box: all of its devices, some, or none.
    const head = (label, ids) => {
      const had = ids.filter((id) => draft.devices.has(id)).length;
      const check = el("input", { type: "checkbox", checked: had === ids.length, onchange: () => tick(ids, check.checked) });
      check.indeterminate = had > 0 && had < ids.length;
      return el("label", { class: "scenepick head" }, el("b", { class: "grow" }, label), el("span", { class: "muted" }, `⁦${had} / ${ids.length}⁩`), check);
    };
    const fill = () => {
      recount();
      if (!now) { list.replaceChildren(el("p", { class: "muted" }, t("Loading Home Assistant's devices…"))); return; }
      const all = now.devices.filter((d) => d.value || draft.devices.has(d.entity_id));
      const shown = all.filter((d) => finds(query, wordsOf(d.name + " " + areaNameOf(d.area_id))));
      const away = [...now.left_out.map((d) => [d.name, SCENE_WHY[d.why] || d.why]), ...now.devices.filter((d) => !all.includes(d)).map((d) => [d.name, SCENE_WHY.unavailable])];
      const at = list.scrollTop;
      list.replaceChildren(...[
        shown.length ? head(t("All of them ({0})", shown.length), shown.map((d) => d.entity_id)) : el("p", { class: "muted" }, t("No device found.")),
        ...byRoom(shown, (d) => areaNameOf(d.area_id)).flatMap(([room, ds]) => [head(room, ds.map((d) => d.entity_id)), ...ds.map((d) =>
          el("label", { class: "scenepick" }, icon(cardIcon({ card: R.kinds[kindOf(d.entity_id)]?.default || "sensor", entities: [d.entity_id] })),
            el("span", { class: "grow" }, d.name, el("small", { class: "muted" }, t("Now: {0}", sceneValueText(d.entity_id, d.value || draft.devices.get(d.entity_id))))),
            el("input", { type: "checkbox", checked: draft.devices.has(d.entity_id), onchange: (e) => tick([d.entity_id], e.target.checked) })))]),
        !query && away.length ? el("div", {}, el("h4", {}, t("Left out of scenes")), away.map(([n, why]) => el("div", { class: "scenepick" }, el("span", { class: "grow" }, n, el("small", { class: "muted" }, why))))) : null,
      ].filter(Boolean));
      list.scrollTop = at;
    };
    const search = el("input", { placeholder: t("Search by name"), value: query, oninput: () => { query = search.value; fill(); } });
    box.replaceChildren(...[
      bar(saved?.name || t("New scene"), saved ? el("button", { onclick: () => { picking = false; draw(); } }, t("Back")) : el("button", { onclick: closeSheet }, t("Cancel")), next),
      el("div", { class: "addpane" }, el("p", { class: "muted", style: { margin: 0 } }, t("Set the devices as you want them, then tick what to keep. The values shown are those of now.")), said(),
        el("div", { class: "row", style: { flexWrap: "nowrap" } }, count, el("span", { class: "spacer" }), el("button", { onclick: () => read(!saved) }, icon("mdi:refresh"), t("Read the values again"))),
        search, list)]);
    fill();
  }

  // What changes a device's value: by its kind, and what the hub says it can do.
  function control(id, v, set) {
    const d = names.get(id) || {};
    const number = (value, min, max, step, on) => el("input", { type: "number", value, min, max, step, onchange: (e) => {
      const n = Number(e.target.value);
      if (e.target.value !== "" && Number.isFinite(n)) on(Math.min(max, Math.max(min, n)));
    } });
    const range = (value, on, off) => el("input", { type: "range", min: off ? 1 : 0, max: 100, value, onchange: (e) => on(Number(e.target.value)) });
    if (domainOf(id) === "cover") return [
      v.position !== undefined ? chips([[0, t("Closed")], [25, "25%"], [50, "50%"], [75, "75%"], [100, t("Open")]], v.position, (x) => set({ ...v, position: x }))
        : v.open !== undefined ? chips([[false, t("Closed")], [true, t("Open")]], v.open, (x) => set({ ...v, open: x })) : null,
      v.tilt !== undefined ? range(v.tilt, (x) => set({ ...v, tilt: x })) : null];
    if (domainOf(id) === "climate") {
      const modes = d.modes?.length ? d.modes : [v.mode];
      const mode = selectEl(modes.map((m) => [m, modeText(m)]), v.mode);
      // Turned on here: the temperature of now comes with the mode, if there is one.
      const { mode: _m, ...of } = d.value || {};
      mode.onchange = () => set(mode.value === "off" ? { mode: "off" } : { ...of, ...v, mode: mode.value });
      return [mode, ...(v.mode === "off" ? [] : v.low !== undefined ? ["low", "high"] : v.temperature !== undefined ? ["temperature"] : [])
        .map((key) => number(v[key], d.min ?? 7, d.max ?? 35, d.step ?? 0.5, (n) => set({ ...v, [key]: n, ...(key === "low" && n > v.high ? { high: n } : key === "high" && n < v.low ? { low: n } : {}) })))];
    }
    if (domainOf(id) === "lock") return [];
    const key = levelKeyOf(id, d.features);
    return [toggle(v.on, (on) => set(on ? (d.value?.on ? d.value : { on: true, ...(key && key !== "volume" ? { [key]: 100 } : {}) }) : { on: false })),
      key && v.on ? range(v[key] ?? 100, (x) => set({ ...v, [key]: x }), key !== "volume") : null];
  }

  function drawSet() {
    const save = el("button", { class: "primary", onclick: async () => {
      save.disabled = true;
      const r = await post("api/scenes", { ...(saved ? { id: saved.id } : {}), name: draft.name.trim(), icon: draft.icon, picture: draft.picture, hold: draft.hold, ask: asks(), devices: Object.fromEntries(draft.devices) });
      if (!r.ok) { bad = true; note = t("Not saved: ") + (r.body?.error || r.status); return draw(); }
      closeSheet();
      // The palette and the previews have its name and icon from the catalog, its picture from the project's devices.
      await Promise.all([loadScenes(), loadCatalog(), loadSite()]);
      render();
      toast(saved ? t("Saved, and on every panel.") : t("Saved. Add its card in a panel's design, under Scenes."));
    } }, icon("mdi:check"), t("Save"));
    const ready = () => { save.disabled = !draft.name.trim() || !draft.devices.size; };
    const name = el("input", { value: draft.name, maxlength: 40, placeholder: t("E.g. Leaving home"), oninput: () => { draft.name = name.value; ready(); } });
    const icons = !draft.picture && draft.icon && !SCENE_ICONS.includes(draft.icon) ? [draft.icon, ...SCENE_ICONS] : SCENE_ICONS;
    const pickIcon = (i) => { draft.icon = i; draft.picture = null; draw(); };
    const icons3d = () => picturePicker("scene", null, draft.picture, (k) => { draft.picture = k; draw(); }, "", [t("Home Assistant icons"), "mdi:home-assistant", iconsHa]);
    const iconsHa = () => iconPicker(draft.picture ? "" : draft.icon, pickIcon, "", [t("3D"), "mdi:cube-outline", icons3d]);
    const problem = (id) => { const d = saved?.devices.find((x) => x.entity_id === id); return d?.problem || saved?.missed[id]; };
    const deviceRow = (id) => {
      const v = draft.devices.get(id), why = problem(id);
      const line = el("div", { class: "scenerow" },
        icon(cardIcon({ card: R.kinds[kindOf(id)]?.default || "sensor", entities: [id] }), { style: { fontSize: "22px" } }),
        el("div", { class: "grow" }, nameOf(id), el("div", { class: "muted" }, sceneValueText(id, v)), why ? el("div", { class: "bad" }, SCENE_WHY[why] || why) : null),
        el("div", { class: "scenectl" }, control(id, v, (to) => { draft.devices.set(id, to); line.replaceWith(deviceRow(id)); fillAsk(); })),
        el("button", { class: "iconbtn", title: t("Remove from the scene"), onclick: () => { draft.devices.delete(id); draw(); } }, icon("mdi:close")));
      return line;
    };
    const askRow = el("div", { style: { marginTop: "12px" } });
    const fillAsk = () => askRow.replaceChildren(optionRow(t("Before it runs"), SCENE_ASKS[asks()][2],
      chips(Object.entries(SCENE_ASKS).map(([id, [label]]) => [id, label]), asks(), (id) => { draft.ask = id; fillAsk(); })));
    fillAsk();
    box.replaceChildren(
      bar(saved?.name || t("New scene"), saved ? el("button", { onclick: closeSheet }, t("Cancel")) : el("button", { onclick: () => { picking = true; note = ""; draw(); } }, t("Back")), save),
      el("div", { class: "addpane" }, el("div", { class: "addbody", "data-keep": "set" }, said(),
        field(t("Scene name"), name),
        el("div", { class: "chips sceneicons", style: { marginTop: "12px" } },
          draft.picture ? el("button", { type: "button", class: "chip on", title: pictureName(draft.picture), onclick: icons3d }, sceneArt(draft.icon, draft.picture, 34)) : null,
          icons.map((i) => el("button", { type: "button", class: "chip" + (!draft.picture && i === draft.icon ? " on" : ""), title: i.slice(4), onclick: () => pickIcon(i) }, sceneArt(i, null, 34))),
          el("button", { type: "button", class: "chip", onclick: icons3d }, t("Another icon"))),
        el("div", { style: { marginTop: "12px" } }, optionRow(t("Hold to run"), t("For scenes that should not run by a quick tap. On every panel."), toggle(draft.hold, (on) => { draft.hold = on; draw(); }))),
        askRow,
        el("h3", { style: { marginTop: "16px" } }, t("What the scene sets · {0}", countDevices(draft.devices.size))),
        el("div", { class: "row" },
          el("button", { onclick: () => read(true) }, icon("mdi:camera-outline"), t("Capture again from now")),
          el("button", { onclick: () => { picking = true; note = ""; draw(); } }, icon("mdi:plus"), t("Add or remove devices")),
          el("button", { onclick: () => { for (const [id, v] of draft.devices) draft.devices.set(id, allOffValue(id, v)); draw(); } }, icon("mdi:power"), t("Set all off")),
          saved ? el("button", { onclick: async () => {
            if (!confirm(t("Delete the scene \"{0}\"?", saved.name) + "\n" + t("It is deleted from Dar Hub and from every panel at once. This cannot be undone."))) return;
            const r = await api(`api/scenes/${enc(saved.id)}`, { method: "DELETE" });
            if (!r.ok && r.status !== 404) { bad = true; note = t("Not deleted: ") + (r.body?.error || r.status); return draw(); }
            closeSheet();
            // Its cards went from the panels' layouts too.
            await Promise.all([loadScenes(), loadCatalog(), loadEditor(), loadSite()]);
            render();
          } }, icon("mdi:delete-outline"), t("Delete")) : null),
        byRoom([...draft.devices.keys()], roomOf).map(([room, ids]) => [el("h4", { class: "sceneroom" }, room), ids.map(deviceRow)]))));
    ready();
  }
  function draw() {
    const kept = Object.fromEntries([...box.querySelectorAll("[data-keep]")].map((n) => [n.dataset.keep, n.scrollTop]));
    if (picking) drawPick(); else drawSet();
    for (const n of box.querySelectorAll("[data-keep]")) n.scrollTop = kept[n.dataset.keep] || 0;
  }
  sheet(box);
  $("veil").firstChild.classList.add("wide");
  // Work in it is not lost to a touch beside it.
  $("veil").onclick = null;
  draw();
  read(false);
}

// ---------- the 3D place, on trial (place3d.py, docs/floor-3d-plan.md) ----------

// What is wrong with a place's file, by the hub's code and its values.
const PLACE_WRONG = {
  not_zip: () => t("This is not a zip file, or it was cut short. Make the zip again and send it."),
  locked: () => t("The zip has a password. Make it again without one."),
  damaged: (f) => t("{0} is damaged inside the zip. Make the zip again.", f),
  too_large: (n) => t("The file is too large: {0} MB at most.", n),
  too_large_main: () => t("place.json is too large: 1 MB at most."),
  too_many: (what, n, most) => t("Too many {0}: {1}, and {2} at most.", PLACE_LISTS()[what] || what, n, most),
  empty: (what) => t("place.json lists no {0}.", PLACE_LISTS()[what] || what),
  file_name: (f) => t("\"{0}\" cannot be in the zip: only .webp, .png and .json files, their names in English letters, digits, - and _.", f),
  in_folder: (f) => t("place.json is inside the folder \"{0}\". Zip what is in the folder, not the folder itself.", f),
  no_main: () => t("There is no place.json in the zip."),
  not_json: () => t("place.json cannot be read: a comma or a bracket is missing or one too many."),
  format: (given, known) => t("place.json is of format {0}, and this add-on reads format {1}.", given, known),
  id: (where) => t("The id of {0} is missing or not allowed: small English letters, digits, - and _.", where),
  twice: (what) => t("{0} is there twice.", what),
  name: (where) => t("The name of {0} is missing or longer than 60 letters.", where),
  tone: () => t("\"tone\" is not right: \"curve\" is aces or linear, or \"points\" is a list of [light, shown] going up, and \"exposure\" a number."),
  color: (light) => t("The colour of the light {0} is not written as #ffd9a0.", light),
  icon: (light) => t("The icon of the light {0} is not a file name.", light),
  scale: (where) => t("The scale of {0} is not a number above 0.", where),
  layer: (view, light) => t("In the view {0}, the light {1} has no picture written as it should be.", view, light),
  point: (view, light) => t("In the view {0}, the point of the light {1} is not two numbers from 0 to 1.", view, light),
  area: (view, to) => t("In the view {0}, the tap area of {1} is not left, top, right and bottom from 0 to 1.", view, to),
  unknown_view: (where, view) => t("{0} names the view {1}, which is not in the list of views.", where, view),
  unknown_light: (view, light) => t("The view {0} names the light {1}, which is not in the list of lights.", view, light),
  strip: () => t("\"strip\" is not a list of views, each once."),
  no_picture: (where, f) => t("The picture of {0} is not in the zip: {1}", where, f),
  not_picture: (f) => t("{0} is not a WebP or a PNG picture.", f),
  picture_size: (f, size, most) => t("{0} is {1}: a picture is from 16 to {2} pixels a side.", f, size, most),
  sizes: (f, size, first) => t("{0} is {1}, and the others are {2}: every picture has the same size.", f, size, first),
};
const PLACE_LISTS = () => ({ files: t("files"), views: t("views"), lights: t("lights") });
const placeWrong = (body, status) => {
  const say = PLACE_WRONG[body?.code];
  return say ? say(...(body.values || [])) : t("the hub answered {0}", body?.code || status);
};
const placeName = (name) => (typeof name === "string" ? name : name?.[LANG] || name?.en || Object.values(name || {})[0] || "");

// What is chosen on the page: the view, its icon, and whether a name or a picture goes to every view.
let placeAt = { view: null, light: null, everywhere: false };

async function placePage(body) {
  const [r] = await Promise.all([api("api/place3d"), S.catalog ? null : loadCatalog()]);
  if (!body.isConnected) return;
  if (!r.ok) return body.append(el("p", { class: "msg error" }, t("the hub answered {0}", r.status)));
  const { place, doc, reports } = r.body;
  let set = r.body.set;
  body.append(placeFileBox(r.body));
  if (doc) {
    const boxes = [placeLinks, placeIcons, placeStrip].map((draw) => [draw, el("div", { class: "box" })]);
    const redraw = () => { for (const [draw, box] of boxes) if (!box.dataset.busy) box.replaceChildren(...draw({ place, doc, set, save, redraw, box }).filter(Boolean)); };
    // Each change is saved as it is made, and goes to the panels at once.
    const save = async (changes) => {
      const saved = await put("api/place3d", changes);
      if (saved.ok) set = saved.body.set; else alert(t("Not saved: ") + (saved.body?.error || saved.status));
      redraw();
    };
    redraw();
    body.append(...boxes.map(([, box]) => box));
  }
  if (reports.length) {
    body.append(el("div", { class: "box" }, el("h3", { style: { marginTop: "0" } }, t("Speed measured on the panels")),
      ...reports.map((x) => el("div", {}, el("div", { class: "row" }, el("b", {}, x.panel), el("span", { class: "spacer" })),
        el("pre", { dir: "ltr", style: { whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontSize: "13px" } }, x.text)))));
  }
}

function placeFileBox({ place, max_size: most }) {
  const msg = el("div", { class: "msg", role: "status" });
  const input = el("input", { type: "file", accept: ".zip", hidden: true });
  const send = async (file) => {
    if (!file) return;
    const fail = (why) => { input.value = ""; msg.className = "msg error"; msg.textContent = t("Not added: ") + why; };
    if (file.size > most) return fail(PLACE_WRONG.too_large(Math.floor(most / 1e6)));
    msg.className = "msg";
    let upload;
    try {
      upload = await sendParts([file], (share) => { msg.textContent = t("Sending… {0}%", Math.round(100 * share)); });
    } catch (e) { return fail(e.message); }
    msg.textContent = t("Checking the file…");
    const r = await post("api/place3d", { upload });
    if (!r.ok) return fail(placeWrong(r.body, r.status));
    toast(t("{0} is here: the large panels get it.", placeName(r.body.name)));
    render();
  };
  input.onchange = () => send(input.files[0]);
  const drop = el("div", {
    class: "drop", style: { cursor: "pointer" },
    onclick: (e) => { if (e.target !== input) input.click(); },
    ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
    ondragleave: () => drop.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); send(e.dataTransfer.files[0]); },
  },
  el("span", { class: "big" }, icon("mdi:cube-outline")),
  el("div", { style: { flex: "1", minWidth: "200px" } },
    el("div", {}, place ? t("Drop another place's file here, or click to choose one: it replaces this one.") : t("Drop the place's file here, or click to choose it: one .zip.")),
    el("div", { class: "muted", style: { marginTop: "4px" } }, t("Up to {0}. A file with something wrong in it is refused, and the one here stays.", mb(most)))),
  input);
  return el("div", { class: "box" }, el("h3", { style: { marginTop: "0" } }, t("3D place")),
    el("p", { class: "muted" }, t("On trial, in the Beta only. A 3D button shows on the dashboard and on the Rooms page of 10 and 11 inch panels once a file is here.")),
    ...(place ? [el("div", { class: "row", style: { margin: "10px 0" } }, el("b", {}, placeName(place.name)),
      el("span", { class: "muted" }, t("{0} views, {1} lights, {2}", place.views, place.lights, mb(place.size))),
      el("span", { class: "spacer" }),
      el("button", { class: "danger", onclick: async () => {
        if (!confirm(t("Remove \"{0}\" from the hub and the panels? The file is needed again to put it back.", placeName(place.name)))) return;
        const gone = await api("api/place3d", { method: "DELETE" });
        if (gone.ok) render(); else alert(t("the hub answered {0}", gone.status));
      } }, t("Remove")))] : []),
    ...(place?.icons_missing ? [el("p", { class: "muted" }, t("{0} lights have no icon in the file: a plain one shows.", place.icons_missing))] : []),
    drop, msg, el("p", { class: "muted", style: { margin: "10px 0 0" } },
      t("The file stays out of the project's backup. The links, the icons and the strip are in it, and a newer file of the same place keeps them.")));
}

const placePicture = (place, name) => `api/place3d/picture?sum=${place.sha256.slice(0, 16)}&name=${enc(name)}`;
// A drawn light's icon: the one chosen for it in this view, else its own in the file, else a plain one.
function placeArt(place, light, own, size) {
  const fits = { width: size, height: size, objectFit: "contain", flex: "none" };
  const mdi = (name) => icon(name, { style: { fontSize: `calc(${size} * .8)`, width: size, textAlign: "center", flex: "none" } });
  if (own?.picture) return anyPicture(own.picture, size) || mdi("mdi:lightbulb");
  if (own?.icon) return mdi(validIcon(own.icon) ? own.icon : "mdi:lightbulb");
  if (!light.icon) return mdi("mdi:lightbulb");
  const img = el("img", { src: placePicture(place, light.icon), alt: "", draggable: "false", style: fits });
  img.onerror = () => img.replaceWith(mdi("mdi:lightbulb"));
  return img;
}
// The lights that switch together, as they are linked to one: each group once, by its first light in the file.
function placeGroups(doc, links) {
  const groups = new Map();
  for (const light of doc.lights) {
    const key = links[light.id] || "#" + light.id;
    groups.set(key, [...(groups.get(key) || []), light]);
  }
  return [...groups.values()];
}

// ---- which light of Home Assistant's each drawn light is ----

function placeLinks({ place, doc, set, save }) {
  const groups = placeGroups(doc, set.links);
  const linked = Object.keys(set.links).length;
  const row = (light) => {
    const entity = set.links[light.id];
    const found = entity && S.catalog && entities()[entity];
    const others = (groups.find((g) => g.includes(light)) || []).filter((x) => x !== light);
    return el("div", { class: "scenerow" }, placeArt(place, light, null, "34px"),
      el("div", { class: "grow" }, el("b", {}, placeName(light.name)), " ", el("code", { class: "muted", dir: "ltr" }, light.id),
        entity && !S.catalog ? el("div", { class: "muted" }, el("bdi", { dir: "ltr" }, entity))
          : entity ? el("div", { class: found ? "muted" : "bad" }, !found ? t("{0} is no longer in Home Assistant", entity) : [device(entity).name, ...(device(entity).area ? [" · ", areaNameOf(device(entity).area)] : [])]) : el("div", { class: "muted" }, t("Not linked")),
        others.length ? el("div", { class: "muted" }, icon("mdi:link-variant"), " ", t("One icon with {0}", others.map((x) => placeName(x.name)).join(t(", ")))) : null),
      el("button", { onclick: () => lightSheet(doc, set, light, (id) => save({ links: { [light.id]: id } })) }, entity ? t("Change") : t("Link a light")),
      entity ? el("button", { class: "iconbtn", title: t("Unlink {0}", placeName(light.name)), "aria-label": t("Unlink {0}", placeName(light.name)), onclick: () => save({ links: { [light.id]: null } }) }, icon("mdi:link-variant-off")) : null);
  };
  return [
    el("h3", { style: { marginTop: "0" } }, t("Real lights")),
    optionRow(t("Switch the real lights"), set.real ? t("The place shows each linked light as Home Assistant says it is, and a touch switches it.") : t("On trial: the lights in the picture are for show, and nothing in Home Assistant is switched."),
      toggle(set.real, (real) => {
        if (real && !confirm(t("From now on the picture switches the real lights linked here ({0}), on every 10 and 11 inch panel. Turn it on?", linked))) return;
        save({ real });
      })),
    el("div", { class: "alert" }, icon("mdi:information-outline"), el("div", { class: "tx" },
      t("Every 10 and 11 inch panel shows the place, so each of them controls every light linked here, even with no card of it."))),
    ...doc.lights.map(row),
    el("p", { class: "muted" }, t("You make every link: none is guessed. Link several drawn lights to one real light and they become one icon with one state.")),
    el("p", { class: "muted" }, t("Lights only. A light on a switch or a relay: first show it as a light in Home Assistant (the switch's settings > Show as > Light), then link that light.")),
  ];
}

function lightSheet(doc, set, light, onPick) {
  const search = el("input", { placeholder: t("Search by name or room"), oninput: () => draw() });
  const list = el("ul", { class: "picklist" });
  const drawnBy = (id) => doc.lights.filter((x) => x !== light && set.links[x.id] === id).map((x) => placeName(x.name));
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const shown = (S.catalog?.entities || []).filter((e) => e.entity_id.startsWith("light.")).map((e) => ({ ...device(e.entity_id), room: areaNameOf(e.area_id) }))
      .filter((d) => !q || [d.name, d.room, d.id].some((x) => x.toLowerCase().includes(q)))
      .sort((a, b) => a.room.localeCompare(b.room) || a.name.localeCompare(b.name));
    list.replaceChildren(...(shown.length ? shown.slice(0, 300).map((d) => el("li", { class: set.links[light.id] === d.id ? "on" : "", onclick: () => { closeSheet(); onPick(d.id); } },
      icon(d.icon || "mdi:lightbulb"), el("div", { class: "grow" }, d.name, el("div", { class: "muted small" }, el("bdi", { dir: "ltr" }, d.id)),
        drawnBy(d.id).length ? el("div", { class: "muted small" }, icon("mdi:link-variant"), " ", t("One icon with {0}", drawnBy(d.id).join(t(", ")))) : null),
      el("span", { class: "muted" }, d.room))) : [el("p", { class: "muted" }, S.catalog ? t("No light found.") : S.catalogError || t("Home Assistant does not answer."))]));
  };
  sheet(el("h3", {}, t("Which real light is \"{0}\"?", placeName(light.name))), search, list,
    el("div", { class: "row", style: { marginTop: "12px" } }, el("span", { class: "spacer" }), el("button", { onclick: closeSheet }, t("Cancel"))));
  draw();
  search.focus();
}

// ---- the icons of each view ----

// The buttons' places on a 1280 dp panel on its side, as the panel gives them (place3d/PlaceGeometry.kt): half at
// each side by where the lights are seen, and one moved where it was put, the others as they were. Each: its middle, and its lights' points.
function placeButtons(view, groups, icons, height) {
  const bar = 64, strip = 72, width = 1280;
  const all = groups.map((lights) => {
    const points = lights.map((l) => view.points?.[l.id]).filter(Boolean);
    return { light: lights[0], lights, points, at: icons[lights[0].id]?.at };
  });
  const seen = all.filter((b) => b.points.length).sort((a, b) => a.points[0][0] - b.points[0][0]);
  const half = Math.ceil(seen.length / 2), along = (a, b) => a.points[0][1] - b.points[0][1];
  const sides = [seen.slice(0, half).sort(along), seen.slice(half).sort(along)];
  for (const b of all) if (!b.points.length) (sides[0].length <= sides[1].length ? sides[0] : sides[1]).push(b);
  const cell = Math.min(88, (height - bar - strip) / Math.max(sides[0].length, sides[1].length, 1));
  sides.forEach((side, s) => side.forEach((b, n) => { b.x = s ? width - 52 : 52; b.y = bar + (height - bar - strip - side.length * cell) / 2 + n * cell + 33; }));
  for (const b of all) if (b.at) { b.x = Math.max(52, Math.min(width - 52, b.at[0] * width)); b.y = Math.max(bar + 27, Math.min(height - strip - 45, b.at[1] * height)); }
  return all;
}
// The line from a button to its light, as the panel's: straight on, one bend, then on a slant.
function placeLine(b, [px, py], height) {
  const to = [px * 1280, py * height], edge = 31;
  const across = Math.abs(to[0] - b.x) > edge;
  const k = across ? 0 : 1, from = [b.x, b.y];
  if (!across && Math.abs(to[1] - b.y) <= edge) return "";
  const way = to[k] >= from[k] ? 1 : -1;
  // Under the button is its name.
  from[k] += way * (!across && way > 0 ? edge + 18 : edge);
  const run = Math.max(0, way * (to[k] - from[k]));
  const bend = [...from];
  bend[k] = from[k] + way * Math.max(Math.min(26, run), run - Math.abs(to[1 - k] - from[1 - k]));
  return [from, bend, to].map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ");
}

function placeIcons({ place, doc, set, save, redraw, box }) {
  const view = doc.views.find((v) => v.id === placeAt.view) || doc.views.find((v) => v.id === doc.start) || doc.views[0];
  const icons = set.icons[view.id] || {};
  const height = 1280 * place.picture[1] / place.picture[0];
  const buttons = placeButtons(view, placeGroups(doc, set.links), icons, height);
  const chosen = buttons.find((b) => b.light.id === placeAt.light);
  const name = (b) => icons[b.light.id]?.name || placeName(b.light.name);
  const change = (fields, everywhere) => save({ icons: (everywhere ? doc.views : [view]).map((v) => ({ view: v.id, light: chosen.light.id, ...fields })) });
  const lines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  lines.setAttribute("viewBox", `0 0 1280 ${height}`);
  const drawLines = () => {
    lines.replaceChildren(...buttons.flatMap((b) => b.points.flatMap((p) => {
      const line = document.createElementNS(lines.namespaceURI, "polyline"), dot = document.createElementNS(lines.namespaceURI, "circle");
      line.setAttribute("points", placeLine(b, p, height));
      dot.setAttribute("cx", p[0] * 1280); dot.setAttribute("cy", p[1] * height); dot.setAttribute("r", 5);
      return [line, dot];
    })));
  };
  const put = (node, b) => { node.style.left = b.x / 12.8 + "%"; node.style.top = 100 * b.y / height + "%"; };
  const stage = el("div", { class: "p3s", dir: "ltr", style: { aspectRatio: `${place.picture[0]} / ${place.picture[1]}` } },
    [view.night, ...Object.values(view.layers || {}).map((l) => l.file)].map((f, i) => el("img", { src: placePicture(place, f), alt: "", draggable: "false", class: i ? "lit" : "" })), lines);
  // A finger or the mouse moves an icon; let go, it stays there. A touch alone chooses it.
  const drag = (e, node, b) => {
    if (e.button) return;
    e.preventDefault();
    const area = stage.getBoundingClientRect(), from = [e.clientX, e.clientY], was = [b.x, b.y];
    let moved = false;
    node.setPointerCapture(e.pointerId);
    box.dataset.busy = "1";
    node.onpointermove = (ev) => {
      const dx = ev.clientX - from[0], dy = ev.clientY - from[1];
      if (!moved && Math.hypot(dx, dy) < 6) return;
      moved = true;
      b.x = Math.max(52, Math.min(1280 - 52, was[0] + dx * 1280 / area.width));
      b.y = Math.max(64 + 27, Math.min(height - 72 - 45, was[1] + dy * height / area.height));
      put(node, b);
      drawLines();
    };
    node.onpointerup = node.onpointercancel = (ev) => {
      node.onpointermove = node.onpointerup = node.onpointercancel = null;
      delete box.dataset.busy;
      placeAt = { ...placeAt, view: view.id, light: b.light.id };
      if (moved && ev.type === "pointerup") save({ icons: [{ view: view.id, light: b.light.id, at: [b.x / 1280, b.y / height] }] });
      else redraw();
    };
  };
  for (const b of buttons) {
    const node = el("button", { type: "button", class: "p3b" + (b === chosen ? " on" : ""), title: name(b), "aria-label": t("Icon of {0}", name(b)), onpointerdown: (e) => drag(e, node, b),
      onclick: (e) => { if (!e.detail) { placeAt = { ...placeAt, view: view.id, light: b.light.id }; redraw(); } } },
    el("i", {}, placeArt(place, b.light, icons[b.light.id], "72%")), el("span", {}, name(b)));
    put(node, b);
    stage.append(node);
  }
  drawLines();
  const own = chosen && icons[chosen.light.id];
  const pictures = () => picturePicker("light", null, own?.picture, (picture) => change({ picture }, placeAt.everywhere), "", [t("Home Assistant icons"), "mdi:home-assistant", mdis]);
  const mdis = () => iconPicker(own?.icon, (i) => change({ icon: i }, placeAt.everywhere), "", [t("3D"), "mdi:cube-outline", pictures]);
  const named = chosen && el("input", { value: own?.name || "", maxlength: 60, placeholder: placeName(chosen.light.name),
    onchange: () => change({ name: named.value.trim() || null }, placeAt.everywhere) });
  const placed = buttons.filter((b) => b.at);
  return [
    el("div", { class: "row" }, el("h3", { style: { margin: "0" } }, t("Icons in each view")), el("span", { class: "spacer" }),
      placed.length ? el("button", { onclick: () => save({ icons: placed.map((b) => ({ view: view.id, light: b.light.id, at: null })) }) }, icon("mdi:restore"), t("Automatic places in this view")) : null),
    el("p", { class: "muted" }, t("Drag an icon to a free spot: its line still points at its light. Tap one for its name and picture.")),
    chips(doc.views.map((v) => [v.id, placeName(v.name)]), view.id, (id) => { placeAt = { ...placeAt, view: id }; redraw(); }),
    stage,
    chosen ? el("div", { class: "p3e" },
      el("div", { class: "row" }, placeArt(place, chosen.light, own, "44px"), el("b", {}, name(chosen)),
        chosen.lights.length > 1 ? el("span", { class: "muted" }, t("One icon for {0}", chosen.lights.map((l) => placeName(l.name)).join(t(", ")))) : null),
      field(t("Name on the panel"), named),
      field(t("Icon"), el("div", { class: "chips" },
        el("span", { class: "chip" + (own?.picture ? " on" : ""), onclick: pictures }, icon("mdi:cube-outline"), t("3D")),
        el("span", { class: "chip" + (own?.icon ? " on" : ""), onclick: mdis }, icon("mdi:home-assistant"), t("Home Assistant icons")),
        own?.picture || own?.icon ? el("span", { class: "chip", onclick: () => change({ picture: null, icon: null }, placeAt.everywhere) }, icon("mdi:restore"), t("As in the file")) : null)),
      optionRow(t("Name and icon in every view"), t("Off: in this view alone. Its place is always this view's."), toggle(placeAt.everywhere, (on) => { placeAt = { ...placeAt, everywhere: on }; redraw(); })),
      own?.at ? el("button", { onclick: () => change({ at: null }) }, icon("mdi:restore"), t("Automatic place")) : null) : null,
  ];
}

// ---- the views named at the bottom ----

function placeStrip({ doc, set, save, redraw, box }) {
  const all = doc.views.map((v) => v.id);
  const now = set.strip || (doc.strip?.length ? doc.strip : all);
  const name = (id) => placeName(doc.views.find((v) => v.id === id).name);
  const left = all.filter((id) => !now.includes(id));
  return [
    el("div", { class: "row" }, el("h3", { style: { margin: "0" } }, t("Places in the bottom strip")), el("span", { class: "spacer" }),
      set.strip ? el("button", { onclick: () => save({ strip: null }) }, icon("mdi:restore"), t("As in the file")) : null),
    el("p", { class: "muted" }, now.length ? t("Drag the dots to change the order.") : t("The strip is empty: the panel shows none. A touch on the picture still goes from place to place.")),
    el("div", { class: "mnl" }, now.map((id, i) => el("div", { class: "mnr" },
      el("button", { class: "mng", disabled: now.length < 2, "aria-label": t("Move {0}", name(id)), onpointerdown: (e) => dragRows(e, box, i, (to) => (to === i ? redraw() : save({ strip: movedTo(now, i, to) }))),
        onkeydown: (e) => {
          const to = i + (e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0);
          if (to === i || to < 0 || to >= now.length) return;
          e.preventDefault();
          save({ strip: movedTo(now, i, to) }).then(() => box.querySelectorAll(".mng:first-child")[to]?.focus());
        } }, icon("mdi:drag-vertical")),
      el("span", { class: "muted", style: { textAlign: "center" } }, i + 1), el("b", {}, name(id)),
      el("button", { class: "mng", "aria-label": t("Remove {0}", name(id)), onclick: () => save({ strip: now.filter((x) => x !== id) }) }, icon("mdi:close"))))),
    left.length ? el("div", { class: "chips", style: { marginTop: "12px" } }, left.map((id) => el("span", { class: "chip", onclick: () => save({ strip: [...now, id] }) }, icon("mdi:plus"), name(id)))) : null,
  ];
}

// ---------- other apps on the panels (packages.py, docs/kiosk-plan.md K6) ----------

const PKG_OPTIONS = () => [
  ["block_uninstall", t("Block removal"), t("No one can uninstall it from the panel.")],
  ["grant", t("Grant its permissions"), t("Camera, microphone… granted with no question on the panel. Off: Android asks.")],
  ["hidden", t("Hidden"), t("As if not installed. Its data stays.")],
  ["suspended", t("Suspended"), t("Shown, but it does not open.")],
];
const PKG_WAY = ["pending", "downloading", "installing", "waiting", "confirm", "updating", "removing"];
const PKG_NOT = ["failed", "old_app", "not_owner", "not_allowed"];
const mb = (n) => (n >= 1e6 ? Math.round(n / 1e6) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB");

// How an app is on a panel, from what the panel said (or what the hub knows without it).
function pkgState(a, on) {
  if (a.remove) return on.state === "absent" ? "absent" : "removing";
  if (on.state === "installed" && a.version_code && (on.version_code || 0) < a.version_code) return "updating";
  return on.state;
}
function pkgStateText(a, on, p) {
  const st = pkgState(a, on);
  const details = { signature: t("signed with another key"), android: t("needs a newer Android"), download: t("not downloaded"),
    install: t("Android refused it"), not_owner: t("not the Android device owner"),
    not_allowed: t("the panel app may not install apps"), abi: t("no file for its processor"), cancelled: t("declined on the panel. Turn Installed off and on to ask again") };
  const text = {
    installed: t("Installed, {0}", on.version_name || ""),
    updating: t("Installed {0}: the new version is on its way", on.version_name || ""),
    absent: a.remove ? t("Removed") : t("Not on this panel"),
    removing: p?.online ? t("Being removed") : t("Removed when the panel connects"),
    pending: p?.online ? t("Being installed") : t("Installed when the panel connects"),
    downloading: t("Downloading"),
    installing: t("Installing"),
    waiting: on.detail === "remote" ? t("Waits for the local network") : t("Waits until the panel is free"),
    confirm: t("Waiting for a tap on the panel"),
    failed: t("Not installed: {0}", details[on.detail] || on.detail || "?"),
    old_app: t("Update the panel app first"),
    not_owner: t("Not the Android device owner: not installed"),
    not_allowed: t("Not installed: allow Install unknown apps for the panel app"),
  }[st] || st;
  const color = st === "installed" || st === "absent" ? "var(--ok)" : PKG_NOT.includes(st) ? "var(--danger)" : "var(--accent)";
  return { st, text, color };
}

async function loadPackages() {
  const r = await api("api/packages");
  if (r.ok) S.packages = r.body;
  return r.ok;
}

function managedApps(body) {
  if (!S.packages) { loadPackages().then(render); return; }
  S.openPkg = S.openPkg || new Set();
  const list = el("div", { class: "pkglist" });
  const search = el("input", { placeholder: t("Search apps"), value: S.pkgQuery || "", style: { width: "100%", margin: "10px 0" },
    oninput: () => { S.pkgQuery = search.value; draw(); } });
  const draw = () => {
    const q = (S.pkgQuery || "").trim().toLowerCase();
    const shown = S.packages.apps.filter((a) => !q || a.package.toLowerCase().includes(q) || pkgName(a).toLowerCase().includes(q));
    // Apps being added from a repository, not in the list yet; or not added, and why.
    const adding = (S.packages.jobs || []).filter((j) => !S.packages.apps.some((a) => a.package === j.key && !a.remove));
    const updates = S.packages.apps.filter((a) => a.update && !a.remove).length;
    tools.replaceChildren(...(updates > 1 ? [el("button", { class: "solid", onclick: async () => {
      await post("api/packages/update_all");
      await loadPackages();
      draw();
    } }, icon("mdi:update"), " ", t("Update all ({0})", updates))] : []));
    list.replaceChildren(...adding.map(jobLine), ...(shown.length ? shown.map(packageBox)
      : [el("p", { class: "muted" }, q ? t("No app found.") : t("No app in the library yet. Add one from a repository or as a file, or manage an app the panels have already."))]));
  };
  const tools = el("div", { class: "row" });
  const count = S.packages.apps.length;
  body.append(
    el("div", { class: "box" }, el("div", { class: "row" }, el("h3", { style: { margin: "0" } }, t("App library")), el("span", { class: "spacer" }), tools),
      el("p", { class: "muted", style: { margin: "0" } }, count === 1 ? t("1 app. Each panel picks which of them it has, in its Settings > Apps.")
        : t("{0} apps. Each panel picks which of them it has, in its Settings > Apps.", count)),
      search, list,
      el("p", { class: "muted", style: { margin: "10px 0 0" } }, icon("mdi:information-outline"), " ",
        t("One update reaches every panel that has the app. Where the panel app is Android's device owner, apps install with no tap; on other panels, someone confirms each install or update on the panel."))),
    addAppBox());
  draw();
  // The panels' word comes as they work: the list follows it while it is open.
  let seen = JSON.stringify(S.packages);
  const timer = setInterval(async () => {
    if (!list.isConnected) return clearInterval(timer);
    if (list.contains(document.activeElement) || !(await loadPackages())) return;
    const now = JSON.stringify(S.packages);
    if (now !== seen) { seen = now; draw(); }
  }, 3000);
}

function addAppBox() {
  const msg = el("div", { class: "msg" });
  const input = el("input", { type: "file", id: "appFiles", multiple: true, accept: ".apk,.apks,.xapk", hidden: true });
  const send = async (files) => {
    if (!files.length) return;
    const fail = (why) => { msg.className = "msg error"; msg.textContent = t("Not added: ") + why; };
    msg.className = "msg";
    let upload;
    try {
      upload = await sendParts(files, (share) => { msg.textContent = t("Sending… {0}%", Math.round(100 * share)); });
    } catch (e) { return fail(e.message); }
    msg.textContent = t("Reading the app…");
    const r = await post("api/packages", { upload, names: files.map((f) => f.name) });
    if (!r.ok) return fail(r.body?.error || r.status);
    S.openPkg.add(r.body.package);
    await loadPackages();
    toast(t("{0} added: its panels get it.", r.body.package));
    render();
  };
  input.onchange = () => send([...input.files]);
  const drop = el("div", {
    class: "drop",
    style: { cursor: "pointer" },
    onclick: (e) => { if (e.target !== input) input.click(); },
    ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
    ondragleave: () => drop.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); send([...e.dataTransfer.files]); },
  },
  el("span", { class: "big" }, icon("mdi:package-variant")),
  el("div", { style: { flex: "1", minWidth: "200px" } },
    el("div", {}, t("Drop an app file here, or click to choose one: an .apk, several split .apk files of one app, or an .apks / .xapk bundle.")),
    el("div", { class: "muted", style: { marginTop: "4px" } },
      t("Up to {0}. A newer version of an app here replaces it, and its panels update. An older one is refused.", mb(S.packages.max_size)))),
  input);
  // An app the panels have already (a vendor's): managed for its options, nothing installed.
  const managed = new Set(S.packages.apps.map((a) => a.package));
  const others = Object.entries(S.packages.names).filter(([pkg]) => !managed.has(pkg)).sort((a, b) => a[1].localeCompare(b[1]));
  const pick = selectEl([["", t("— Choose —")], ...others.map(([pkg, label]) => [pkg, `${label} (${pkg})`])], "");
  return el("div", { class: "box" }, el("h3", {}, t("Add an app file")), drop,
    el("p", { class: "muted", style: { margin: "10px 0 0" } },
      t("The files stay out of the project's backup.")),
    msg,
    others.length ? el("div", { class: "row", style: { marginTop: "12px" } },
      el("span", { class: "muted" }, t("Or manage an app the panels have already:")), pick,
      el("button", { onclick: async () => {
        if (!pick.value) return;
        const r = await post("api/packages/manage", { package: pick.value });
        if (!r.ok) { alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
        S.openPkg.add(pick.value);
        await loadPackages();
        render();
      } }, t("Manage"))) : null);
}

function packageBox(a) {
  const panels = S.overview.panels;
  const name = pkgName(a);
  const open = S.openPkg.has(a.package);
  const job = (S.packages.jobs || []).find((j) => j.key === a.package);
  const states = Object.entries(a.on).map(([pid, on]) => pkgStateText(a, on, panels.find((p) => p.id === pid)));
  const count = (pred) => states.filter((s) => pred(s.st)).length;
  const ok = count((s) => s === "installed");
  const way = count((s) => PKG_WAY.includes(s));
  const not = count((s) => PKG_NOT.includes(s));
  // From a repository: on the panels picked for it only, never "all"; none until they are picked.
  const picked = !!a.source;
  const unpicked = picked && !a.remove && !(a.panels || []).length;
  const facts = a.managed_only ? [a.package, t("already on the panels")]
    : [a.package, a.version_name && `${a.version_name} (${a.version_code})`, a.files && t("{0} files", a.files), a.size && mb(a.size),
      a.min_sdk && t("Android API {0}+", a.min_sdk), a.abis?.length && a.abis.join(", ")];
  const head = el("div", { class: "app-head", style: { cursor: "pointer" }, onclick: () => {
    if (open) S.openPkg.delete(a.package); else S.openPkg.add(a.package);
    render();
  } },
  el("div", { class: "app-icon" }, icon(a.remove ? "mdi:delete-clock-outline" : "mdi:android")),
  el("div", { style: { flex: "1", minWidth: "0" } }, el("div", { style: { fontWeight: "600" } }, name, " ", sourcePill(a.source)),
    el("div", { class: "pkg" }, facts.filter(Boolean).join(" · "))),
  job ? jobState(job) : a.update && !a.remove ? el("span", { class: "row", style: { gap: "8px" } },
    el("span", { class: "pill bl" }, t("New version {0}", a.update.version_name)),
    el("button", { class: "solid", onclick: async (e) => {
      e.stopPropagation();
      const r = await post(`api/packages/${enc(a.package)}/update`);
      if (!r.ok) { alert(t("Not updated: ") + (r.body?.error || r.status)); return; }
      await loadPackages();
      render();
    } }, t("Update"))) : null,
  !open && !job && !a.update && unpicked ? el("button", { class: "solid", onclick: (e) => {
    e.stopPropagation();
    S.openPkg.add(a.package);
    render();
  } }, icon("mdi:tablet-dashboard"), " ", t("Choose panels")) : null,
  el("div", { class: "sum" },
    unpicked ? el("span", { class: "muted" }, "○ ", t("On no panel yet")) : null,
    a.missing ? el("span", { style: { color: "var(--danger)" } }, "● ", t("The file is not here: send it again")) : null,
    ok ? el("span", { style: { color: "var(--ok)" } }, "● ", t("{0} installed", ok)) : null,
    way ? el("span", { style: { color: "var(--accent)" } }, "● ", a.remove ? t("Being removed") : t("{0} on its way", way)) : null,
    not ? el("span", { style: { color: "var(--danger)" } }, "● ", t("{0} not possible", not)) : null),
  icon(open ? "mdi:chevron-up" : "mdi:chevron-down", { class: "foldicon" }));
  if (!open) return el("div", { class: "box" }, head);

  // Its panels: all (those added later too), or chosen ones. An app from a repository: chosen ones only.
  let chosen = a.panels === null && !picked ? null : new Set(a.panels || []);
  const opts = { ...a.options };
  const chips = el("div", { class: "chips" });
  const drawChips = () => chips.replaceChildren(
    ...(picked ? [] : [el("span", { class: "chip" + (chosen === null ? " on" : ""), onclick: () => { chosen = chosen === null ? new Set() : null; drawChips(); } }, t("All panels"))]),
    ...panels.map((p) => el("span", { class: "chip" + (chosen === null || chosen.has(p.id) ? " on" : ""), onclick: () => {
      if (chosen === null) chosen = new Set(panels.map((x) => x.id));
      if (chosen.has(p.id)) chosen.delete(p.id); else chosen.add(p.id);
      drawChips();
    } }, p.name)));
  drawChips();
  const rows = Object.entries(a.on).map(([pid, on]) => {
    const p = panels.find((x) => x.id === pid);
    const s = pkgStateText(a, on, p);
    return el("tr", {}, el("td", {}, p?.name || pid), el("td", {}, stateLine(s.color, s.text)),
      el("td", { style: { textAlign: "end" } }, s.st === "not_owner" && p
        ? el("button", { onclick: () => provisionSheet({ name: p.name, owner: true }) }, icon("mdi:usb-port"), " ", t("Make it the device owner over adb")) : null));
  });
  const optBox = el("div");
  const drawOpts = () => optBox.replaceChildren(...PKG_OPTIONS().map(([k, label, note]) =>
    optionRow(label, note, toggle(opts[k], (v) => { opts[k] = v; drawOpts(); }))));
  drawOpts();
  const msg = el("div", { class: "msg" });
  const path = `api/packages/${enc(a.package)}`;
  const forget = async () => { await api(path, { method: "DELETE" }); await loadPackages(); render(); };
  const foot = a.remove
    ? el("div", { class: "row", style: { marginTop: "14px" } },
      el("span", { class: "muted" }, t("Dropped from this list once each panel says it is gone.")), el("span", { class: "spacer" }),
      el("button", { onclick: forget }, t("Stop waiting")))
    : el("div", { class: "row", style: { marginTop: "14px" } },
      el("button", { class: "solid", onclick: async () => {
        const r = await put(path, { panels: chosen === null ? null : [...chosen], options: opts });
        if (!r.ok) { msg.className = "msg error"; msg.textContent = t("Not saved: ") + (r.body?.error || r.status); return; }
        await loadPackages();
        toast(picked ? t("Saved: the panels picked install it.") : t("Saved: its panels get it."));
        render();
      } }, t("Save")),
      el("span", { class: "spacer" }),
      el("button", { onclick: () => {
        if (confirm(t("Stop managing {0}? It stays on its panels as it is, and its options there are undone.", name))) forget();
      } }, t("Stop managing")),
      a.managed_only ? null : el("button", { class: "danger", onclick: async () => {
        const names = Object.keys(a.on).map((pid) => panels.find((p) => p.id === pid)?.name || pid).join(", ");
        if (!confirm(t("Remove {0} from these panels, with its data? {1}", name, names || "—"))) return;
        await post(`${path}/remove`);
        await loadPackages();
        render();
      } }, icon("mdi:delete-outline"), " ", t("Remove from panels")));
  return el("div", { class: "box" }, head,
    a.remove ? null : el("div", { class: "sec" }, a.managed_only ? t("Panels") : t("Install on")),
    a.remove ? null : chips,
    a.remove ? null : el("p", { class: "muted", style: { margin: "6px 0 0" } }, picked
      ? t("Pick the panels to install it on, then Save. Only these install it, and its updates reach only them. A panel taken out keeps the app as it is.")
      : t("A panel taken out keeps the app as it is.")),
    el("div", { class: "sec" }, t("On each panel")),
    rows.length ? el("table", {}, el("tr", {}, el("th", {}, t("Panel")), el("th", {}, t("State")), el("th", {})), ...rows)
      : el("p", { class: "muted" }, t("On no panel.")),
    a.remove ? null : el("div", { class: "sec" }, t("On its panels")),
    a.remove ? null : optBox,
    foot, msg);
}

// ---------- apps from a repository: F-Droid and GitHub (repos.py, docs/app-repos-plan.md) ----------

function pkgName(a) { return S.packages.names[a.package] || a.source?.name || a.package; }
function sourcePill(src) {
  if (!src) return null;
  return el("span", { class: "pill n", title: src.repo || "" }, icon(src.kind === "github" ? "mdi:github" : "mdi:android"),
    src.kind === "github" ? "GitHub" : "F-Droid");
}
// A download from a repository: how far, or why it was not added.
function jobState(j) {
  if (j.state === "failed") {
    return el("span", { class: "row", style: { gap: "8px" } }, el("span", { class: "pill b" }, t("Not added: {0}", j.error || "?")),
      el("button", { onclick: async (e) => {
        e.stopPropagation();
        await post("api/repos/jobs/dismiss", { key: j.key });
        await loadPackages();
        render();
      } }, t("Dismiss")));
  }
  return el("span", { class: "pill bl" }, icon("mdi:download"), j.total ? t("Downloading… {0}%", Math.round(100 * j.done / j.total)) : t("Downloading…"));
}
function jobLine(j) {
  return el("div", { class: "box" }, el("div", { class: "app-head" }, el("div", { class: "app-icon" }, icon("mdi:package-down")),
    el("div", { style: { flex: "1", minWidth: "0", fontWeight: "600" } }, j.label), jobState(j)));
}

// The one Add from a repository dialog: its Apps (search, add) and its Repositories (F-Droid,
// GitHub by link, the token).
function repoSheet(tab) {
  const st = { tab: tab || "apps", source: "all", q: "", repos: null, fdroid: null };
  const body = el("div");
  const tabsEl = el("div", { class: "tabs", style: { margin: "12px 0 4px" } });
  const draw = () => {
    tabsEl.replaceChildren(...[["apps", t("Apps"), "mdi:apps"], ["repos", t("Repositories"), "mdi:source-repository"]].map(([id, label, ic]) =>
      el("button", { class: st.tab === id ? "active" : "", onclick: () => { st.tab = id; draw(); } }, icon(ic), label)));
    if (!st.repos) { body.replaceChildren(el("p", { class: "muted" }, t("Loading…"))); return; }
    body.replaceChildren(...(st.tab === "apps" ? repoApps() : repoList()));
  };
  const loadRepos = async () => { const r = await api("api/repos"); if (r.ok) st.repos = r.body; return r.ok; };
  let asked = 0;
  const loadFdroid = async () => {
    if (!st.repos?.fdroid.enabled) { st.fdroid = null; return; }
    const n = ++asked;
    const r = await api("api/repos/fdroid/apps?q=" + encodeURIComponent(st.q));
    if (n === asked) st.fdroid = r.ok ? r.body : { state: "error", error: r.body?.error || String(r.status), apps: [] };
  };
  const inLib = (pkg) => S.packages?.apps.some((a) => a.package === pkg && !a.remove);
  const jobOf = (key) => (S.packages?.jobs || []).find((j) => j.key === key);
  const add = async (kind, ref) => {
    const r = await post("api/repos/add", { kind, ref });
    if (!r.ok) { alert(t("Not added: ") + (r.body?.error || r.status)); return; }
    if (kind === "fdroid") S.openPkg.add(ref);
    toast(t("Into the library only: no panel gets it until you choose its panels there."));
    await loadPackages();
    draw();
  };
  const action = (key, pkg, kind, ref) => {
    const j = jobOf(key);
    if (j) return jobState(j);
    if (pkg && inLib(pkg)) return el("span", { class: "pill ok" }, icon("mdi:check"), t("In the library"));
    return el("button", { class: "solid", onclick: () => add(kind, ref) }, icon("mdi:plus"), " ", t("Add to library"));
  };
  const row = (ic, name, sub, tag, act) => el("div", { class: "optrow" },
    el("div", { class: "lbl", style: { display: "flex", gap: "10px", alignItems: "center" } },
      el("span", { class: "app-icon" }, icon(ic)),
      el("div", { style: { minWidth: "0" } }, el("div", { style: { fontWeight: "600" } }, name, " ", tag), el("div", { class: "note" }, sub))),
    act);

  function repoApps() {
    const search = el("input", { placeholder: t("Search apps"), value: st.q, style: { width: "100%" } });
    let timer;
    search.oninput = () => {
      st.q = search.value;
      clearTimeout(timer);
      timer = setTimeout(async () => { await loadFdroid(); drawList(); }, 300);
    };
    const list = el("div");
    const drawList = () => {
      const q = st.q.trim().toLowerCase();
      const rows = [];
      if (st.source !== "fdroid") {
        for (const g of st.repos.github) {
          if (q && !g.repo.toLowerCase().includes(q)) continue;
          const rel = g.release;
          // What its latest release is, before it is added: its .apk files decide which package it is.
          const lib = S.packages?.apps.find((a) => a.source?.repo === g.repo && !a.remove);
          rows.push(row("mdi:github", g.repo.split("/")[1], rel ? [g.repo, rel.tag, t("{0} .apk files", rel.apks.length)].join(" · ") : g.error || g.repo,
            sourcePill({ kind: "github" }),
            g.error && !rel ? el("span", { class: "pill b" }, t("Not read")) : lib ? action(lib.package, lib.package)
              : jobOf("github:" + g.repo) ? jobState(jobOf("github:" + g.repo)) : action("github:" + g.repo, null, "github", g.repo)));
        }
      }
      if (st.source !== "github") {
        const f = st.fdroid;
        if (!st.repos.fdroid.enabled) rows.push(el("p", { class: "muted" }, t("F-Droid is turned off under Repositories.")));
        else if (!f || f.state === "loading" || (f.state === "idle" && !f.apps.length)) rows.push(el("p", { class: "muted" }, icon("mdi:timer-sand"), " ",
          t("Reading F-Droid's list of apps. The first time takes a minute; then it is kept for a day.")));
        else if (f.error && !f.apps.length) rows.push(el("p", { class: "msg error" }, f.error));
        else {
          for (const a of f.apps) {
            rows.push(row("mdi:android", a.name, [a.summary, a.package, a.version_name].filter(Boolean).join(" · "), sourcePill({ kind: "fdroid" }),
              action(a.package, a.package, "fdroid", a.package)));
          }
          if (f.total > f.apps.length) rows.push(el("p", { class: "muted" }, t("{0} more: search to narrow it.", f.total - f.apps.length)));
        }
      }
      list.replaceChildren(...(rows.length ? rows : [el("p", { class: "muted" }, q ? t("No app found.")
        : t("No repository yet: add one under Repositories."))]));
    };
    drawList();
    st.drawList = drawList;
    return [
      el("div", { class: "row", style: { margin: "10px 0" } }, chips([["all", t("All")], ["fdroid", "F-Droid"], ["github", t("GitHub Releases")]],
        st.source, (v) => { st.source = v; draw(); })),
      search, list,
    ];
  }

  function repoList() {
    const msg = el("div", { class: "msg" });
    const link = el("input", { placeholder: "https://github.com/owner/app", style: { flex: "1", minWidth: "200px" } });
    const addRepo = async () => {
      if (!link.value.trim()) return;
      msg.className = "msg";
      msg.textContent = t("Reading its latest release…");
      const r = await post("api/repos/github", { link: link.value.trim() });
      if (!r.ok) { msg.className = "msg error"; msg.textContent = t("Not added: ") + (r.body?.error || r.status); return; }
      st.repos = r.body;
      toast(t("Repository added: its app is under Apps."));
      draw();
    };
    const token = el("input", { type: "password", autocomplete: "off", placeholder: st.repos.token_set ? t("A token is set") : t("Optional") , style: { flex: "1", minWidth: "200px" } });
    const saveToken = async (value) => {
      const r = await put("api/repos/token", { token: value });
      if (!r.ok) { alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
      st.repos = r.body;
      toast(value ? t("Token saved.") : t("Token cleared."));
      draw();
    };
    const f = st.repos.fdroid;
    const checked = st.repos.checked ? new Date(st.repos.checked * 1000).toLocaleString(LANG + "-u-nu-latn", { dateStyle: "medium", timeStyle: "short" }) : null;
    return [
      row("mdi:android", "F-Droid", ["f-droid.org", f.count != null ? t("{0} apps", f.count) : null, f.error].filter(Boolean).join(" · "), null,
        toggle(f.enabled, async (v) => { const r = await put("api/repos/fdroid", { enabled: v }); if (r.ok) { st.repos = r.body; await loadFdroid(); draw(); } })),
      ...st.repos.github.map((g) => row("mdi:github", g.repo,
        [g.release ? t("Latest release {0}", g.release.tag) : null, g.error].filter(Boolean).join(" · "), null,
        el("button", { onclick: async () => {
          if (!confirm(t("Remove {0} from the repositories? Its app stays in the library, with no updates from it.", g.repo))) return;
          const [owner, name] = g.repo.split("/");
          const r = await api(`api/repos/github/${enc(owner)}/${enc(name)}`, { method: "DELETE" });
          if (r.ok) { st.repos = r.body; draw(); }
        } }, t("Remove")))),
      el("div", { class: "sec" }, t("Add a GitHub repository")),
      el("p", { class: "muted", style: { margin: "0 0 8px" } }, t("Its link, as on GitHub. The add-on reads its latest release and takes the .apk that fits each panel's processor.")),
      el("div", { class: "row" }, link, el("button", { class: "solid", onclick: addRepo }, t("Add a repository"))), msg,
      el("div", { class: "sec" }, t("GitHub token")),
      el("p", { class: "muted", style: { margin: "0 0 8px" } }, t("Optional. Without one GitHub answers 60 requests an hour, enough for a few repositories. Kept out of the backup, and never shown again.")),
      el("div", { class: "row" }, token,
        el("button", { onclick: () => { if (token.value.trim()) saveToken(token.value.trim()); } }, t("Save")),
        st.repos.token_set ? el("button", { onclick: () => saveToken(null) }, t("Clear")) : null),
      el("div", { class: "sec" }, t("Updates")),
      el("div", { class: "row" }, el("span", { class: "muted", style: { flex: "1" } },
        t("Checked every 6 hours. A newer version shows in the library with Update, and is downloaded only then; the panels that have the app install it, and no other."),
        checked ? " " + t("Last checked {0}.", checked) : ""),
      el("button", { onclick: async (e) => {
        e.target.disabled = true;
        const r = await post("api/repos/check");
        if (r.ok) st.repos = r.body;
        await loadPackages();
        draw();
      } }, icon("mdi:refresh"), " ", t("Check now"))),
    ];
  }

  sheet(el("div", { class: "row" }, el("h3", { style: { margin: "0" } }, t("Add from a repository")), el("span", { class: "spacer" }),
    el("button", { class: "quiet", title: t("Close"), onclick: closeSheet }, icon("mdi:close"))),
  el("div", { class: "alert", style: { marginTop: "10px" } }, icon("mdi:shield-alert-outline"),
    el("div", { class: "tx" }, t("Apps from added repositories are not checked by us. Add only what you trust: they run on the panels."))),
  el("p", { class: "muted", style: { margin: "10px 0 0" } }, icon("mdi:information-outline"), " ",
    t("Add to library puts the app in the library only: no panel gets it. Then choose its panels in the library, and only those install it.")),
  tabsEl, body);
  $("veil").onclick = () => { closeSheet(); render(); };
  draw();
  (async () => {
    await loadRepos();
    await loadFdroid();
    draw();
  })();
  // F-Droid's list being read, and downloads under way: followed while the dialog is open.
  const timer = setInterval(async () => {
    if (!body.isConnected) { clearInterval(timer); return; }
    if (body.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;
    const waiting = st.fdroid && (st.fdroid.state === "loading" || st.fdroid.state === "idle");
    const jobs = (S.packages?.jobs || []).length;
    if (!waiting && !jobs) return;
    await loadPackages();
    if (waiting) await loadFdroid();
    draw();
  }, 2500);
}

function projectGeneral(body) {
  const site = S.site;
  const name = el("input", { value: site.name || "" });
  body.append(
    el("div", { class: "box" }, el("h3", {}, t("Project")),
      el("div", { class: "form" }, el("label", {}, t("Project name")), name),
      el("div", { class: "row", style: { marginTop: "14px" } }, el("button", { class: "solid", onclick: async () => {
        const r = await putSettings("api/site", { name: name.value.trim() }, site, loadSite);
        if (!r.ok) { if (refused(r)) alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
        S.site = r.body; toast(t("Saved, and on every online panel.")); render();
      } }, t("Save")))),
    integrationBox(),
    backupBox(),
  );
}

// A section of the settings every panel takes, unless it has its own.
function projectSettingsBox(section) {
  const site = S.site;
  const fields = settingRows(section, site.defaults || {}, BUILT_IN, t("Default"), false);
  return el("div", { class: "box" }, el("h3", {}, SECTION_TITLES()[section]),
    el("p", { class: "muted" }, t("For every panel. A panel may have its own, in its settings.")),
    section === "lock" ? ownersLine() : null,
    fields.rows,
    el("div", { class: "row", style: { marginTop: "14px" } }, el("button", { class: "solid", onclick: async () => {
      // The floors' names and icons are not on this form: the hub keeps them.
      const r = await putSettings("api/site", { defaults: withSection(site.defaults, section, fields.read()) }, site, loadSite);
      if (!r.ok) { if (refused(r)) alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
      S.site = r.body; toast(t("Saved, and on every online panel.")); render();
    } }, t("Save"))));
}

// How many panels the full lock applies to: those that reported, and are the device owner.
function ownersLine() {
  const known = S.overview.panels.filter((p) => p.app?.version_name);
  if (!known.length) return null;
  const owners = known.filter((p) => p.app.device_owner).length;
  return el("div", { class: "row", style: { justifyContent: "space-between", marginBottom: "8px" } },
    stateLine(owners === known.length ? "var(--ok)" : "var(--muted)",
      t("{0} of {1} panels are Android's device owner: the full lock applies there.", owners, known.length)),
    owners < known.length ? el("button", { onclick: () => provisionSheet({ owner: true }) }, icon("mdi:usb-port"), " ", t("Set up a panel over adb")) : null);
}

function projectPins() {
  const site = S.site;
  const reload = async () => { await loadSite(); await loadOverview(); render(); };
  return el("div", { class: "box" }, el("h3", {}, t("PINs")),
    el("p", { class: "muted" }, t("The installer PIN gives every local permission on a panel; the user PIN gives what each panel's permissions allow. Panels only get them hashed, and they work offline.")),
    pinHint(),
    pinRow(t("Installer PIN"), site.installer_pin_set, site.installer_pin_set ? t("● Set") : t("○ Not set"),
      async (pin) => { await post("api/site/pin", { role: "installer", pin }); reload(); },
      async () => { if (confirm(t("Remove the installer PIN? The panels' settings become open."))) { await post("api/site/pin", { role: "installer", pin: null }); reload(); } }, t("Remove")),
    pinRow(t("User PIN"), site.user_pin_set, site.user_pin_set ? t("● Set") : t("○ Not set"),
      async (pin) => { await post("api/site/pin", { role: "user", pin }); reload(); },
      async () => { await post("api/site/pin", { role: "user", pin: null }); reload(); }, t("Remove")));
}

// The project in one file (backup.py): exported, or restored in place of this one.
function backupBox() {
  const file = el("input", { type: "file", accept: ".zip,application/zip", style: { display: "none" } });
  file.onchange = async () => {
    const chosen = file.files[0];
    file.value = "";
    if (!chosen || !confirm(t("Restore {0}? It replaces every panel, layout and setting of this hub. The project here now is kept as before-import.zip.", chosen.name))) return;
    const r = await api("api/backup", { method: "POST", headers: { "Content-Type": "application/zip" }, body: chosen });
    if (!r.ok) { alert(t("Not restored: ") + (r.body?.error || r.status)); return; }
    toast(t("Restored: {0} panels, {1} layouts.", r.body.panels, r.body.layouts));
    S.site = null;
    S.editor = {};
    await loadOverview();
    render();
  };
  return el("div", { class: "box" }, el("h3", {}, t("Backup")),
    el("p", { class: "muted" }, t("The whole project in one file. Restored here or on a new hub, its panels stay paired. It holds the doors' passwords: keep it safe.")),
    el("div", { class: "row" },
      el("button", { onclick: () => { window.location.href = "api/backup"; } }, t("Export the project")),
      el("button", { onclick: () => file.click() }, t("Import a project…")), file));
}

// AirPlay: each panel an AirPlay speaker on the home network, named after it (off until turned
// on), with its own password if wanted; what plays shows on its media_player in HA.
let airplay = null;
// A state's text in a pill: the pill's colour says what the dot did.
const stateText = (s) => String(s).replace(/^[●○…]\s*/, "");
async function renderAirPlay(view) {
  if (!airplay) {
    view.append(el("p", { class: "muted" }, t("Loading…")));
    const r = await api("api/airplay");
    airplay = r.ok ? r.body : { error: r.status };
    render();
    return;
  }
  if (airplay.error) { view.append(el("p", { class: "muted" }, t("Not available"))); return; }
  const save = async (pid, changes) => {
    const r = await put(`api/airplay/${enc(pid)}`, changes);
    if (!r.ok) { alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
    airplay = r.body; render();
  };
  const states = { off: t("○ Off"), unavailable: t("○ Not installed in this add-on"), starting: t("… Starting"),
    ready: t("● Ready"), playing: t("● Playing"), paused: t("● Paused") };
  const box = el("div", { class: "box" }, el("h3", {}, "AirPlay"),
    el("p", { class: "muted" }, t("Each panel turned on here is an AirPlay speaker named after it, for iPhones, iPads and Macs on the home network (announced there only). Its sound goes from the add-on to the panel, and its media_player in Home Assistant shows what plays. Home Assistant's own sounds come first.")));
  if (!airplay.panels.length) box.append(el("p", { class: "muted" }, t("No panels yet.")));
  for (const p of airplay.panels) {
    const on = el("input", { type: "checkbox", checked: p.enabled, onchange: () => save(p.id, { enabled: on.checked }) });
    // Only whether a password is set comes back: a new one is typed after Set or Change.
    const password = el("input", { type: "password", autocomplete: "new-password" });
    const editor = el("div", { class: "row", style: { marginTop: "6px", display: "none" } },
      el("label", {}, t("AirPlay password")), password,
      el("button", { class: "solid", onclick: () => { if (password.value) save(p.id, { password: password.value }); } }, t("Save")),
      el("button", { onclick: () => { password.value = ""; editor.style.display = "none"; } }, t("Cancel")));
    box.append(el("div", { class: "request" },
      el("div", { class: "row" }, el("label", { class: "row grow" }, on, el("strong", {}, p.name)),
        el("span", { class: "pill " + ({ ready: "ok", playing: "ok", paused: "ok", unavailable: "b" }[p.state] || "n") }, stateText(states[p.state] || p.state))),
      el("div", { class: "row", style: { marginTop: "6px" } },
        el("span", { class: "muted grow" }, p.password_set ? t("Password set") : t("No password")),
        el("button", { onclick: () => { editor.style.display = ""; password.focus(); } }, p.password_set ? t("Change password") : t("Set password")),
        p.password_set ? el("button", { onclick: () => save(p.id, { password: "" }) }, t("Remove password")) : null),
      editor));
  }
  box.append(el("div", { class: "row", style: { marginTop: "10px" } }, el("button", { onclick: () => { airplay = null; render(); } }, t("Refresh"))));
  view.append(box);
}

// The intercom: doors (SIP door stations, or a phone for a test) register with the add-on's
// Asterisk under the accounts made here.
let intercom = null;
async function loadIntercom() {
  const r = await api("api/intercom");
  intercom = r.ok ? r.body : { error: r.status };
}

// Whether the page's "Advanced" stays open (after a save, and in this browser).
const icOpen = (() => {
  try { return new Set(JSON.parse(localStorage.getItem("wallpanel_intercom_open") || "[]")); } catch (_) { return new Set(); }
})();

// A door's or device's camera and how it opens, edited the same way for both.
function cameraSelect(value) {
  const cams = (S.catalog?.entities || []).filter((e) => domainOf(e.entity_id) === "camera");
  return selectEl([["", t("— None —")], ...cams.map((e) => [e.entity_id, `${e.name} (${e.entity_id})`])], value || "");
}

// How a door opens. [brand]: the make whose own way is offered first; [onChange] gets what is chosen
// as it changes, a password only when typed (else the add-on keeps it).
function openFields(o, brand, onChange) {
  const kind = selectEl([...(brand ? [["door", t("As {0} doors open", brand)]] : []), ["dtmf", t("A code sent during the call (DTMF)")],
    ["http", t("Another address of the door")], ["entity", t("A device of Home Assistant's")], ["none", t("Does not open from the panels")]], o.kind || "none");
  const lock = selectEl([[1, t("Lock 1")], [2, t("Lock 2")]], o.lock || 1);
  const code = el("input", { value: o.code || "", placeholder: "#", dir: "ltr" });
  const url = el("input", { value: o.url || "", dir: "ltr", placeholder: "http://192.168.1.108/…" });
  const user = el("input", { value: o.kind === "http" ? o.user || "" : "", placeholder: "admin", dir: "ltr" });
  const password = el("input", { type: "password", autocomplete: "new-password", placeholder: o.password_set ? t("(unchanged)") : "" });
  const openers = (S.catalog?.entities || []).filter((e) => ["lock", "switch", "input_boolean", "script", "button", "input_button", "cover"].includes(domainOf(e.entity_id)));
  const entity = selectEl([["", t("— None —")], ...openers.map((e) => [e.entity_id, `${e.name} (${e.entity_id})`])], o.entity || "");
  const rows = el("div", { class: "form" });
  const show = () => {
    rows.replaceChildren(el("label", {}, t("Opens")), kind);
    if (kind.value === "door") rows.append(el("label", {}, t("Which lock")), lock);
    if (kind.value === "dtmf") rows.append(el("label", {}, t("Code")), code);
    if (kind.value === "http") rows.append(el("label", {}, t("Address")), url, el("label", {}, t("User name")), user, el("label", {}, t("Password")), password);
    if (kind.value === "entity") rows.append(el("label", {}, t("Device")), entity);
  };
  const changed = () => {
    const v = { kind: kind.value };
    if (v.kind === "door") v.lock = lock.value;
    if (v.kind === "dtmf") v.code = code.value.trim();
    if (v.kind === "http") Object.assign(v, { url: url.value.trim(), user: user.value.trim(), password_set: o.password_set }, password.value ? { password: password.value } : {});
    if (v.kind === "entity") v.entity = entity.value;
    onChange(v);
  };
  kind.onchange = () => { show(); changed(); };
  lock.onchange = entity.onchange = changed;
  for (const i of [code, url, user, password]) i.oninput = changed;
  show();
  return { rows };
}

// The intercom's saves: the whole lists, a secret only when typed (else the add-on keeps it).
async function icSave(changes) {
  const r = await put("api/intercom", changes);
  if (!r.ok) { alert(t("Not saved: ") + (r.body?.error || r.status)); return false; }
  intercom = r.body; render();
  return true;
}
// The intercom's state beside its name: on or off, and whether its server runs.
function intercomActions() {
  const ic = intercom;
  const on = el("input", { type: "checkbox", checked: ic.enabled, "aria-label": t("Intercom on"), onchange: () => icSave({ enabled: on.checked }) });
  const status = !ic.enabled ? el("span", { class: "pill n" }, t("Turned off")) : !ic.installed ? el("span", { class: "pill b" }, t("Asterisk is not installed in this add-on"))
    : ic.running ? el("span", { class: "pill ok" }, t("Running")) : el("span", { class: "pill n" }, t("Starting…"));
  return [el("label", { class: "row" }, on, status),
    el("button", { class: "primary", onclick: () => addDeviceSheet() }, icon("mdi:plus"), " ", t("Add a device"))];
}

// How a door opens, in words.
const OPENS = () => ({ none: t("Does not open from the panels"), dtmf: t("A code sent during the call"),
  http: t("The door's own address"), entity: t("A device of Home Assistant's") });

// A device in a line: its make, and its number on its server.
function intercomLine(d) {
  return [d.kind === "door" ? BRAND_NAMES()[d.station.brand]?.[0] : DEVICE_KINDS()[d.kind][0], d.number && t("number {0}", d.number)]
    .filter(Boolean).join(" · ");
}

// ---- the SIP servers (docs/intercom-devices-plan.md, 5) ----

// An address or an account, read from left to right in every language.
const ltr = (text) => el("bdi", { dir: "ltr" }, text);
// An address with its port, the usual one where none is given.
const withPort = (address) => (/:\d+$/.test(address) ? address : `${address}:5060`);
const hubAddresses = () => (intercom.addresses.length ? intercom.addresses : ["?"]).map((a) => `${a}:${intercom.sip_port}`);

// The server a device is on, as the page shows it: one of its own ([id]), or this hub's.
function serverOf(id) {
  const ic = intercom;
  const s = id && ic.servers.find((x) => x.id === id);
  const off = !ic.enabled ? t("The intercom is turned off.") : !ic.installed ? t("Asterisk is not installed in this add-on") : !ic.running ? t("The hub's call server is starting…") : null;
  if (!s) return { id: null, name: t("This hub"), addresses: hubAddresses(), ok: !off, state: off ? t("Not running") : t("Running"), why: off };
  const ok = !off && s.registration === "Registered";
  return { ...s, addresses: [withPort(s.server)], ok, state: ok ? t("Linked") : t("Not linked"),
    why: ok ? null : off || (s.registration === "Rejected" ? t("The server refused the hub's account or its password. Check both, here and on the server's own page.")
      : t("No answer from the server at this address. Check the address, and that the server is on the same network.")) };
}

// Whether a device can be reached: this hub knows it of its own devices; of another server's, only whether that server is linked.
const deviceWord = (d) => (d.via ? (d.linked ? t("Server linked") : t("Server not linked")) : d.linked ? t("Connected") : t("Not connected"));
const devicePill = (d) => el("span", { class: "pill " + (d.linked ? "ok" : "w"), title: d.registered || "" }, deviceWord(d));

// A door's way to the panels: the door, its server, the panels that ring; the broken link is marked.
function doorPath(d) {
  const ic = intercom;
  const server = serverOf(d.via);
  const all = [...ic.panels.map((p) => ({ name: p.name, ready: p.registered })), ...ic.setup.devices.filter((x) => x.kind === "panel" && !x.via).map((x) => ({ name: x.name, ready: x.linked }))];
  const byId = Object.fromEntries([...ic.panels.map((p) => [p.id, { name: p.name, ready: p.registered }]), ...ic.setup.devices.map((x) => [x.id, { name: x.name, ready: x.linked }])]);
  const rung = d.panels == null ? all : d.panels.map((id) => byId[id]).filter(Boolean);
  const ready = rung.filter((p) => p.ready).length;
  const node = (what, iconName, tone, name, line, state) => el("div", { class: "hop" }, el("span", { class: "ico " + tone }, icon(iconName)),
    el("div", {}, el("span", { class: "over" }, what), el("b", {}, name), line ? el("span", { class: "muted" }, line) : null, state ? el("span", { class: "state " + tone }, state) : null));
  // [ok]: null when the hub cannot know, as for a door and its own server when that one is not linked.
  const link = (ok) => el("span", { class: "hoplink" + (ok ? " ok" : ok === false ? " cut" : ""), title: ok === false ? t("The link is broken here") : "" }, icon(ok === false ? "mdi:close" : "mdi:chevron-right"));
  const first = d.via ? server.ok || null : d.linked;
  return el("div", { class: "path" },
    node(DEVICE_KINDS().door[0], "mdi:doorbell-video", first ? "ok" : first === false ? "w" : "", d.name, d.number && t("number {0}", d.number), d.via ? null : deviceWord(d)), link(first),
    node(t("SIP server"), "mdi:server-network", server.ok ? "ok" : "w", server.name, ltr(server.addresses[0]), server.state), link(server.ok),
    node(t("Rings"), "mdi:tablet-dashboard", ready ? "ok" : "w", d.panels == null ? t("All panels") : rung.map((p) => p.name).join(t(", ")) || t("No panel"), null, rung.length ? t("{0} of {1} ready", ready, rung.length) : null));
}

// A door: its camera, its way to the panels, how it opens; a trial call.
function doorCard(d) {
  const callable = intercom.enabled && intercom.running;
  const kind = d.open?.kind || "none";
  const cam = el("div", { class: "cam" }, icon("mdi:cctv"),
    el("span", {}, !d.shown ? t("No camera") : d.video.from === "ha" ? entities()[d.shown]?.name || d.shown : t("Its own video")), devicePill(d));
  if (d.shown) {
    // Its camera's picture now, as on the call screen; nothing when HA has none.
    const img = new Image();
    img.onload = () => { cam.style.backgroundImage = `url("${img.src}")`; cam.classList.add("pic"); };
    img.src = `api/editor/camera/${enc(d.shown)}?m=${Math.floor(Date.now() / 60000)}`;
  }
  const said = el("span", {});
  const test = el("button", { disabled: !callable, title: callable ? t("Rings this door's panels; what you say on the one that answers comes back.") : t("The intercom is not running."),
    onclick: async () => {
      const r = await post(`api/intercom/devices/${enc(d.id)}/test`);
      said.replaceChildren(r.ok ? el("span", { class: "pill bl" }, icon("mdi:phone-ring"), t("Ringing the panels…")) : el("span", { class: "pill b" }, r.body?.error || String(r.status)));
    } }, icon("mdi:phone-ring-outline"), " ", t("Test call"));
  const opens = ["door", "http", "entity"].includes(kind);
  const open = kind === "none" ? null : el("button", { disabled: !opens, title: opens ? "" : t("This door opens only during a call, with its code."),
    onclick: async () => {
      if (!confirm(t("Open {0} now?", d.name))) return;
      const r = await post(`api/intercom/devices/${enc(d.id)}/open`);
      said.replaceChildren(r.ok ? el("span", { class: "pill ok" }, icon("mdi:check"), t("Opened")) : el("span", { class: "pill b" }, r.body?.error || String(r.status)));
    } }, icon("mdi:lock-open-variant-outline"), " ", t("Open now"));
  return el("section", { class: "box door" + (d.linked ? "" : " warn") }, cam,
    el("div", { class: "dbody" },
      el("div", { class: "row", style: { justifyContent: "space-between", flexWrap: "nowrap" } },
        el("div", {}, el("h3", {}, d.name), el("span", { class: "muted" }, intercomLine(d))),
        el("button", { class: "sm", onclick: () => deviceSheet(d) }, icon("mdi:pencil-outline"), " ", t("Edit"))),
      doorPath(d),
      // A server not linked is said once, over its devices.
      d.linked || d.via ? null : el("div", { class: "alert", style: { margin: "10px 0 0" } }, icon("mdi:alert-outline"),
        el("div", { class: "tx" }, t("The door has not signed in yet. Enter its account on the door (Edit shows it), and check that it is on the same network."))),
      el("div", { class: "kvl" },
        el("span", {}, icon("mdi:lock-open-variant-outline"), t("Opens with")), el("b", {}, kind === "door" ? t("As {0} doors open", BRAND_NAMES()[d.station.brand]?.[0] || "") : OPENS()[kind] || kind)),
      el("div", { class: "row", style: { marginTop: "12px" } }, test, open, said)));
}

// A SIP server and all that is on it: another's ([id]), or this hub's, which the panels are on too.
function serverSection(id) {
  const ic = intercom;
  const s = serverOf(id);
  const mine = ic.setup.devices.filter((d) => (d.via || null) === s.id);
  const doors = mine.filter((d) => d.kind === "door"), rooms = mine.filter((d) => d.kind !== "door");
  const main = doors.map((d) => ic.setup.brands.find((b) => b.id === d.station.brand)).find((b) => b?.main_monitor);
  const row = (iconName, name, line, pill, edit) => el("div", { class: "li" }, el("span", { class: "ico" }, icon(iconName)),
    el("div", { class: "m" }, el("b", {}, name), el("span", { class: "muted" }, line)), pill, edit);
  const ringsOf = (pid) => ic.setup.devices.filter((d) => d.kind === "door" && (d.panels == null || d.panels.includes(pid))).length;
  return el("section", { class: "server" + (s.ok ? "" : " warn"), id: `server-${s.id || "hub"}` },
    el("div", { class: "shead" }, el("span", { class: "ico " + (s.ok ? "ok" : "w") }, icon(s.id ? "mdi:server-network" : "mdi:home-automation")),
      el("div", { class: "grow" }, el("span", { class: "over" }, s.id ? t("SIP server") : t("The hub's own SIP server")),
        el("div", { class: "row" }, el("h3", {}, s.name), el("span", { class: "pill " + (s.ok ? "ok" : "w") }, icon(s.ok ? "mdi:check" : "mdi:alert-outline"), s.state))),
      el("div", { class: "row sacts" },
        s.id && !s.ok ? el("button", { class: "sm", onclick: async () => { await loadIntercom(); render(); } }, icon("mdi:refresh"), " ", t("Check again")) : null,
        s.id ? el("button", { class: "sm", onclick: () => serverSheet(ic.servers.find((x) => x.id === s.id)) }, icon("mdi:pencil-outline"), " ", t("Edit")) : null,
        el("button", { class: "sm", onclick: () => addDeviceSheet(s.id || "here") }, icon("mdi:plus"), " ", t("Add a device")))),
    el("div", { class: "facts" },
      el("div", {}, el("span", { class: "muted" }, t("Address")), ...s.addresses.map((a) => el("code", { dir: "ltr", style: { userSelect: "all" } }, a))),
      s.id ? el("div", {}, el("span", { class: "muted" }, t("The hub's account there")), el("code", { dir: "ltr" }, s.user))
        : el("div", { class: "muted" }, t("Enter this address as the SIP server on a door, a monitor or a phone."))),
    s.why ? el("div", { class: "alert" }, icon("mdi:alert-outline"), el("div", { class: "tx" }, s.why)) : null,
    s.id && main && s.monitor === "main" ? mainWarn(main, s.user) : null,
    doors.length ? el("div", { class: "doors" }, doors.map(doorCard)) : null,
    rooms.length ? el("div", { class: "lst" }, rooms.map((d) => row(DEVICE_KINDS()[d.kind][1], d.name, intercomLine(d), devicePill(d),
      el("button", { class: "sm", onclick: () => deviceSheet(d) }, icon("mdi:pencil-outline"), " ", t("Edit"))))) : null,
    mine.length ? null : el("p", { class: "muted none" }, s.id ? t("No device on this server yet.") : t("No door, monitor or phone on this hub yet.")),
    // The panels: ready once connected with the intercom on (their account is made then).
    s.id ? null : el("div", { class: "spanels" }, el("h4", {}, t("Panels")),
      ic.panels.length ? el("div", { class: "lst" }, ic.panels.map((p) => row("mdi:tablet-dashboard", p.name, t("Rings for {0} doors", ringsOf(p.id)),
        el("span", { class: "pill " + (p.registered ? "ok" : "n") }, p.registered ? t("Ready to ring") : t("Not connected to the intercom")))))
        : el("p", { class: "muted" }, t("No panels paired."))));
}

// A server of its own (Dahua VTO, Akuvox, a PBX...): the hub is one of its monitors. New without [s].
function serverSheet(s) {
  const field = (value, attrs = {}) => el("input", { value: value || "", dir: "ltr", ...attrs });
  const name = field(s?.name, { placeholder: "Dahua VTO", dir: "auto" });
  const server = field(s?.server, { placeholder: "192.168.1.108" });
  const user = field(s?.user, { placeholder: "9901#0" });
  const secret = field("", { type: "password", autocomplete: "new-password", placeholder: s?.secret_set ? t("(unchanged)") : "" });
  // A PBX with outside lines: its devices only, so no panel calls out.
  const numbers = selectEl([["any", t("Allowed")], ["devices", t("Its devices only")]], s?.numbers || "any");
  const mine = s ? intercom.setup.devices.filter((d) => d.via === s.id) : [];
  // The hub's place at a door that calls several monitors at once (Dahua): the hub sets the sound by it.
  // "kept": a sound chosen before and offered no more, left as it is until one of the two is chosen.
  const place = s?.monitor ? selectEl([["main", t("The main monitor")], ["secondary", t("A secondary monitor")],
    ...(s.monitor === "kept" ? [["kept", t("As it was set before")]] : [])], s.monitor) : null;
  const list = () => intercom.servers.map((x) => ({ id: x.id, name: x.name, server: x.server, user: x.user }));
  const value = () => ({ ...(s ? { id: s.id } : {}), name: name.value.trim(), server: server.value.trim(), user: user.value.trim(), numbers: numbers.value,
    ...(place && place.value !== "kept" ? { monitor: place.value } : {}), ...(secret.value ? { secret: secret.value } : {}) });
  const save = async (servers) => { if (await icSave({ servers })) closeSheet(); };
  const now = s && serverOf(s.id);
  drawer(el("h3", {}, s ? s.name : t("Add a SIP server")),
    now ? el("div", { class: "row" }, el("span", { class: "pill " + (now.ok ? "ok" : "w") }, now.state), mine.length ? el("span", { class: "muted" }, t("Its devices: {0}", mine.map((d) => d.name).join(t(", ")))) : null) : null,
    now?.why ? el("p", { class: "muted" }, now.why) : null,
    s ? null : el("p", { class: "muted" }, t("A server of its own (Dahua VTO, Akuvox, a PBX…): in its pages, add an indoor monitor with a password (Dahua: a room number such as 9901#0), enter it here, then add its devices with their numbers (Add a device).")),
    el("div", { class: "form" }, el("label", {}, t("Name")), name, el("label", {}, t("Server's address")), server,
      el("label", {}, t("The hub's account there")), user, el("label", {}, t("Password")), secret, el("label", {}, t("Numbers typed on panels")), numbers,
      place ? [el("label", {}, t("At the door, this hub is")), place] : null),
    place ? el("p", { class: "muted" }, t("Secondary: the door already has a main monitor, such as a screen of its own make. The hub sets the sound of the calls to suit.")) : null,
    el("div", { class: "actions" },
      el("button", { class: "primary", onclick: () => save(s ? list().map((x) => (x.id === s.id ? value() : x)) : [...list(), value()]) }, s ? t("Save") : t("Add server")),
      el("span", { class: "spacer" }),
      s ? el("button", { class: "danger", onclick: () => { if (confirm(t("Remove {0} and its devices?", s.name))) save(list().filter((x) => x.id !== s.id)); } }, t("Remove"))
        : el("button", { class: "quiet", onclick: closeSheet }, t("Cancel"))));
}

function renderIntercom(view) {
  if (!intercom) { view.append(el("p", { class: "muted" }, t("Loading…"))); loadIntercom().then(render); return; }
  if (!S.catalog) { view.append(el("p", { class: "muted" }, t("Loading Home Assistant's devices…"))); loadCatalog().then(render); return; }
  if (intercom.error) { view.append(el("p", { class: "muted" }, t("Not available"))); return; }
  const ic = intercom;
  const devices = ic.setup.devices;
  const doors = devices.filter((d) => d.kind === "door");
  // At a glance: doors connected, panels that ring, SIP servers that work.
  const regd = doors.filter((d) => d.linked).length;
  const ready = ic.panels.filter((p) => p.registered).length;
  const stat = (iconName, value, label, tone) => el("div", { class: "stat" }, el("span", { class: "ico " + tone }, icon(iconName)),
    el("div", {}, el("b", {}, value), el("span", { class: "muted" }, label)));
  const servers = [...ic.servers.map((s) => s.id), null];
  const works = servers.filter((id) => serverOf(id).ok).length;
  view.append(el("div", { class: "stats" },
    stat("mdi:doorbell-video", `⁦${regd} / ${doors.length}⁩`, t("doors connected"), doors.length && regd === doors.length ? "ok" : "w"),
    stat("mdi:tablet-dashboard", `⁦${ready} / ${ic.panels.length}⁩`, t("panels ready for calls"), ic.panels.length && ready === ic.panels.length ? "ok" : "w"),
    stat("mdi:server-network", `⁦${works} / ${servers.length}⁩`, t("SIP servers working"), works === servers.length ? "ok" : "w")));
  view.append(el("p", { class: "muted" }, t("Doors ring the panels you choose; the first panel to answer takes the call.")));

  // A section per SIP server with its devices in it: the hub's own last, always there.
  view.append(...servers.map(serverSection),
    el("button", { class: "addserver", onclick: () => serverSheet() }, icon("mdi:plus-circle-outline"),
      el("span", {}, el("b", {}, t("Add a SIP server")), el("span", { class: "muted" }, t("A door's own server (Dahua, Akuvox…) or a PBX")))));
  if (doors.length && ic.enabled && ic.running) view.append(callRecordBox());

  // Advanced: what few homes need.
  const adv = el("details", { class: "box advanced" }, el("summary", {},
    el("div", {}, el("h3", {}, t("Advanced")), el("span", { class: "muted" }, t("The sound check and the SIP log. Most homes never need these."))),
    icon("mdi:chevron-down")));
  adv.open = icOpen.has("advanced");
  adv.addEventListener("toggle", () => {
    if (adv.open) icOpen.add("advanced"); else icOpen.delete("advanced");
    try { localStorage.setItem("wallpanel_intercom_open", JSON.stringify([...icOpen])); } catch (_) { /* no storage */ }
  });
  adv.append(el("div", { class: "form" },
    el("label", {}, t("Sound check")), el("span", { class: "muted" }, t("Call {0} from a door: what you say comes back (echo), to check the sound's way.", ic.echo)),
    el("label", {}, t("SIP log")), el("label", { class: "row" },
      el("input", { type: "checkbox", checked: !!ic.sip_log, onchange: (e) => icSave({ sip_log: e.target.checked }) }),
      el("span", { class: "muted" }, t("Every SIP message in the add-on's log, to find why a call fails. Leave it off otherwise.")))));
  // Numbers typed on a panel: through one server, when there are several.
  if (ic.servers.length > 1) {
    const via = selectEl(ic.servers.map((s) => [s.id, s.name]), ic.numbers_via || ic.servers[0].id);
    via.onchange = () => icSave({ numbers_via: via.value });
    adv.append(el("div", { class: "form", style: { marginTop: "10px" } }, el("label", {}, t("Numbers typed go through")), via));
  }
  view.append(adv);
}

// One door call written down, from its ring to its end (call_record.py), to find why it fails.
function callRecordBox() {
  const box = el("div", { class: "box" });
  const act = async (on) => {
    const r = await put("api/intercom/record", { on });
    if (r.ok) show(r.body); else alert(r.body?.error || r.status);
  };
  const what = (v) => !v.rang ? t("No door called while it was recording.")
    : v.answered_s == null ? t("The door rang and no panel answered.")
      : v.confirmed ? t("The door took the answer, {0} s after it rang.", v.answered_s)
        : v.confirmed === false ? t("A panel answered {0} s after the ring, and the door did not take the answer.", v.answered_s)
          : t("A panel answered {0} s after the ring. The call was too short to say whether the door took it.", v.answered_s);
  const sound = (v) => [v.sent?.packets ? t("Sound sent to the door: {0} packets, the first {1} s after it rang.", v.sent.packets, v.sent.first_s) : t("No sound was sent to the door."),
    v.got?.packets ? t("Sound from the door: {0} packets, the first {1} s after it rang.", v.got.packets, v.got.first_s) : t("No sound came from the door.")];
  const show = (v) => {
    const busy = v.state === "waiting" || v.state === "recording";
    box.replaceChildren(...[el("h3", {}, t("Record a door call")),
      el("p", { class: "muted" }, t("For a door that keeps ringing, or a call that fails: one call written down from its ring to its end, in one file to send to support. Passwords and codes are left out.")),
      v.state === "waiting" ? el("p", {}, t("Waiting for the door. Press its button once, answer on a panel within 5 seconds, then wait until the door is silent."))
        : v.state === "recording" ? el("p", {}, t("Recording the call. It stops by itself about 20 seconds after the call ends."))
          : v.state === "done" ? el("div", {}, el("p", {}, el("b", {}, what(v))), ...(v.rang ? sound(v).map((line) => el("p", {}, line)) : [])) : null,
      el("div", { class: "row" },
        busy ? el("button", { onclick: () => act(false) }, icon("mdi:stop"), " ", t("Stop recording"))
          : el("button", { class: v.state === "done" ? "" : "solid", onclick: () => act(true) }, icon("mdi:record-circle-outline"), " ", v.state === "done" ? t("Record again") : t("Record the next call")),
        v.state === "done" ? el("button", { class: "solid", onclick: () => { window.location.href = "api/intercom/record/file"; } }, icon("mdi:download"), " ", t("Download the recording")) : null)].filter(Boolean));
    if (busy) setTimeout(ask, 2000);
  };
  const ask = async () => {
    // Another page is open by now: nothing more to ask.
    if (asked && !box.isConnected) return;
    asked = true;
    const r = await api("api/intercom/record").catch(() => null);
    if (r?.ok) show(r.body); else setTimeout(ask, 5000);
  };
  let asked = false;
  ask();
  return box;
}

// Which panels ring: all (also those paired later, and the monitors of this hub), or those ticked,
// phones too. [onChange] gets the list as it changes; [self]: the door itself.
function ringsFor(ic, panels, onChange, self) {
  let now = panels == null ? null : [...panels];
  const others = ic.setup.devices.filter((d) => d.kind !== "door" && !d.via && d.id !== self);
  const list = [...ic.panels, ...others];
  const all = el("input", { type: "checkbox", checked: now == null });
  const rung = (p) => (now == null ? p.kind !== "phone" : now.includes(p.id));
  const ticks = list.map((p) => el("input", { type: "checkbox", checked: rung(p), disabled: now == null,
    onchange: () => { now = list.filter((q, i) => ticks[i].checked).map((q) => q.id); onChange(now); } }));
  all.onchange = () => {
    now = all.checked ? null : list.filter((p) => p.kind !== "phone").map((p) => p.id);
    ticks.forEach((b, i) => { b.disabled = all.checked; b.checked = rung(list[i]); });
    onChange(now);
  };
  const rows = el("div", {}, el("label", { class: "row" }, all, t("All panels")), ...list.map((p, i) => el("label", { class: "row" }, ticks[i], p.name)));
  return { rows };
}

// ---- the intercom's devices: doors, monitors, phones (docs/intercom-devices-plan.md) ----

// The kinds of device, and what each make of door asks for on its own pages.
const DEVICE_KINDS = () => ({
  door: [t("Door"), "mdi:doorbell-video", t("A door station with a call button")],
  panel: [t("Monitor"), "mdi:monitor-speaker", t("Another room's intercom screen")],
  phone: [t("Phone"), "mdi:phone-classic", t("A SIP phone in a room")],
});
const BRAND_NAMES = () => ({ dahua: ["Dahua", "VTO"], akuvox: ["Akuvox", "R20, E12…"], hikvision: ["Hikvision", "DS-KV, DS-KD"], other: [t("Other SIP"), t("Any SIP door station")] });
const BRAND_TIPS = () => ({
  dahua: t("On the door's page, Network › SIP Server: turn its own server off, server type Third Party (or Others), then this address, the user name and the password."),
  akuvox: t("On the door's page, Account › Basic: turn the account on, then this address as the SIP server, the user name and the password."),
  hikvision: t("In the door's SIP account: this address as the server, the user name and the password. Some Hikvision models have no SIP account: their video and lock work here, without calls."),
});
const JOIN_TIP = () => t("On the door's own page, add an indoor monitor with this account and password (Dahua: a room number such as 9901#0). The hub then rings as that monitor.");
const DAHUA_TIP = () => t("On the door's own page, turn Group Call on and add an indoor monitor with this account and password. The hub is to be the main monitor: 9901#0. Other Dahua monitors take 9901#1, 9901#2…, each set as a sub (extension) monitor with the door's address as the main monitor's IP.");
const joinTip = (brand) => (brand?.main_monitor ? DAHUA_TIP() : JOIN_TIP());
// Whether [user], the hub's account at a door of [brand], is one of a secondary monitor.
const notMain = (brand, user) => !!(brand?.main_monitor && user && !user.trim().endsWith(brand.main_monitor));
// The hub set as the main monitor, with an account that is not the main one's.
const mainWarn = (brand, user) => (notMain(brand, user) ? el("div", { class: "said" }, el("span", { class: "pill w" }, icon("mdi:alert-outline")),
  el("span", {}, t("This hub is set as the door's main monitor, but its account does not end in {0}. If the door has another monitor too, it may hear nobody: choose A secondary monitor in the server's settings, or give this hub the account that ends in {0}.", brand.main_monitor))) : "");

// One device's form. [st] holds what is typed and lives while the sheet is open; [draw] shows it
// again when a choice changes which fields are needed.
function deviceState(d) {
  const o = d?.open || {};
  return {
    id: d?.id || null, kind: d?.kind || "door", name: d?.name || "", number: d?.number || "",
    brand: d ? d.station.brand : "dahua", address: d?.station.address || "", user: d ? d.station.user : "admin", password: "",
    passwordSet: !!d?.station.password_set,
    // Where it registers: "here", "join" (its own server, joined now), or a server's id.
    where: d?.via || (d ? "here" : null), server: "", account: "", secret: "",
    video: d?.video.from || null, main: "", sub: "", mainSet: !!d?.video.main_set, subSet: !!d?.video.sub_set,
    camera: d?.camera || "", cameraSub: d?.camera_sub || "",
    open: d ? { ...o } : null, panels: d ? d.panels : null, checked: null,
  };
}

function deviceForm(st, draw) {
  const setup = intercom.setup;
  const brand = setup.brands.find((b) => b.id === st.brand);
  const door = st.kind === "door";
  const has = !!(brand && brand.id !== "other");
  // A new device's usual choices, by its make; the installer changes any of them.
  if (!st.id) {
    st.where ??= door && brand?.own_server ? "join" : "here";
    st.video ??= door && brand?.video ? "door" : "ha";
    st.open ??= door && brand?.opens ? { kind: "door", lock: 1 } : { kind: "none" };
  }
  const input = (key, attrs = {}) => el("input", { value: st[key], dir: "ltr", ...attrs, oninput: (e) => { st[key] = e.target.value; } });
  const secret = (key, set) => input(key, { type: "password", autocomplete: "new-password", placeholder: set ? t("(unchanged)") : "" });
  const pick = (options, key) => { const s = selectEl(options, st[key]); s.onchange = () => { st[key] = s.value; draw(); }; return s; };
  const form = (...rows) => el("div", { class: "form" }, ...rows.flatMap(([label, control]) => [el("label", {}, label), control]));
  const part = (title, note, ...body) => el("section", { class: "part" }, el("h4", {}, title), note ? el("p", { class: "muted" }, note) : null, ...body);
  const parts = [];

  if (door) {
    parts.push(choiceCards(setup.brands.map((b) => { const [name, line] = BRAND_NAMES()[b.id] || [b.name, ""];
      return el("button", { type: "button", class: b.id === st.brand ? "on" : "", onclick: () => {
        st.brand = b.id; st.checked = null;
        if (!st.id) { st.where = st.at; st.video = st.open = null; }
        else { if (!b.video && st.video === "door") st.video = "link"; if (!b.opens && st.open.kind === "door") st.open = { kind: "none" }; }
        draw();
      } }, el("b", {}, name), el("span", {}, line)); })));
  }
  const name = input("name", { dir: "auto", placeholder: door ? t("Front door") : t("Kitchen") });
  parts.push(form([t("Name"), name]));

  if (door && has) {
    const said = el("div", { class: "grow" }, st.checked);
    const check = el("button", { type: "button", onclick: async () => {
      check.disabled = true;
      said.replaceChildren(el("span", { class: "muted" }, t("Asking the door…")));
      const r = await post("api/intercom/devices/check", { ...(st.id ? { id: st.id } : {}), station: station(), video: video() });
      check.disabled = false;
      st.checked = el("div", {}, (r.ok ? checkLines(r.body) : [["b", r.body?.error || String(r.status)]])
        .map(([cls, text]) => el("div", { class: "said" }, el("span", { class: "pill " + cls }, icon(cls === "ok" ? "mdi:check" : "mdi:alert-outline")), el("span", {}, text))));
      said.replaceChildren(st.checked);
    } }, icon("mdi:lan-check"), " ", t("Check"));
    parts.push(part(t("The device"), t("Its address and the user name and password of its own page, once: the video and the lock use them."),
      form([t("Address"), input("address", { placeholder: "192.168.1.108" })], [t("User name"), input("user", { placeholder: "admin" })], [t("Password"), secret("password", st.passwordSet)]),
      el("div", { class: "row", style: { marginTop: "8px", alignItems: "flex-start" } }, check, said)));
  }

  // Where it registers: chosen once, when it is added.
  const warn = el("div", {});
  const warned = () => {
    const joined = intercom.servers.find((s) => s.id === st.where);
    // Joined now: the hub takes its place from the account (intercom.py, _server).
    warn.replaceChildren(st.where === "join" ? (door && /#\d+$/.test(st.account.trim()) && notMain(brand, st.account) ? el("p", { class: "muted" }, t("With this account, this hub is a secondary monitor of the door. The server's settings change it.")) : "")
      : door && joined?.monitor === "main" ? mainWarn(brand, joined.user) : "");
  };
  warned();
  if (!st.id) {
    const join = door ? t("Its own server: the hub joins it as a monitor") : t("The door's own server");
    const where = [["here", t("This hub")], ...setup.servers.map((s) => [s.id, s.name]), ["join", join]];
    const rows = [[t("Registers with"), pick(where, "where")]];
    if (st.where === "join") {
      rows.push([t("Server's address"), input("server", { placeholder: has ? t("(the door's address)") : "192.168.1.108", dir: has ? "auto" : "ltr" })],
        [t("The hub's account there"), input("account", { placeholder: brand?.account || "9901#0", onchange: warned })], [t("Its password"), secret("secret")]);
    }
    if (st.where !== "here") rows.push([door ? t("The door's number") : t("Its number"), input("number", { placeholder: (door && brand?.number) || "8001" })]);
    parts.push(part(t("Calls"), st.where === "join" ? joinTip(door ? brand : null)
      : st.where === "here" ? t("The hub makes its account: you enter it on the device at the next step.") : null, form(...rows), warn));
  } else if (st.where !== "here") {
    parts.push(form([t("Its number"), input("number")]), warn);
  }

  if (door) {
    const from = [...(brand?.video ? [["door", t("From the door")]] : []), ["link", t("A direct link")], ["ha", t("Home Assistant's camera")]];
    const rows = [[t("Video"), pick(from, "video")]];
    if (st.video === "link") {
      rows.push([t("Link"), input("main", { placeholder: st.mainSet ? t("(unchanged)") : "rtsp://user:password@192.168.1.108/…" })],
        [t("Light stream (shown first)"), input("sub", { placeholder: st.subSet ? t("(unchanged)") : t("(optional)") })]);
    }
    if (st.video === "ha") {
      const cam = cameraSelect(st.camera), sub = cameraSelect(st.cameraSub);
      cam.onchange = () => { st.camera = cam.value; };
      sub.onchange = () => { st.cameraSub = sub.value; };
      rows.push([t("Camera"), cam], [t("Sub stream (shown first)"), sub]);
    }
    parts.push(part(t("Camera"), null, form(...rows)));
    parts.push(part(t("The lock"), null, openFields(st.open, brand?.opens ? brand.name : null, (v) => { st.open = v; }).rows));
    const rings = ringsFor(intercom, st.panels, (v) => { st.panels = v; }, st.id);
    parts.push(part(t("Rings"), null, rings.rows));
  }

  const station = () => ({ brand: st.brand, address: st.address.trim(), user: st.user.trim(), ...(st.password ? { password: st.password } : {}) });
  const video = () => ({ from: st.video, ...(st.main.trim() ? { main: st.main.trim() } : {}), ...(st.sub.trim() ? { sub: st.sub.trim() } : {}) });
  const value = () => {
    const v = { name: st.name.trim(), kind: st.kind };
    if (st.id) v.id = st.id;
    if (st.where !== "here") v.number = st.number.trim();
    // Left empty: the hub takes the door's address and what its make usually has, as shown.
    if (!st.id && st.where === "join") {
      v.server = { server: st.server.trim(), user: st.account.trim(), secret: st.secret };
    } else if (!st.id && st.where !== "here") v.server = { id: st.where };
    if (door) {
      if (st.brand) v.station = has ? station() : { brand: st.brand };
      Object.assign(v, { video: video(), camera: st.camera || null, camera_sub: st.cameraSub || null, open: st.open, panels: st.panels });
    }
    return v;
  };
  return { parts, value, name };
}

// What the door answered, in words: [pill, text].
function checkLines(r) {
  const why = { denied: t("the door refused the user name or the password"), unreachable: t("no answer at this address"), not_found: t("the door has none at its usual address") };
  const lines = [];
  if (r.picture) lines.push(r.picture === "ok" ? ["ok", t("Address and password are right.")] : ["w", t("Picture: {0}", why[r.picture] || r.picture)]);
  for (const [found, what] of [[r.video, t("Video")], [r.sub, t("Light stream")]]) {
    if (!found) continue;
    if (found === "H264") lines.push(["ok", t("{0}: works", what)]);
    else if (["H265", "HEVC"].includes(found)) lines.push(["w", t("{0}: it is H.265, which the panels do not show. Set it to H.264 on the door's page.", what)]);
    else lines.push(["w", `${what}: ${why[found] || found}`]);
  }
  return lines.length ? lines : [["w", t("Nothing to check yet: enter the address.")]];
}

async function saveDevice(value) {
  const r = await post("api/intercom/devices", value);
  if (!r.ok) { alert(t("Not saved: ") + (r.body?.error || r.status)); return null; }
  intercom = r.body;
  render();
  return intercom.setup.devices.find((d) => d.id === r.body.saved) || null;
}

// The hub's own account on a door's server, and whether it is linked there.
function joinedBox(d, again) {
  const s = intercom.servers.find((x) => x.id === d.via) || {};
  return el("div", { class: "form" },
    el("label", {}, t("Server's address")), el("code", { dir: "ltr" }, s.server || ""),
    el("label", {}, t("The hub's account there")), el("code", { dir: "ltr" }, s.user || ""),
    el("label", {}, t("Status")), el("div", { class: "row" },
      d.linked ? el("span", { class: "pill ok" }, t("Linked to the door's server")) : el("span", { class: "pill w" }, t("Not linked to the door's server yet")),
      el("button", { class: "sm", onclick: async () => { await loadIntercom(); render(); again(); } }, icon("mdi:refresh"), t("Check again"))));
}

// What is entered in a device that registers with the hub, and whether it has.
function accountBox(d, again) {
  return el("div", { class: "form" },
    ...(d.number ? [el("label", {}, t("Its number")), el("code", {}, d.number)] : []),
    el("label", {}, t("SIP server")), el("div", {}, ...(intercom.addresses.length ? intercom.addresses : ["?"]).map((a) => el("div", {}, el("code", { style: { userSelect: "all" } }, `${a}:${intercom.sip_port}`)))),
    el("label", {}, t("User name")), el("code", { style: { userSelect: "all" }, dir: "ltr" }, d.username),
    el("label", {}, t("Password")), hiddenValue(async () => d.password),
    el("label", {}, t("Status")), el("div", { class: "row" },
      d.linked ? el("span", { class: "pill ok" }, t("Connected")) : el("span", { class: "pill w" }, t("Waiting for the device to register…")),
      el("button", { class: "sm", onclick: async () => { await loadIntercom(); render(); again(); } }, icon("mdi:refresh"), t("Check again"))));
}

// What a phone or a monitor of the hub's own server dials.
function dialList(d) {
  const others = intercom.setup.devices.filter((x) => x.id !== d.id && !x.via && x.number);
  const row = (number, name) => el("div", { class: "row" }, el("code", {}, number), name);
  return el("section", { class: "part" }, el("h4", {}, t("What it dials")), row(intercom.setup.sip.everyone, t("Every panel")),
    ...intercom.setup.panels.filter((p) => p.number).map((p) => row(p.number, p.name)), ...others.map((x) => row(x.number, x.name)));
}

// Cards to choose from, filling the row whatever their number. Where one row does not hold them all they stand in two
// even rows; three stand one under another, so none is left alone beside a wide one.
function choiceCards(cards) {
  const box = el("div", { class: "choices" }, cards);
  box.style.setProperty("--n", cards.length);
  box.style.setProperty("--per", cards.length === 3 ? 1 : Math.ceil(cards.length / 2));
  return box;
}

// Adding a device, in three steps: what it is, its settings, then what to enter on it. [at]: the
// server it is added to ("here", or a server's id), when it is added from there.
function addDeviceSheet(at = null) {
  let st = null, added = null;
  const step = () => (added ? 3 : st ? 2 : 1);
  const draw = () => {
    const now = step();
    const steps = el("div", { class: "steps" }, [t("Kind"), t("Settings"), t("Finish")].map((n, i) =>
      el("div", { class: i + 1 === now ? "on" : i + 1 < now ? "done" : "" }, el("b", {}, i + 1 < now ? icon("mdi:check") : String(i + 1)), n)));
    let body;
    if (now === 1) {
      body = [choiceCards(Object.entries(DEVICE_KINDS()).map(([kind, [name, ic, line]]) => el("button", { type: "button",
        onclick: () => { st = deviceState(null); st.kind = kind; st.where = st.at = at; if (kind !== "door") st.brand = "other"; draw(); } }, icon(ic), el("b", {}, name), el("span", {}, line)))),
        el("div", { class: "actions" }, el("button", { class: "quiet", onclick: closeSheet }, t("Cancel")))];
    } else if (now === 2) {
      const f = deviceForm(st, draw);
      const add = el("button", { class: "primary", onclick: async () => {
        if (!st.name.trim()) { f.name.focus(); return; }
        add.disabled = true;
        added = await saveDevice(f.value());
        add.disabled = false;
        if (added) draw();
      } }, t("Add"));
      body = [...f.parts, el("div", { class: "actions" }, add, el("button", { onclick: () => { st = null; draw(); } }, t("Back")), el("span", { class: "spacer" }),
        el("button", { class: "quiet", onclick: closeSheet }, t("Cancel")))];
    } else {
      const d = added = intercom.setup.devices.find((x) => x.id === added.id) || added;
      const tip = d.via ? joinTip(d.kind === "door" ? intercom.setup.brands.find((b) => b.id === d.station.brand) : null) : d.kind === "door" ? BRAND_TIPS()[d.station.brand] || t("In the door's SIP account: this address as the server, the user name and the password.")
        : t("In the device's SIP account: this address as the server, the user name and the password.");
      body = [el("p", { class: "muted" }, tip),
        d.via ? joinedBox(d, draw) : accountBox(d, draw),
        d.kind === "door" ? el("div", {}, d.station.brand === "akuvox" && d.open.kind === "door"
          ? el("p", { class: "muted" }, t("For the lock: on the door's page, open the relay's settings, turn on Open Relay via HTTP, and enter there the same user name and password.")) : null,
          el("p", { class: "muted" }, t("Then ring from the door: the panels that ring show it, with its camera.")))
          : d.via ? null : dialList(d),
        el("div", { class: "actions" }, el("button", { class: "primary", onclick: closeSheet }, t("Done")))];
    }
    const top = $("veil").hidden ? 0 : $("veil").firstChild?.scrollTop || 0;
    sheet(el("h3", {}, st ? t("Add: {0}", DEVICE_KINDS()[st.kind][0]) : t("Add a device")), steps, ...body);
    $("veil").firstChild.style.width = "min(720px, 94vw)";
    if (now === 2) $("veil").firstChild.scrollTop = top;
  };
  draw();
}

// A device's settings, in a drawer: the same form, its account, a new password; removing it.
function deviceSheet(d) {
  const st = deviceState(d);
  const draw = () => {
    const now = intercom.setup.devices.find((x) => x.id === d.id) || d;
    const f = deviceForm(st, draw);
    const top = $("veil").hidden ? 0 : $("veil").firstChild?.scrollTop || 0;
    const server = serverOf(now.via);
    drawer(el("h3", {}, d.name),
      el("div", { class: "onserver" }, el("span", { class: "ico " + (now.linked ? "ok" : "w") }, icon("mdi:server-network")),
        el("div", { class: "grow" }, el("span", { class: "over" }, t("SIP server")), el("b", {}, server.name), el("span", { class: "muted" }, ltr(server.addresses[0])), devicePill(now)),
        server.id ? el("button", { class: "sm", onclick: () => serverSheet(intercom.servers.find((x) => x.id === server.id)) }, t("Open the server")) : null),
      ...f.parts,
      now.via ? null : el("section", { class: "part" }, el("h4", {}, t("Its account on this hub")), accountBox(now, draw)),
      now.via || now.kind === "door" ? null : dialList(now),
      el("div", { class: "actions" },
        el("button", { class: "primary", onclick: async () => { if (await saveDevice(f.value())) closeSheet(); } }, t("Save")),
        el("span", { class: "spacer" }),
        now.via ? null : el("button", { onclick: async () => {
          if (!confirm(t("Make a new password? The device must be set up again with it."))) return;
          const r = await post(`api/intercom/devices/${enc(d.id)}/password`);
          if (r.ok) { intercom = r.body; render(); draw(); }
        } }, t("New password")),
        el("button", { class: "danger", onclick: async () => {
          if (!confirm(t("Remove {0}?", d.name))) return;
          const r = await api(`api/intercom/devices/${enc(d.id)}`, { method: "DELETE" });
          if (r.ok) { intercom = r.body; closeSheet(); render(); }
        } }, t("Remove"))));
    $("veil").firstChild.scrollTop = top;
  };
  draw();
}

// A secret shown as dots until Show, and hidden again by Hide. [read] gives it (null: not
// available), asked once.
function hiddenValue(read) {
  const dots = "••••••••";
  const value = el("code", { style: { userSelect: "all", wordBreak: "break-all" } }, dots);
  let known = null;
  const button = el("button", { onclick: async () => {
    if (value.textContent !== dots) { value.textContent = dots; button.textContent = t("Show"); return; }
    known ??= await read();
    if (known == null) { alert(t("Not available")); return; }
    value.textContent = known;
    button.textContent = t("Hide");
  } }, t("Show"));
  // Copy: the clipboard where the browser gives it (a secure page); else shown and selected.
  const copy = el("button", { title: t("Copy"), onclick: async () => {
    known ??= await read();
    if (known == null) { alert(t("Not available")); return; }
    try {
      await navigator.clipboard.writeText(known);
      toast(t("Copied."));
    } catch (_) {
      value.textContent = known;
      button.textContent = t("Hide");
      getSelection().selectAllChildren(value);
      toast(t("Selected: press Ctrl+C to copy."));
    }
  } }, icon("mdi:content-copy"), " ", t("Copy"));
  return el("span", { class: "row" }, value, button, copy);
}

// The integration's secret, hidden until asked: Home Assistant gets it on its own, this is
// for setting the integration up by hand.
function integrationBox() {
  const read = async () => { const r = await api("api/integration/secret"); return r.ok && r.body?.secret ? r.body.secret : null; };
  return el("div", { class: "box" }, el("h3", {}, t("Home Assistant integration")),
    el("p", { class: "muted" }, t("Home Assistant gets this secret from the add-on on its own: enter it only when adding the Dar Hub integration by hand. With it, the integration brings the panels and doors into Home Assistant as devices: speaker, output, calls, doorbell and the Open button. The panels themselves do not use it. If the two no longer match, those devices go unavailable until the integration is set up again.")),
    el("div", { class: "row" }, el("label", {}, t("Secret")), hiddenValue(read)));
}

// Where the built-in widgets read from: set once, every panel's widgets use it.
function renderSources(view) {
  if (!S.catalog) { view.append(el("p", { class: "muted" }, t("Loading Home Assistant's devices…"))); loadCatalog().then(render); return; }
  const chosen = { ...sources() };
  const rows = WIDGETS.filter((w) => w.source).map((w) => {
    // Only sensors of the right kind (a temperature, a power in W or kW); the one chosen stays listed.
    const fits = (e) => !w.units || e.device_class === w.deviceClass || w.units.includes(e.unit);
    const options = S.catalog.entities
      .filter((e) => domainOf(e.entity_id) === w.domain && (fits(e) || e.entity_id === chosen[w.source]))
      .sort((a, b) => device(a.entity_id).name.localeCompare(device(b.entity_id).name));
    const reading = (e) => e.unit ? ` · ${e.state} ${e.unit}` : "";
    const sel = selectEl([["", t("— None —")], ...options.map((e) => [e.entity_id, `${device(e.entity_id).name}${reading(e)}`, e.entity_id])], chosen[w.source] || "");
    sel.onchange = () => { if (sel.value) chosen[w.source] = sel.value; else delete chosen[w.source]; };
    return [el("label", {}, icon(w.icon), " ", SHAPES[w.card]), sel];
  });
  view.append(el("div", { class: "box" }, el("h3", {}, t("Widget sources")),
    el("p", { class: "muted" }, t("Set once for the project. A widget added on a panel or in the designer reads from here, so it adds no device to the panel. A widget with no source is not offered in +.")),
    el("div", { class: "form" }, rows.flat()),
    el("div", { class: "row", style: { marginTop: "14px" } }, el("button", { class: "solid", onclick: async () => {
      const r = await putSettings("api/site", { sources: chosen }, S.site, loadSite);
      if (!r.ok) { if (refused(r)) alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
      S.site = r.body; toast(t("Saved, and on every online panel.")); render();
    } }, t("Save")))));
}

// Device types: set once, used by every panel (icons, names; special cards later).
let devFilter = "cover";
function renderDevices(view) {
  const list = { ...devices() };
  const areaName = Object.fromEntries(S.catalog.areas.map((a) => [a.id, a.name]));
  const domains = [["cover", t("Covers and doors")], ["switch", t("Switches and outlets")], ["light", t("Lights")], ["binary_sensor", t("Sensors")], ["climate", t("Climate")]];
  const rows = S.catalog.entities.filter((e) => domainOf(e.entity_id) === devFilter);
  const dirty = { value: false };
  const save = el("button", { class: "solid", onclick: async () => {
    const r = await putSettings("api/site", { devices: list }, S.site, loadSite);
    if (!r.ok) { if (refused(r)) alert(t("Not saved: ") + (r.body?.error || r.status)); return; }
    S.site = r.body; dirty.value = false; toast(t("Saved, and on every panel.")); render();
  } }, t("Save"));
  const setField = (id, key, value) => {
    const d = { ...(list[id] || {}) };
    if (value) d[key] = value; else delete d[key];
    if (Object.keys(d).length) list[id] = d; else delete list[id];
    dirty.value = true;
  };
  // "stack": one field under another on a narrow screen, none cut off.
  const table = el("table", { class: "devtable stack" },
    el("tr", {}, el("th", {}, ""), el("th", {}, t("Device in HA")), el("th", {}, t("Room")), DEVICE_TYPES[devFilter] ? el("th", {}, t("Type")) : null, el("th", {}, t("Name on the panels")), el("th", {}, t("Icon"))));
  for (const e of rows) {
    const d = list[e.entity_id] || {};
    const types = DEVICE_TYPES[devFilter];
    const haType = types?.find(([v]) => v === e.device_class)?.[1] || e.device_class || t("General");
    const probe = () => ({ card: R.kinds[kindOf(e.entity_id)]?.default || "sensor", entities: [e.entity_id] });
    const preview = icon(cardIcon(probe()), { style: { fontSize: "22px" } });
    const refreshIcon = () => preview.replaceWith(Object.assign(icon(cardIcon(probe()), { style: { fontSize: "22px" } })));
    table.append(el("tr", {},
      el("td", {}, el("span", { class: "ico" }, preview)),
      el("td", {}, e.name),
      el("td", { class: "muted" }, areaName[e.area_id] || "—"),
      types ? el("td", {}, (() => {
        const s = selectEl([["", t("From HA ({0})", haType)], ...types], d.type || "");
        s.onchange = () => { setField(e.entity_id, "type", s.value); S.site.devices = list; };
        return s;
      })()) : null,
      el("td", {}, el("input", { value: d.name || "", placeholder: e.name, onchange: (ev) => { setField(e.entity_id, "name", ev.target.value.trim()); S.site.devices = list; } })),
      el("td", {}, el("button", { type: "button", class: "iconbtn", title: t("Choose icon"),
        onclick: () => iconPicker(d.icon, (v) => { setField(e.entity_id, "icon", v); S.site.devices = list; render(); }) },
        icon(d.icon && validIcon(d.icon) ? d.icon : cardIcon(probe())))),
    ));
  }
  view.append(el("div", { class: "box", style: { maxWidth: "1100px" } },
    el("h3", {}, t("Device types")),
    el("p", { class: "muted" }, t("Set each device's type and name once, and every panel shows it with the same icon and name. A blank field takes Home Assistant's.")),
    chips(domains.map(([v, l]) => [v, [l, el("span", { class: "n" }, S.catalog.entities.filter((e) => domainOf(e.entity_id) === v).length)]]), devFilter, (v) => { devFilter = v; render(); }),
    el("div", { style: { marginTop: "12px" } }, rows.length ? table : el("p", { class: "muted" }, t("No devices of this kind."))),
    el("div", { class: "row", style: { marginTop: "14px" } }, save)));
}

// A panel whose app reads a layout format this add-on no longer serves (docs/audit-10-compat.md, item 2).
const APP_TOO_OLD = () => t("Its app is too old for this add-on: it keeps its last layout and saves nothing until its app is updated.");

// How the panel reaches the hub: through Home Assistant's address, or on the LAN in clear until its app
// moves it to the encrypted port (docs/lan-tls-plan.md, 6). Encrypted needs no word.
function connectionNote(p) {
  if (p.via_ha) return el("span", { class: "muted" }, t("Through Home Assistant's address"));
  if (!p.tls) return el("span", { class: "muted", title: t("Nothing to do: it moves by itself.") },
    t("Not encrypted: it moves by itself when the panel takes app {0}", "0.83.0"));
  return null;
}

// ---------- new panel setup: approve, rooms, send ----------

// What the installer should know before approving: it came from the internet through Home Assistant's
// address, or it takes the place of a paired panel (docs/audit-9-security.md, items 3 and 7).
function requestNotes(r) {
  const notes = [];
  if (r.via_ha) notes.push(el("div", { class: "muted" }, t("Through Home Assistant's address")));
  if (r.replaces) notes.push(el("div", { class: "msg warn" }, t("Replaces the pairing of {0}: that panel stops working until it pairs again.", r.replaces)));
  return notes.length ? el("div", { style: { marginTop: "4px" } }, notes) : null;
}

// Pairing, on its own page in three steps (S.pairing; null when none is open).
// [start] 2: a panel paired already (set up over adb), from its name and rooms.
function wizard(req, start = 1) {
  closeSheet();
  S.pairing = { req, step: start, pid: req.panel_id, name: req.name || t("Panel"), area: "", rooms: new Set() };
  S.view = { kind: "pair" };
  render();
}

async function approvePairing(st) {
  const r = await post(`api/pending/${enc(st.req.request_id)}/approve`);
  if (r.status === 409) { alert(t("Waiting for the panel…")); return; }
  if (!r.ok) { alert(t("The request expired. The panel will ask to pair again.")); S.pairing = null; await refresh(); render(); return; }
  st.pid = r.body.panel_id || st.pid;
  st.step = 2;
  await refresh();
  render();
}

const PAIR_STEPS = () => [t("Approve"), t("Name and rooms"), t("Send")];

function pairSteps(view, st) {
  // The request as the hub has it now: its code may have come since.
  const req = S.overview.pending.find((r) => r.request_id === st.req.request_id) || st.req;
  st.req = req;
  const later = () => { S.pairing = null; render(); };
  view.append(pageHead(t("Pair a panel"), [st.name, req.model ? " · " + req.model : ""], el("button", { class: "quiet", onclick: later }, t("Later"))));
  view.append(el("div", { class: "steps" }, PAIR_STEPS().map((name, i) =>
    el("div", { class: i + 1 === st.step ? "on" : i + 1 < st.step ? "done" : "" }, el("b", {}, i + 1 < st.step ? icon("mdi:check") : String(i + 1)), name))));
  const box = el("div", { class: "box", style: { maxWidth: "760px" } });
  view.append(box);
  if (st.step === 1) {
    box.append(el("h3", {}, t("Approve")),
      el("p", { class: "muted" }, t("Approve only if this code is the one on the panel.")),
      req.code ? el("div", { class: "bigcode" }, req.code) : el("p", { class: "muted" }, t("Waiting for the panel…")),
      el("div", {}, requestNotes(req)),
      el("div", { class: "row", style: { marginTop: "14px" } },
        el("button", { class: "primary", disabled: !req.code, onclick: () => approvePairing(st) }, icon("mdi:check"), t("Code matches, approve")),
        el("button", { onclick: async () => { await post(`api/pending/${enc(req.request_id)}/reject`); S.pairing = null; await refresh(); render(); } }, t("Reject"))));
    return;
  }
  if (!S.catalog) { box.append(el("p", { class: "muted" }, t("Loading Home Assistant's devices…"))); loadCatalog().then(render); return; }
  if (st.step === 2) {
    const name = el("input", { value: st.name, oninput: (e) => { st.name = e.target.value; } });
    const place = selectEl([["", t("— Choose —")], ...S.catalog.areas.map((a) => [a.id, a.name])], st.area);
    place.onchange = () => { st.area = place.value; if (st.area) st.rooms.add(st.area); render(); };
    const floors = [...S.catalog.floors, { id: null, name: S.catalog.floors.length ? t("No floor") : t("Rooms") }];
    const boxes = floors.map((f) => {
      const areas = S.catalog.areas.filter((a) => (a.floor_id || null) === f.id);
      if (!areas.length) return null;
      return el("div", { class: "floorbox" }, el("b", {}, f.name), el("div", { class: "checks" }, areas.map((a) =>
        el("label", {}, el("input", { type: "checkbox", checked: st.rooms.has(a.id), onchange: (e) => { e.target.checked ? st.rooms.add(a.id) : st.rooms.delete(a.id); } }),
          a.name, el("span", { class: "muted" }, `(${controlsIn(a.id).length})`)))));
    });
    box.append(el("h3", {}, t("Name and rooms")),
      el("div", { class: "fields" }, el("div", { class: "fld" }, el("label", {}, t("Panel name")), name), el("div", { class: "fld" }, el("label", {}, t("Where it is mounted")), place)),
      el("h4", {}, t("Rooms on the panel (each with its devices)")), el("div", {}, boxes),
      el("div", { class: "row", style: { marginTop: "16px" } },
        el("button", { class: "primary", onclick: () => { if (!st.rooms.size) { alert(t("Choose at least one room.")); return; } st.step = 3; render(); } }, t("Next"))));
    return;
  }
  // Step 3: build the layout and send it.
  const layout = { schema: 5, version: 1, pages: [] };
  const ordered = S.catalog.areas.map((a) => a.id).filter((id) => st.rooms.has(id));
  if (st.area && ordered.includes(st.area)) ordered.splice(ordered.indexOf(st.area), 1), ordered.unshift(st.area);
  addRoomPages(layout, ordered);
  const count = layout.pages.reduce((n, p) => n + p.cards.length, 0);
  box.append(el("h3", {}, t("Send")),
    el("p", {}, t("{0} rooms, {1} cards.", layout.pages.length, count)),
    el("div", { class: "lst" }, layout.pages.map((p) => el("div", { class: "li" }, el("span", { class: "ico" }, icon(p.icon || "mdi:door")),
      el("div", { class: "m" }, el("b", {}, p.title)), el("span", { class: "pill n" }, String(p.cards.length))))),
    el("p", { class: "muted" }, t("You can change everything afterwards in Design.")),
    el("div", { class: "row", style: { marginTop: "14px" } },
      el("button", { class: "primary", onclick: async () => {
        const pid = st.pid;
        if (st.name.trim()) await post(`api/panels/${enc(pid)}/rename`, { name: st.name.trim() });
        if (st.area) await post(`api/panels/${enc(pid)}/area`, { area_id: st.area });
        await put(`api/editor/panels/${enc(pid)}/draft`, { layout, base_version: null });
        const r = await post(`api/editor/panels/${enc(pid)}/send`, { force: true });
        S.pairing = null;
        await refresh(); await loadEditor();
        if (!r.ok) { alert(t("Not sent: ") + (r.body?.error || r.status)); }
        else toast(r.body.online ? t("The panel is ready.") : t("Sent. The panel gets it when it connects."));
        openPanel(pid);
      } }, icon("mdi:send"), t("Send to panel")),
      el("button", { onclick: () => { st.step = 2; render(); } }, t("Back"))));
}

// ---------- wiring ----------

let lastNav = "";
async function refresh() {
  await loadOverview();
  // Panels approved elsewhere or removed.
  if (S.overview.panels.some((p) => !S.editor[p.id])) await loadEditor();
  // Redraw only on a change: a redraw under the pointer can swallow a click.
  const key = JSON.stringify([S.overview, Object.values(S.work).map((w) => w.unsent)]);
  if (key !== lastNav) {
    lastNav = key;
    renderNav();
    const box = $("appbox");
    const p = S.overview.panels.find((x) => x.id === S.view.pid);
    if (box && p) box.replaceWith(appBox(p));
    // The pages that show every panel's state: drawn again with it.
    if (["home", "panels", "pair"].includes(S.view.kind) && $("veil").hidden && !(S.view.kind === "pair" && S.pairing?.step > 1)) renderView();
  }
  // A panel's menu, changed on the panel itself meanwhile.
  const menubox = $("menubox");
  if (menubox && !menubox.dataset.busy) {
    const pid = S.view.pid;
    const had = JSON.stringify(S.configs[pid]?.effective);
    await loadConfig(pid);
    if (document.contains(menubox) && !menubox.dataset.busy && JSON.stringify(S.configs[pid]?.effective) !== had) menubox.redraw();
  }
  if (S.view.kind === "panel" && !S.overview.panels.some((p) => p.id === S.view.pid)) { S.view = { kind: "home" }; renderView(); }
}

document.addEventListener("keydown", (e) => {
  if (!$("veil").hidden || S.view.kind !== "panel" || S.view.tab !== "design") return;
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
  else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("veil").hidden) closeSheet(); });

$("menuBtn").onclick = () => document.body.classList.toggle("navopen");
$("navveil").onclick = () => document.body.classList.remove("navopen");
$("nav").addEventListener("click", (e) => { if (e.target.closest(".navitem, button")) document.body.classList.remove("navopen"); });
$("bell").onclick = () => { $("notes").hidden = !$("notes").hidden; };
$("bell").title = t("Notifications");
$("notesNone").textContent = t("Nothing needs your attention.");
$("projChip").onclick = () => openProject("general");
document.addEventListener("click", (e) => { if (!e.target.closest("#notes, #bell")) $("notes").hidden = true; });

(async () => {
  const cp = await fetch(ASSETS + "vendor/mdi/codepoints.json").then((r) => r.json()).catch(() => ({}));
  [FIXTURES, DEVICES, ICONS, MENU] = await Promise.all(["fixtures.json", "devices.json", "icons.json", "menu_icons.json"].map((f) => fetch(ASSETS + f).then((r) => r.json()).catch(() => null)));
  CODEPOINTS = cp;
  $("bell").prepend(icon("mdi:bell-outline"));
  const reg = await api("api/editor/cards");
  if (reg.ok) R = reg.body;
  await Promise.all([loadOverview(), loadEditor(), loadCatalog(false), loadSite()]);
  // The home page first: every panel's state.
  render();
  setInterval(refresh, 4000);
})();
