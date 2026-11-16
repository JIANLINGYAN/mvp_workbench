
/* Tymphany portable PA / mixer LCD demo — 160×128 LVGL replica */
"use strict";

/* ============================================================
   DSP / display tables (firmware tables live outside this tree).
   Defaults match on-screen strings (0 dB, 80 Hz, 1.00 / 2.05 Q).
   ============================================================ */
function lerpTable(min, max, step) {
  const a = [];
  for (let v = min; v <= max + 1e-9; v += step) a.push(Math.round(v * 1000) / 1000);
  return a;
}
function logFreqTable() {
  const vals = [];
  const add = (v) => { const n = Math.round(v); if (!vals.includes(n)) vals.push(n); };
  add(20);
  for (let i = 0; i <= 120; i++) add(20 * Math.pow(20000 / 20, i / 120));
  add(80); add(20000);
  vals.sort((a, b) => a - b);
  return vals;
}

const DSP_EQ_GAIN = lerpTable(-15, 15, 0.5);          // 0.5 dB steps
const DSP_EQ_FREQ = logFreqTable();
const DSP_EQ_Q = (() => {
  const a = [];
  for (let q = 40; q <= 400; q += 5) a.push(q);
  for (let q = 410; q <= 1600; q += 10) a.push(q);
  if (!a.includes(100)) a.push(100);
  if (!a.includes(205)) a.push(205);
  a.sort((x, y) => x - y);
  return a;
})();

function idxOf(table, target, prefer) {
  let best = 0, bestD = Infinity;
  for (let i = 0; i < table.length; i++) {
    const d = Math.abs(table[i] - target);
    if (d < bestD) { bestD = d; best = i; }
  }
  return prefer != null && table[prefer] === target ? prefer : best;
}

const IDX_GAIN0 = idxOf(DSP_EQ_GAIN, 0);
const IDX_FREQ80 = idxOf(DSP_EQ_FREQ, 80);
const IDX_FREQ20 = idxOf(DSP_EQ_FREQ, 20);
const IDX_FREQ20K = idxOf(DSP_EQ_FREQ, 20000);
const IDX_Q100 = idxOf(DSP_EQ_Q, 100);
const IDX_Q205 = idxOf(DSP_EQ_Q, 205);

/* Master / channel level 0..32 → dB. Step 32 is 0 dB (firmware default). */
const MASTER_DB = Array.from({ length: 33 }, (_, v) => {
  if (v <= 0) return -80;
  return Math.round((v - 32) * (80 / 32));
});
const CH_LEVEL_DB = MASTER_DB.slice();
const CH_GAIN_DB = Array.from({ length: 41 }, (_, v) => v); // 0..40 dB

const SLEEP_TIMES = [18, 30, 45, 60, 90, 120]; // 18 displayed as 20 min
const HPF_SLOPES = [6, 12, 18, 24];
const COMP_RATIO = [1.0, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 20];
const COMP_THRESH = lerpTable(-60, 0, 1);
const COMP_MAKEUP = lerpTable(0, 24, 1);
const GATE_THRESH = lerpTable(-80, 0, 1);
const GATE_DEPTH = lerpTable(-80, 0, 1);
const TIME_MS = [0, 1, 2, 3, 5, 7, 10, 15, 20, 30, 40, 50, 70, 100, 150, 200, 250, 300, 400, 500, 700, 1000, 1500, 2000, 3000];
const TONE_DB = lerpTable(-12, 12, 0.5);
const DUCK_RANGE = lerpTable(-60, 0, 1);
const DUCK_THRESH = lerpTable(-60, 0, 1);
const LIMIT_THRESH = lerpTable(-24, 0, 1);
const LIMIT_MAKEUP = lerpTable(0, 24, 1);
const LIMIT_ATK = [0.1, 0.3, 0.5, 1, 2, 3, 5, 8, 10, 15, 20, 30];
const LIMIT_HOLD = [0, 1, 2, 5, 10, 20, 30, 50, 100];
const LIMIT_REL = [10, 20, 30, 50, 70, 100, 150, 200, 300, 500, 700, 1000];
const FX_LEVEL_DB = lerpTable(-30, 6, 1);
const FX_RATE = [0.1, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0, 1.5, 2.0, 3.0, 5.0];
const FX_PCT = lerpTable(0, 100, 5);
const FX_WIDTH_MS = [1, 2, 3, 5, 7, 10, 15, 20, 30];
const FX_PREDELAY = [0, 5, 10, 15, 20, 30, 40, 50, 80, 100];
const FX_REV_TIME = ["Short", "Medium", "Long", "Huge"];
const FX_REV_TONE = ["Low", "Neutral", "High"];
const FX_REV_AMT = ["Low", "Medium", "High"];
const DELAY_BPM = lerpTable(40, 240, 1);
const DELAY_SUB = ["1:1", "1:2", "1:3", "1:4", "2:3", "3:4"];
const DELAY_MS = lerpTable(10, 1500, 10);
const MIX_DELAY = lerpTable(0, 50, 1);

const CH_NAMES = ["Channel 1", "Channel 2", "Channel 3", "Wireless 1", "Wireless 2", "AUX/BT/USB"];
const CH_SHORT = ["Channel 1", "Channel 2", "Channel 3", "Wireless 1", "Wireless 2", "AUX/BT/USB"];

const EQ_FACTORY = ["Speech", "Female Vocal", "Male Vocal", "Female Ballad", "Male Ballad", "Acoustic GTR"];
const OUT_EQ_FACTORY = ["Speech", "Karaoke", "Singer", "DJ", "EDM", "FRFR"];
const LIMIT_FACTORY = ["Speech", "KTV", "DJ", "Cafe", "Lite", "Heavy"];
const REV_FACTORY = ["Small Room", "Room Medium", "Room Medium Bright", "Room Large", "Hall Medium", "Hall Large"];
const CHO_FACTORY = ["Slow Light", "Slow Deep", "Fast Light", "Fast Deep", "Smooth Vibrato", "Medium Narrow"];
const DEL_FACTORY = ["Simple Quarters", "Simple Eights", "Simple Triples", "Simple 16ths", "Staggered Echo", "Bounce Wall"];
const GATE_FACTORY = ["Factory 1", "Factory 2", "Factory 3", "Factory 4", "Factory 5", "Factory 6"];
const COMP_FACTORY = ["Factory 1", "Factory 2", "Factory 3", "Factory 4", "Factory 5", "Factory 6"];

/* ============================================================
   State
   ============================================================ */
function makePeqBand(freqIdx, qIdx) {
  return { gain: IDX_GAIN0, freq: freqIdx, q: qIdx };
}
function makeOutBand(freqHz, qIdx) {
  return { gain: IDX_GAIN0, freq: idxOf(DSP_EQ_FREQ, freqHz), q: qIdx };
}
function makeGate() {
  return {
    on: false,
    threshold: idxOf(GATE_THRESH, -40),
    depth: idxOf(GATE_DEPTH, -60),
    attack: idxOf(TIME_MS, 5),
    hold: idxOf(TIME_MS, 50),
    release: idxOf(TIME_MS, 200),
  };
}
function makeComp() {
  return {
    on: false,
    threshold: idxOf(COMP_THRESH, -20),
    ratio: idxOf(COMP_RATIO, 4),
    knee: 0, // 0 Soft / values
    attack: idxOf(TIME_MS, 10),
    hold: idxOf(TIME_MS, 10),
    release: idxOf(TIME_MS, 100),
    makeup: idxOf(COMP_MAKEUP, 0),
  };
}
function makeChannel(i) {
  return {
    gain: 0,
    level: 32,
    phantom: false,
    hiz: false,
    eqOn: false,
    tone: { treb: idxOf(TONE_DB, 0), mid: idxOf(TONE_DB, 0), bass: idxOf(TONE_DB, 0) },
    peq: [
      makePeqBand(idxOf(DSP_EQ_FREQ, 80), IDX_Q100),
      makePeqBand(idxOf(DSP_EQ_FREQ, 250), IDX_Q100),
      makePeqBand(idxOf(DSP_EQ_FREQ, 1000), IDX_Q100),
      makePeqBand(idxOf(DSP_EQ_FREQ, 4000), IDX_Q100),
    ],
    hpf: { freq: IDX_FREQ20, slope: 1 }, // 12 dB default text
    fx: {
      reverb: { on: false, level: idxOf(FX_LEVEL_DB, 0) },
      chorus: { on: false, level: idxOf(FX_LEVEL_DB, 0) },
      delay: { on: false, level: idxOf(FX_LEVEL_DB, 0) },
      subsynth: { on: false, level: idxOf(FX_LEVEL_DB, 0) },
      echo: { on: false, level: idxOf(FX_LEVEL_DB, 0) },
    },
    gate: makeGate(),
    comp: makeComp(),
    userGate: emptyUsers(4),
    userComp: emptyUsers(4),
    userEq: emptyUsers(4),
  };
}
function emptyUsers(n) {
  return Array.from({ length: n }, (_, i) => ({ name: "User " + (i + 1), used: false, data: null }));
}

function defaultFx() {
  return {
    on: false,
    fxLevel: idxOf(FX_LEVEL_DB, 0),
    reverb: {
      on: false, level: idxOf(FX_LEVEL_DB, 0),
      time: 1, predelay: idxOf(FX_PREDELAY, 10), hi: 1, lo: 0,
    },
    chorus: {
      on: false, level: idxOf(FX_LEVEL_DB, 0),
      rate: idxOf(FX_RATE, 0.4), depth: idxOf(FX_PCT, 50), width: idxOf(FX_WIDTH_MS, 5),
    },
    delay: {
      on: false, level: idxOf(FX_LEVEL_DB, 0), sync: true,
      bpm: idxOf(DELAY_BPM, 120), sub: 0, time: idxOf(DELAY_MS, 470),
      feedback: idxOf(FX_PCT, 50), lpf: IDX_FREQ20K,
    },
    subsynth: { on: false, level: idxOf(FX_LEVEL_DB, 0) },
    echo: { on: false, level: idxOf(FX_LEVEL_DB, 0) },
    returns: {
      reverb: idxOf(FX_LEVEL_DB, 0),
      chorus: idxOf(FX_LEVEL_DB, 0),
      delay: idxOf(FX_LEVEL_DB, 0),
      subsynth: idxOf(FX_LEVEL_DB, 0),
      echo: idxOf(FX_LEVEL_DB, 0),
    },
    userReverb: emptyUsers(4),
    userChorus: emptyUsers(4),
    userDelay: emptyUsers(4),
  };
}

function defaultState() {
  const outBands = [80, 160, 315, 630, 1250, 2500, 5000, 10000].map((hz, i) =>
    makeOutBand(hz, i === 0 ? IDX_Q205 : IDX_Q100)
  );
  return {
    masterVolume: 32,
    masterMute: false,
    battery: 78,
    charging: false,
    batError: false,
    btConnected: false,
    w1: false,
    w2: false,
    systemLock: false,
    speakerName: "",
    firmware: "1.0.0",
    wirelessRx: "1.0.0",
    usbCharging: true,
    frontLed: true,
    lcdContrast: 50,
    eco: false,
    sleepOn: true,
    sleepTime: 0,
    batteryHealth: 100,
    timeToEmptyMin: 240,
    acPower: false,
    nfc: false,
    nfcBtAudio: true,
    nfcBtControl: true,
    pbSource: 1, // 0 Single, 1 Combined / MIX
    twsMode: 0, // 0 OFF, 1 MONO, 2 Left, 3 Right
    bassBoost: false,
    outputEqOn: false,
    outputBands: outBands,
    userOutEq: emptyUsers(4),
    limiter: {
      on: false,
      threshold: idxOf(LIMIT_THRESH, 0),
      makeup: idxOf(LIMIT_MAKEUP, 0),
      attack: idxOf(LIMIT_ATK, 5),
      hold: idxOf(LIMIT_HOLD, 10),
      release: idxOf(LIMIT_REL, 100),
      softKnee: false,
    },
    userLimiter: emptyUsers(4),
    mixout: {
      on: false,
      prePost: 0, // 0 Pre, 1 Post
      preset: "User",
      hpf: IDX_FREQ20,
      lpf: IDX_FREQ20K,
      delaySpk: 0,
      delayMix: 0,
      level: idxOf(FX_LEVEL_DB, 0),
    },
    ducking: {
      on: false,
      range: idxOf(DUCK_RANGE, 0),
      release: idxOf(TIME_MS, 0),
      sensor: [false, false, false, false, false],
      threshold: [idxOf(DUCK_THRESH, 0), idxOf(DUCK_THRESH, 0), idxOf(DUCK_THRESH, 0), idxOf(DUCK_THRESH, 0), idxOf(DUCK_THRESH, 0)],
    },
    fx: defaultFx(),
    channels: CH_NAMES.map((_, i) => makeChannel(i)),
    wireless: [
      { name: "W1 Mic", battery: 80, signal: "MID", version: "1.0.0", paired: false },
      { name: "W2 Mic", battery: 65, signal: "MID", version: "1.0.0", paired: false },
    ],
    pinCode: "123456",
    pendingBtName: "BT Device",
    soundcheckCh: 0,
    soundcheckDb: -100,
    roadieType: "Dynamic Microphone",
  };
}

let S = defaultState();

/* UI navigation state (not part of audio model) */
const UI = {
  page: "startup",
  popup: null,          // overlay id or null
  popupData: null,
  focus: 0,
  editing: false,
  yes: true,
  listScroll: 0,
  currentChannel: 0,
  currentPeqBand: 0,
  currentOutBand: 0,
  currentFx: "reverb",
  wirelessIndex: 0,     // 0 or 1
  jumpBeforeChVol: "startup",
  chVolTimer: null,
  pairTimer: null,
  pairLeft: 30,
  detectTick: 0,
  detectTimer: null,
  unlockHold: { ch1: false, ch3: false, start: 0, timer: null },
  knobAngle: 0,
  chAngle: [0, 0, 0],
};

/* Focus memory */
const PAGE_FOCUS_INVALID = -1;
const pageFocus = Object.create(null);
const pageLevel = {
  startup: 0, channelVolume: 0, lock: 0,
  mainMenu: 1,
  input: 2, ducking: 2, output: 2, limiter: 2, mixout: 2, fx: 2, settings: 2,
  inputCH12: 3, inputCHOthers: 3, duckingSensor: 3, duckingThreshold: 3,
  outputEQ: 3, limiterPresets: 3, limiterLoad: 3, limiterSave: 3, limiterDelete: 3,
  fxReverb: 3, fxChorus: 3, fxDelay: 3, fxSubsynth: 3, fxEcho: 3, fxReturns: 3,
  settingsTWS: 3, settingsWireless: 3, settingsNFC: 3, settingsEnergy: 3,
  settingsScreen: 3, settingsPbSource: 3,
  wirelessStatus1: 3, wirelessStatus2: 3,
  channelEQ: 4, channelFX: 4, outputBandSelect: 4,
  channelEQPresets: 4, channelEQLoad: 4, channelEQSave: 4, channelEQDelete: 4,
  outputEQPresets: 4, outputEQLoad: 4, outputEQSave: 4, outputEQDelete: 4,
  fxReverbPresets: 4, fxReverbLoad: 4, fxReverbSave: 4, fxReverbDelete: 4,
  fxChorusPresets: 4, fxChorusLoad: 4, fxChorusSave: 4, fxChorusDelete: 4,
  fxDelayPresets: 4, fxDelayLoad: 4, fxDelaySave: 4, fxDelayDelete: 4,
  channelGate: 4, channelCompressor: 4,
  eqTone: 5, eqPEQ: 5, eqHPF: 5, channelFXSub: 5, outputEQBand: 5,
  gatePresets: 5, gateLoad: 5, gateSave: 5, gateDelete: 5,
  compPresets: 5, compLoad: 5, compSave: 5, compDelete: 5,
  peqBand: 6,
  soundcheck: 0, soundcheckSum: 0,
  knobSnake: 0,
};
function focusSave(id, idx) { pageFocus[id] = idx; }
function focusGet(id) { return (pageFocus[id] == null) ? PAGE_FOCUS_INVALID : pageFocus[id]; }
function focusLevel(id) { return pageLevel[id] || 0; }
function focusClearDeeper(level) {
  for (const k of Object.keys(pageFocus)) {
    if ((pageLevel[k] || 0) > level) pageFocus[k] = PAGE_FOCUS_INVALID;
  }
}
function focusClearAll() {
  for (const k of Object.keys(pageFocus)) pageFocus[k] = PAGE_FOCUS_INVALID;
}

/* ============================================================
   Formatters
   ============================================================ */
function onOff(v) { return v ? "ON" : "OFF"; }
function fmtDb(v, space) { return (space === false) ? (v + "dB") : (v + " dB"); }
function fmtDb1(v) { return (v >= 0 ? v.toFixed(1) : v.toFixed(1)) + " dB"; }
function fmtHz(v) {
  if (v >= 1000 && v % 1000 === 0) return (v / 1000) + "kHz";
  if (v >= 10000) return Math.round(v / 1000) + "kHz";
  return v + " Hz";
}
function masterDbText(step) { return MASTER_DB[step] + " dB"; }
function chLevelText(step) { return CH_LEVEL_DB[step] + " dB"; }
function chGainText(step) { return CH_GAIN_DB[step] + " dB"; }
function eqGainText(i) { return fmtDb1(DSP_EQ_GAIN[i]); }
function eqFreqText(i) { return DSP_EQ_FREQ[i] + " Hz"; }
function eqQText(i) { return (DSP_EQ_Q[i] / 100).toFixed(2) + " "; }
function sleepText(i) {
  const t = SLEEP_TIMES[i] ?? 18;
  return (t === 18 ? 20 : t) + " min";
}
function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
function wrapEnum(i, n, dir) { return (i + dir + n * 8) % n; }
function stepIdx(i, dir, n) { return clamp(i + dir, 0, n - 1); }

function deepClone(o) { return JSON.parse(JSON.stringify(o)); }

/* ============================================================
   Icons (SVG, 10px / 64px lock)
   ============================================================ */
function icoWifi(n) {
  return `<span class="ico" title="W${n}"><svg width="12" height="10" viewBox="0 0 12 10" fill="none">
    <path d="M1 4.2C3.2 2.2 8.8 2.2 11 4.2" stroke="#d5d5d5" stroke-width="1.2"/>
    <path d="M3 6C4.4 4.8 7.6 4.8 9 6" stroke="#d5d5d5" stroke-width="1.2"/>
    <circle cx="6" cy="8.2" r="0.9" fill="#d5d5d5"/>
  </svg></span>${n}`;
}
function icoBt() {
  return `<span class="ico"><svg width="10" height="10" viewBox="0 0 10 10">
    <path d="M4.2 1.1 L4.2 8.9 L7.4 6.4 L4.9 5 L7.4 3.6 Z" fill="none" stroke="currentColor" stroke-width="1"/>
    <path d="M2.6 6.6 L4.9 5 L2.6 3.4" fill="none" stroke="currentColor" stroke-width="1"/>
  </svg></span>`;
}
function icoVol() {
  return `<span class="ico"><svg width="10" height="10" viewBox="0 0 10 10">
    <path d="M1.5 3.6h2L6 1.8v6.4L3.5 6.4h-2z" fill="currentColor"/>
    <path d="M7.2 3.2c.7.6.7 2 0 2.6" stroke="currentColor" fill="none" stroke-width="1"/>
  </svg></span>`;
}
function icoMute() {
  return `<span class="ico"><svg width="10" height="10" viewBox="0 0 10 10">
    <path d="M1.5 3.6h2L6 1.8v6.4L3.5 6.4h-2z" fill="currentColor"/>
    <path d="M7.1 3.3l2 3.4M9.1 3.3l-2 3.4" stroke="#e74c3c" stroke-width="1"/>
  </svg></span>`;
}
function icoLockSmall() {
  return `<svg width="8" height="10" viewBox="0 0 8 10">
    <rect x="1" y="4.2" width="6" height="4.6" rx="0.6" fill="#d5d5d5"/>
    <path d="M2.2 4.2V3a1.8 1.8 0 0 1 3.6 0v1.2" stroke="#d5d5d5" fill="none" stroke-width="1"/>
  </svg>`;
}
function icoLockBig() {
  return `<svg width="64" height="64" viewBox="0 0 64 64">
    <rect x="14" y="28" width="36" height="26" rx="3" fill="#d5d5d5"/>
    <path d="M20 28 V20 a12 12 0 0 1 24 0 v8" stroke="#d5d5d5" fill="none" stroke-width="5"/>
    <circle cx="32" cy="40" r="3.5" fill="#202830"/>
    <rect x="30.2" y="40" width="3.6" height="8" fill="#202830"/>
  </svg>`;
}
function icoBatt(pct, charging, error) {
  const fill = error ? "#e74c3c" : (pct <= 15 ? "#e74c3c" : "#d5d5d5");
  const w = Math.round(clamp(pct, 0, 100) / 100 * 9);
  return `<svg width="16" height="10" viewBox="0 0 16 10">
    <rect x="0.5" y="1.5" width="13" height="7" rx="0.8" stroke="${fill}" fill="none" stroke-width="1"/>
    <rect x="13.5" y="3.4" width="1.6" height="3.2" fill="${fill}"/>
    <rect x="1.8" y="2.8" width="${w}" height="4.4" fill="${fill}"/>
    ${charging ? `<path d="M8 1.2 L6.2 5.2 H8.4 L6.8 8.8 L10.2 4.6 H8 L9.6 1.2 Z" fill="#202830" stroke="#66D575" stroke-width="0.4"/>` : ""}
  </svg>`;
}

const SYM_RIGHT = "▸";

/* ============================================================
   DOM
   ============================================================ */
const el = {
  screen: document.getElementById("screen"),
  lcd: document.getElementById("lcd"),
  hint: document.getElementById("hintOut"),
  pageIndex: document.getElementById("pageIndex"),
  btnPages: document.getElementById("btnPages"),
  btnBack: document.getElementById("btnBack"),
  knobMaster: document.getElementById("knobMaster"),
  knobCh: [
    document.getElementById("knobCh1"),
    document.getElementById("knobCh2"),
    document.getElementById("knobCh3"),
  ],
};

function applyBrightness() {
  const b = clamp(S.lcdContrast, 10, 100);
  el.screen.style.filter = `brightness(${(0.35 + b / 100 * 0.65).toFixed(3)})`;
}


/* ============================================================
   Render helpers
   ============================================================ */
function statusBarHTML(opts) {
  const o = opts || {};
  const showLockSlot = o.startup === true; // lock icon only created on Startup
  const hideVol = o.startup && !S.masterMute;
  const volClass = S.masterMute ? "sb-vol muted" : (hideVol ? "sb-vol hidden" : "sb-vol");
  const volInner = S.masterMute
    ? icoMute() + "X"
    : icoVol() + " " + MASTER_DB[S.masterVolume];
  const w1 = S.w1 ? `<div class="sb-w1">${icoWifi(1)}</div>` : `<div class="sb-w1"></div>`;
  const w2 = S.w2 ? `<div class="sb-w2">${icoWifi(2)}</div>` : `<div class="sb-w2"></div>`;
  const lock = showLockSlot
    ? `<div class="sb-lock${S.systemLock ? " on" : ""}">${icoLockSmall()}</div>`
    : "";
  return `<div class="sb">
    ${w1}${w2}${lock}
    <div class="${volClass}">${volInner}</div>
    <div class="sb-bt${S.btConnected ? " on" : ""}">${icoBt()}</div>
    <div class="sb-batt">${icoBatt(S.battery, S.charging, S.batError)}</div>
    <div class="sb-pct">${S.battery}%</div>
  </div>`;
}

function navBarHTML(superName, subName, direction) {
  const dir = (direction == null) ? (subName ? SYM_RIGHT : "") : direction;
  const esc = (s) => String(s || "").replace(/&/g,"&amp;").replace(/</g,"&lt;");
  // Positions: super at (8,20); direction at 8+superW+2; sub at 8+superW+arrowW+4.
  // Approximate widths with a hidden measurer — use a canvas-free estimate:
  // Titillium 12 SemiBold ≈ 0.48em * font-size * length, font-size 12 → ~5.8px/char.
  const sw = measureText(superName || "", 12);
  const aw = dir ? measureText(dir, 12) : 0;
  const superX = 8;
  const dirX = 8 + sw + (superName ? 2 : 0);
  const subX = 8 + sw + aw + (superName && dir ? 4 : (superName ? 2 : 0));
  let html = "";
  if (superName) html += `<div class="nav-super" style="left:${superX}px">${esc(superName)}</div>`;
  if (dir) html += `<div class="nav-dir" style="left:${dirX}px">${esc(dir)}</div>`;
  if (subName) html += `<div class="nav-sub" style="left:${subX}px">${esc(subName)}</div>`;
  return html;
}

let _measureCanvas;
function measureText(text, size) {
  if (!text) return 0;
  if (!_measureCanvas) _measureCanvas = document.createElement("canvas");
  const ctx = _measureCanvas.getContext("2d");
  ctx.font = `600 ${size}px "Titillium Web", sans-serif`;
  return Math.ceil(ctx.measureText(text).width);
}

function listHTML(items, focus, editing, scroll) {
  const ROW = 22;
  const VIEW = 86; // 90 - pad 2*2
  const maxScroll = Math.max(0, items.length * ROW - VIEW);
  let sc = scroll;
  if (sc == null) {
    const top = focus * ROW;
    if (top < UI.listScroll) sc = top;
    else if (top + ROW > UI.listScroll + VIEW) sc = top + ROW - VIEW;
    else sc = UI.listScroll;
    sc = clamp(sc, 0, maxScroll);
    UI.listScroll = sc;
  } else {
    UI.listScroll = clamp(sc, 0, maxScroll);
  }
  const rows = items.map((it, i) => {
    const cls = [
      "row",
      i === focus ? "focused" : "",
      i === focus && editing ? "editing" : "",
      it.disabled ? "disabled" : "",
    ].filter(Boolean).join(" ");
    const right = it.right == null ? "" : it.right;
    const isSym = right === SYM_RIGHT || it.symbol;
    const leftOverflow = measureText(it.left || "", 14) > 100;
    const leftCls = "row-l" + (i === focus && leftOverflow ? " marquee" : "");
    const leftInner = (i === focus && leftOverflow)
      ? `<span>${escHtml(it.left)}&nbsp;&nbsp;${escHtml(it.left)}</span>`
      : escHtml(it.left);
    return `<div class="${cls}" data-i="${i}">
      <div class="${leftCls}">${leftInner}</div>
      ${right !== "" ? `<div class="row-r${isSym ? " sym" : ""}">${escHtml(right)}</div>` : ""}
    </div>`;
  }).join("");
  return `<div class="list"><div style="transform:translateY(${-UI.listScroll}px)">${rows}</div></div>`;
}

function escHtml(s) {
  return String(s ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
}

function arcSVG(value, max, muted) {
  // Arc at (39,45) 81×87. LVGL arc bg angles 135..45 (270° sweep).
  // Circle is centered in the 81×81 of the widget; widget is 81×87.
  const cx = 40.5, cy = 40.5, r = 36;
  const start = 135 * Math.PI / 180;
  const end = (135 + 270) * Math.PI / 180; // 45° past 360 = 405°
  const t = max <= 0 ? 0 : clamp(value / max, 0, 1);
  const a1 = start;
  const a2 = start + t * (end - start);
  const color = muted ? "#e74c3c" : "#66D575";
  function pt(a) { return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; }
  function arcPath(a0, a1) {
    const large = (a1 - a0) > Math.PI ? 1 : 0;
    const p0 = pt(a0), p1 = pt(a1);
    return `M ${p0[0].toFixed(2)} ${p0[1].toFixed(2)} A ${r} ${r} 0 ${large} 1 ${p1[0].toFixed(2)} ${p1[1].toFixed(2)}`;
  }
  const knob = pt(a2);
  const track = arcPath(start, end);
  const prog = t > 0.001 ? arcPath(a1, a2) : "";
  return `<div class="vol-arc-wrap"><svg viewBox="0 0 81 87">
    <path d="${track}" fill="none" stroke="#000" stroke-width="4" stroke-linecap="butt"/>
    ${prog ? `<path d="${prog}" fill="none" stroke="${color}" stroke-width="4" stroke-linecap="butt"/>` : ""}
    <circle cx="${knob[0].toFixed(2)}" cy="${knob[1].toFixed(2)}" r="3.2" fill="${color}"/>
  </svg></div>`;
}

function popupConfirmHTML(title, yes, no, yesSel) {
  const y = yes || "Yes";
  const n = no || "No";
  return `<div class="popup-dim">
    <div class="popup-box">
      <div class="popup-border"></div>
      <div class="popup-title">${escHtml(title)}</div>
      <div class="popup-yes${yesSel ? " sel" : ""}">${escHtml(y)}</div>
      <div class="popup-no${!yesSel ? " sel" : ""}">${escHtml(n)}</div>
    </div>
  </div>`;
}
function popupMessageHTML(title, extra) {
  return `<div class="popup-dim">
    <div class="popup-box wide">
      <div class="popup-border" style="width:136px;height:104px"></div>
      <div class="popup-title msg">${escHtml(title)}</div>
      ${extra || ""}
    </div>
  </div>`;
}

/* ============================================================
   Page registry — built after helpers
   ============================================================ */
const PAGES = {};
const PAGE_LIST = []; // for jump index

function defPage(id, rec) {
  rec.id = id;
  PAGES[id] = rec;
  if (!rec.hiddenFromIndex) PAGE_LIST.push(rec);
}

function ch() { return S.channels[UI.currentChannel]; }

function enterPage(id, opts) {
  const o = opts || {};
  const prev = UI.page;
  const rec = PAGES[id];
  if (!rec) { console.warn("unknown page", id); return; }
  if (prev === "knobSnake" && id !== "knobSnake") snakeStop();

  if (UI.chVolTimer && id !== "channelVolume") {
    clearTimeout(UI.chVolTimer);
    UI.chVolTimer = null;
  }
  if (UI.page !== id && !o.keepPopup) {
    // leaving a real page
  }

  if (id === "startup") {
    focusClearAll();
  } else if (!o.noClearDeeper) {
    // When going back to a shallower level, clear deeper focus
    const newLv = focusLevel(id);
    const oldLv = focusLevel(prev);
    if (newLv < oldLv) focusClearDeeper(newLv);
  }

  UI.page = id;
  UI.editing = false;
  UI.popup = null;
  UI.popupData = null;
  UI.yes = true;
  UI.listScroll = 0;

  const saved = focusGet(id);
  if (saved !== PAGE_FOCUS_INVALID) UI.focus = saved;
  else if (typeof rec.defaultFocus === "function") UI.focus = rec.defaultFocus();
  else UI.focus = rec.defaultFocus || 0;

  if (rec.onEnter) rec.onEnter(o);
  render();
}

function openPopup(id, data) {
  UI.popup = id;
  UI.popupData = data || {};
  UI.yes = true;
  UI.editing = false;
  if (PAGES[id] && PAGES[id].onEnter) PAGES[id].onEnter(data);
  render();
}
function closePopup() {
  if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; }
  if (UI.detectTimer) { clearInterval(UI.detectTimer); UI.detectTimer = null; }
  UI.popup = null;
  UI.popupData = null;
  render();
}

function hintFor() {
  if (UI.popup) {
    const p = PAGES[UI.popup];
    if (p && p.hint) return p.hint();
    return "ROTATE: SELECT   ENTER: OK   ESC: BACK";
  }
  const rec = PAGES[UI.page];
  if (rec && rec.hint) return rec.hint();
  if (UI.editing) return "ROTATE: ADJUST   ENTER: OK   ESC: CANCEL";
  return "ROTATE: SELECT   ENTER: OK   ESC: BACK";
}

function render() {
  const rec = PAGES[UI.page];
  if (!rec) return;
  let html = rec.render();
  if (UI.popup && PAGES[UI.popup]) {
    html += PAGES[UI.popup].render();
  }
  el.lcd.innerHTML = html;
  el.hint.textContent = hintFor();
  applyBrightness();
  syncKnobs();
}

function saveCurrentFocus() {
  if (!UI.popup) focusSave(UI.page, UI.focus);
}

function moveFocus(dir, count) {
  if (count <= 0) return;
  const items = currentItems();
  let i = UI.focus;
  if (dir > 0 && i < count - 1) i++;
  else if (dir < 0 && i > 0) i--;
  // skip? keep simple, no wrap (firmware does not wrap)
  if (i !== UI.focus) {
    UI.focus = i;
    saveCurrentFocus();
  }
}

function currentItems() {
  const rec = PAGES[UI.popup ? UI.popup : UI.page];
  if (rec && rec.items) {
    const its = rec.items();
    return Array.isArray(its) ? its : [];
  }
  return [];
}

/* ============================================================
   Input dispatch
   ============================================================ */
function onRotate(dir) {
  if (UI.popup) {
    const p = PAGES[UI.popup];
    if (p && p.rotate) { p.rotate(dir); render(); return; }
    // default confirm: CW/CCW switches Yes/No
    if (p && p.type === "confirm") {
      UI.yes = dir < 0 ? true : (dir > 0 ? false : UI.yes);
      // actually both directions toggle? Firmware: CW/CCW switch selection
      if (dir !== 0) UI.yes = !UI.yes;
      // Wait, better: CW goes to No, CCW to Yes if Yes is left
      UI.yes = dir < 0;
      render();
    }
    return;
  }
  const rec = PAGES[UI.page];
  if (rec && rec.rotate) { rec.rotate(dir); render(); return; }
  if (rec && rec.type === "list") {
    if (UI.editing) {
      const items = rec.items();
      const it = items[UI.focus];
      if (it && it.adjust) it.adjust(dir);
    } else {
      const items = rec.items();
      moveFocus(dir, items.length);
    }
    render();
  }
}

function onClick() {
  if (UI.popup) {
    const p = PAGES[UI.popup];
    if (p && p.click) { p.click(); return; }
    if (p && p.type === "confirm") {
      const d = UI.popupData || {};
      const stay = d.noAutoClose;
      if (UI.yes) {
        if (d.onYes) d.onYes();
      } else {
        if (d.onNo) d.onNo();
      }
      if (!stay) closePopup();
      else render();
    }
    return;
  }
  const rec = PAGES[UI.page];
  if (rec && rec.click) { rec.click(); return; }
  if (rec && rec.type === "list") {
    const items = rec.items();
    const it = items[UI.focus];
    if (!it || it.disabled) return;
    if (it.go) {
      saveCurrentFocus();
      enterPage(it.go);
      return;
    }
    if (it.action) {
      saveCurrentFocus();
      it.action();
      return;
    }
    if (it.toggle != null) {
      it.toggle();
      render();
      return;
    }
    if (it.adjust) {
      UI.editing = !UI.editing;
      render();
      return;
    }
  }
}

function onBack() {
  if (UI.popup) {
    const p = PAGES[UI.popup];
    if (p && p.back) { p.back(); return; }
    closePopup();
    return;
  }
  const rec = PAGES[UI.page];
  if (UI.editing) {
    UI.editing = false;
    render();
    return;
  }
  if (rec && rec.back) { rec.back(); return; }
  if (rec && rec.backPage) {
    enterPage(rec.backPage);
  }
}

function listPageRotate(dir) {
  const rec = PAGES[UI.page];
  const items = rec.items();
  if (UI.editing) {
    const it = items[UI.focus];
    if (it && it.adjust) it.adjust(dir);
  } else {
    moveFocus(dir, items.length);
  }
}

function standardListPage(id, cfg) {
  defPage(id, {
    type: "list",
    title: cfg.title,
    group: cfg.group,
    label: cfg.label || id,
    backPage: cfg.backPage,
    defaultFocus: cfg.defaultFocus || 0,
    items: cfg.items,
    render() {
      const items = this.items();
      if (UI.focus >= items.length) UI.focus = Math.max(0, items.length - 1);
      const t = typeof this.title === "function" ? this.title() : this.title;
      return statusBarHTML() +
        navBarHTML(t.super, t.sub, t.dir) +
        listHTML(items, UI.focus, UI.editing);
    },
    rotate: listPageRotate,
    hint() {
      return UI.editing
        ? "ROTATE: ADJUST   ENTER: OK   ESC: CANCEL"
        : "ROTATE: SELECT   ENTER: OPEN   ESC: BACK";
    },
    back: cfg.back,
    click: cfg.click,
    onEnter: cfg.onEnter,
  });
}

function confirmPopup(id, cfg) {
  defPage(id, {
    type: "confirm",
    hiddenFromIndex: cfg.hiddenFromIndex === false ? false : true,
    label: cfg.label || id,
    group: cfg.group || "Popups",
    render() {
      const d = UI.popupData || {};
      const title = d.title || cfg.title || "";
      return popupConfirmHTML(title, d.yes || cfg.yes, d.no || cfg.no, UI.yes);
    },
    rotate(dir) { UI.yes = dir < 0; },
    click() {
      const d = UI.popupData || {};
      if (UI.yes) { if (d.onYes) d.onYes(); else if (cfg.onYes) cfg.onYes(d); }
      else { if (d.onNo) d.onNo(); else if (cfg.onNo) cfg.onNo(d); }
      if (!(d.noAutoClose || cfg.noAutoClose)) closePopup();
      else render();
    },
    back() { closePopup(); },
    hint: () => "ROTATE: YES/NO   ENTER: OK   ESC: BACK",
  });
}

function messagePopup(id, cfg) {
  defPage(id, {
    type: "message",
    hiddenFromIndex: cfg.hiddenFromIndex === false ? false : true,
    label: cfg.label || id,
    group: cfg.group || "Popups",
    render() {
      const d = UI.popupData || {};
      return popupMessageHTML(d.title || cfg.title || "", d.extra || "");
    },
    rotate() {},
    click() { if (cfg.click) cfg.click(); else closePopup(); },
    back() { closePopup(); },
    onEnter: cfg.onEnter,
    hint: () => "ENTER / ESC: CLOSE",
  });
}


/* ============================================================
   Easter egg — Knob Snake
   On Startup: CW, CW, CCW, CCW, CW, CCW, then press.
   Volume is restored if the sequence succeeds.
   ============================================================ */
const EGG_SEQ = [1, 1, -1, -1, 1, -1];
const egg = { buf: [], vol: null, t: 0 };

function eggReset() {
  egg.buf = [];
  egg.vol = null;
  egg.t = 0;
}
function eggNote(dir) {
  const now = Date.now();
  if (egg.t && now - egg.t > 3000) eggReset();
  if (!egg.buf.length) egg.vol = S.masterVolume;
  egg.buf.push(dir);
  egg.t = now;
  if (egg.buf.length > EGG_SEQ.length) {
    egg.buf.shift();
    // after overflow, volume snapshot is no longer meaningful for a clean restore
  }
}
function eggArmed() {
  return egg.buf.length === EGG_SEQ.length &&
    egg.buf.every((v, i) => v === EGG_SEQ[i]);
}

const SNAKE_COLS = 20;
const SNAKE_ROWS = 14;
const SNAKE_CELL = 8;
const SNAKE_BEST_KEY = "tymphany-knob-snake-best";

function snakeLoadBest() {
  try { return Math.max(0, parseInt(localStorage.getItem(SNAKE_BEST_KEY) || "0", 10) || 0); }
  catch (e) { return 0; }
}
function snakeSaveBest(v) {
  try { localStorage.setItem(SNAKE_BEST_KEY, String(v)); } catch (e) {}
}

const SNAKE = {
  body: [],
  dir: { x: 1, y: 0 },
  pending: null,
  food: { x: 14, y: 7 },
  score: 0,
  best: snakeLoadBest(),
  phase: "ready", // ready | run | pause | dead
  timer: null,
  yes: true, // Retry selected on game-over
};

function snakeStop() {
  if (SNAKE.timer) { clearInterval(SNAKE.timer); SNAKE.timer = null; }
}
function snakeInterval() {
  return Math.max(80, 180 - SNAKE.score * 6);
}
function snakeRestartTimer() {
  snakeStop();
  if (SNAKE.phase !== "run") return;
  SNAKE.timer = setInterval(snakeTick, snakeInterval());
}
function snakeSame(a, b) { return a.x === b.x && a.y === b.y; }
function snakeOccupies(x, y, includeHead) {
  const start = includeHead ? 0 : 1;
  for (let i = start; i < SNAKE.body.length; i++) {
    if (SNAKE.body[i].x === x && SNAKE.body[i].y === y) return true;
  }
  return false;
}
function snakePlaceFood() {
  const free = [];
  for (let y = 0; y < SNAKE_ROWS; y++) {
    for (let x = 0; x < SNAKE_COLS; x++) {
      if (!snakeOccupies(x, y, true)) free.push({ x, y });
    }
  }
  if (!free.length) return false;
  SNAKE.food = free[Math.floor(Math.random() * free.length)];
  return true;
}
function snakeResetBoard() {
  snakeStop();
  SNAKE.body = [{ x: 4, y: 7 }, { x: 5, y: 7 }, { x: 6, y: 7 }];
  SNAKE.dir = { x: 1, y: 0 };
  SNAKE.pending = null;
  SNAKE.score = 0;
  SNAKE.phase = "ready";
  SNAKE.yes = true;
  snakePlaceFood();
}
function snakeTurn(dir) {
  // dir +1 = CW = turn right relative to heading; -1 = CCW = turn left
  if (SNAKE.phase !== "run") return;
  const d = SNAKE.dir;
  const next = dir > 0 ? { x: -d.y, y: d.x } : { x: d.y, y: -d.x };
  // reject immediate reverse if somehow queued (relative turn cannot reverse in one step)
  SNAKE.pending = next;
}
function snakeDie() {
  snakeStop();
  SNAKE.phase = "dead";
  SNAKE.yes = true;
  if (SNAKE.score > SNAKE.best) {
    SNAKE.best = SNAKE.score;
    snakeSaveBest(SNAKE.best);
  }
}
function snakeTick() {
  if (SNAKE.phase !== "run") return;
  if (SNAKE.pending) {
    SNAKE.dir = SNAKE.pending;
    SNAKE.pending = null;
  }
  const head = SNAKE.body[SNAKE.body.length - 1];
  let nx = head.x + SNAKE.dir.x;
  let ny = head.y + SNAKE.dir.y;
  nx = (nx + SNAKE_COLS) % SNAKE_COLS;
  ny = (ny + SNAKE_ROWS) % SNAKE_ROWS;
  if (snakeOccupies(nx, ny, true)) {
    snakeDie();
    render();
    return;
  }
  SNAKE.body.push({ x: nx, y: ny });
  if (nx === SNAKE.food.x && ny === SNAKE.food.y) {
    SNAKE.score += 1;
    if (SNAKE.score > SNAKE.best) {
      SNAKE.best = SNAKE.score;
      snakeSaveBest(SNAKE.best);
    }
    if (!snakePlaceFood()) {
      // filled the board — treat as a win / death splash with score kept
      snakeDie();
    } else {
      snakeRestartTimer(); // speed up
    }
  } else {
    SNAKE.body.shift();
  }
  render();
}
function snakeStartRun() {
  if (SNAKE.phase === "dead") snakeResetBoard();
  SNAKE.phase = "run";
  SNAKE.pending = null;
  snakeRestartTimer();
}
function snakeCellStyle(x, y) {
  return `left:${x * SNAKE_CELL}px;top:${y * SNAKE_CELL}px`;
}
function snakeFieldHTML() {
  const showCells = SNAKE.phase !== "ready";
  const cells = showCells ? SNAKE.body.map((c, i) => {
    const cls = [
      "snake-cell",
      i === SNAKE.body.length - 1 ? "head" : "",
      SNAKE.phase === "dead" ? "dead" : "",
    ].filter(Boolean).join(" ");
    return `<div class="${cls}" style="${snakeCellStyle(c.x, c.y)}"></div>`;
  }) : [];
  if (showCells) cells.push(`<div class="snake-cell food" style="${snakeCellStyle(SNAKE.food.x, SNAKE.food.y)}"></div>`);
  let overlay = "";
  if (SNAKE.phase === "ready") {
    overlay = `<div class="snake-splash">
      <div class="sp-title">SNAKE</div>
      <div class="sp-sub">ROTATE: STEER
ENTER: START</div>
    </div>`;
  } else if (SNAKE.phase === "pause") {
    overlay = `<div class="snake-pause">
      <div class="sp-title">PAUSED</div>
      <div class="sp-sub">ENTER: RESUME
ESC: EXIT</div>
    </div>`;
  }
  let pop = "";
  if (SNAKE.phase === "dead") {
    pop = popupConfirmHTML("Game Over\nScore " + SNAKE.score, "Retry", "Exit", SNAKE.yes);
  }
  return `<div class="snake-hud">
      <span class="hud-title">SNAKE</span>
      <span>${SNAKE.score}</span>
      <span class="hud-best">BEST ${SNAKE.best}</span>
    </div>
    <div class="snake-field">${cells.join("")}${overlay}</div>${pop}`;
}

defPage("knobSnake", {
  type: "game",
  label: "Snake",
  group: "Core",
  hiddenFromIndex: true,
  render() { return snakeFieldHTML(); },
  onEnter() { snakeResetBoard(); },
  rotate(dir) {
    if (SNAKE.phase === "ready") return;
    if (SNAKE.phase === "dead") { SNAKE.yes = dir < 0; return; }
    if (SNAKE.phase === "pause") return;
    snakeTurn(dir);
  },
  click() {
    if (SNAKE.phase === "ready") { snakeStartRun(); render(); return; }
    if (SNAKE.phase === "run") { snakeStop(); SNAKE.phase = "pause"; render(); return; }
    if (SNAKE.phase === "pause") { snakeStartRun(); render(); return; }
    if (SNAKE.phase === "dead") {
      if (SNAKE.yes) { snakeResetBoard(); snakeStartRun(); render(); }
      else { enterPage("startup"); }
    }
  },
  back() {
    if (SNAKE.phase === "run") { snakeStop(); SNAKE.phase = "pause"; render(); return; }
    snakeStop();
    enterPage("startup");
  },
  hint() {
    if (SNAKE.phase === "ready") return "ROTATE: STEER   ENTER: START   ESC: EXIT";
    if (SNAKE.phase === "run") return "ROTATE: TURN   ENTER: PAUSE   ESC: EXIT";
    if (SNAKE.phase === "pause") return "ENTER: RESUME   ESC: EXIT";
    return "ROTATE: RETRY/EXIT   ENTER: OK   ESC: EXIT";
  },
});

/* ============================================================
   Pages: Startup, Main Menu, Lock, Channel Volume
   ============================================================ */
defPage("startup", {
  type: "startup",
  label: "Startup",
  group: "Core",
  render() {
    return statusBarHTML({ startup: true }) +
      `<div class="arc-page">
        <div class="spk-name">${escHtml(S.speakerName)}</div>
        ${arcSVG(S.masterVolume, 32, S.masterMute)}
        <div class="vol-label">${escHtml(masterDbText(S.masterVolume))}</div>
      </div>`;
  },
  rotate(dir) {
    S.masterVolume = clamp(S.masterVolume + dir, 0, 32);
    eggNote(dir);
  },
  click() {
    if (eggArmed()) {
      const restore = egg.vol;
      eggReset();
      if (restore != null) S.masterVolume = restore;
      enterPage("knobSnake");
      return;
    }
    eggReset();
    enterPage("mainMenu");
  },
  back() { eggReset(); /* stay */ },
  hint: () => "ROTATE: VOLUME   ENTER: MAIN MENU",
});

defPage("mainMenu", {
  type: "list",
  label: "Main Menu",
  group: "Core",
  backPage: "startup",
  items() {
    return [
      { left: "Input",    right: SYM_RIGHT, symbol: true, go: "input" },
      { left: "Ducking",  right: SYM_RIGHT, symbol: true, go: "ducking" },
      { left: "Output",   right: SYM_RIGHT, symbol: true, go: "output" },
      { left: "Limiter",  right: SYM_RIGHT, symbol: true, go: "limiter" },
      { left: "Mixout",   right: SYM_RIGHT, symbol: true, go: "mixout" },
      { left: "FX",       right: SYM_RIGHT, symbol: true, go: "fx" },
      { left: "Settings", right: SYM_RIGHT, symbol: true, go: "settings" },
    ];
  },
  render() {
    return statusBarHTML() + navBarHTML("Main Menu") +
      listHTML(this.items(), UI.focus, false);
  },
  rotate: listPageRotate,
  hint: () => "ROTATE: SELECT   ENTER: OPEN   ESC: STARTUP",
  back() { enterPage("startup"); },
});

defPage("lock", {
  type: "lock",
  label: "System Lock",
  group: "Core",
  render() {
    return `<div class="lock-img">${icoLockBig()}</div>
      <div class="lock-hint">To unlock, press \n1st and 3rd knobs \nfor 3 seconds.</div>`;
  },
  rotate() {},
  click() {},
  back() {},
  hint: () => "HOLD CH1 + CH3 FOR 3 SECONDS TO UNLOCK",
});

defPage("channelVolume", {
  type: "channelVolume",
  label: "Channel Volume",
  group: "Core",
  render() {
    const c = ch();
    return statusBarHTML() +
      `<div class="arc-page">
        <div class="ch-name">${escHtml(CH_NAMES[UI.currentChannel])}</div>
        ${arcSVG(c.level, 32, false)}
        <div class="vol-label">${escHtml(chLevelText(c.level))}</div>
      </div>`;
  },
  rotate(dir) {
    // Master key on this page is a no-op for volume; CH knobs adjust.
    armChVolTimer();
  },
  click() { armChVolTimer(); },
  back() { leaveChannelVolume(); },
  onEnter() { armChVolTimer(); },
  hint: () => "CH1/CH2/CH3: VOLUME   ESC: BACK   AUTO-CLOSE 3s",
});

function armChVolTimer() {
  if (UI.chVolTimer) clearTimeout(UI.chVolTimer);
  UI.chVolTimer = setTimeout(() => {
    UI.chVolTimer = null;
    if (UI.page === "channelVolume") leaveChannelVolume();
  }, 3000);
}
function leaveChannelVolume() {
  if (UI.chVolTimer) { clearTimeout(UI.chVolTimer); UI.chVolTimer = null; }
  enterPage(UI.jumpBeforeChVol || "startup");
}
function openChannelVolume(chIndex, dir) {
  if (UI.page === "lock") return;
  if (UI.page !== "channelVolume") {
    UI.jumpBeforeChVol = UI.page;
    UI.currentChannel = chIndex;
    enterPage("channelVolume", { noClearDeeper: true });
  } else {
    UI.currentChannel = chIndex;
  }
  if (dir) {
    const c = S.channels[chIndex];
    c.level = clamp(c.level + dir, 0, 32);
  }
  armChVolTimer();
  render();
}

/* ============================================================
   Input tree
   ============================================================ */
standardListPage("input", {
  title: { super: "Main Menu", sub: "Input" },
  label: "Input",
  group: "Input",
  backPage: "mainMenu",
  items() {
    return CH_NAMES.map((n, i) => ({
      left: n, right: SYM_RIGHT, symbol: true,
      action() {
        UI.currentChannel = i;
        enterPage(i <= 1 ? "inputCH12" : "inputCHOthers");
      },
    }));
  },
});

function inputCH12Items() {
  const c = ch();
  return [
    { left: "Gain", right: chGainText(c.gain), adjust(d) { c.gain = stepIdx(c.gain, d, CH_GAIN_DB.length); } },
    { left: "Level", right: chLevelText(c.level), adjust(d) { c.level = stepIdx(c.level, d, 33); } },
    { left: "Phantom Power", right: onOff(c.phantom), toggle() { c.phantom = !c.phantom; } },
    { left: "HiZ", right: onOff(c.hiz), toggle() { c.hiz = !c.hiz; } },
    { left: "EQ", right: SYM_RIGHT, symbol: true, go: "channelEQ" },
    { left: "FX", right: SYM_RIGHT, symbol: true, go: "channelFX" },
    { left: "Gate", right: SYM_RIGHT, symbol: true, go: "channelGate" },
    { left: "Compressor", right: SYM_RIGHT, symbol: true, go: "channelCompressor" },
  ];
}
standardListPage("inputCH12", {
  title() { return { super: "Input", sub: CH_NAMES[UI.currentChannel] }; },
  label: "Input CH1/CH2",
  group: "Input",
  backPage: "input",
  items: inputCH12Items,
});
standardListPage("inputCHOthers", {
  title() { return { super: "Input", sub: CH_NAMES[UI.currentChannel] }; },
  label: "Input CH3 / Wireless / AUX",
  group: "Input",
  backPage: "input",
  items() {
    const c = ch();
    return [
      { left: "Level", right: chLevelText(c.level), adjust(d) { c.level = stepIdx(c.level, d, 33); } },
      { left: "EQ", right: SYM_RIGHT, symbol: true, go: "channelEQ" },
      { left: "FX", right: SYM_RIGHT, symbol: true, go: "channelFX" },
      { left: "Gate", right: SYM_RIGHT, symbol: true, go: "channelGate" },
      { left: "Compressor", right: SYM_RIGHT, symbol: true, go: "channelCompressor" },
    ];
  },
});

function backToInputChannel() {
  enterPage(UI.currentChannel <= 1 ? "inputCH12" : "inputCHOthers");
}

standardListPage("channelEQ", {
  title() { return { super: CH_NAMES[UI.currentChannel], sub: "EQ" }; },
  label: "Channel EQ",
  group: "Input",
  items() {
    const c = ch();
    return [
      { left: "Channel EQ", right: onOff(c.eqOn), toggle() { c.eqOn = !c.eqOn; } },
      { left: "TONE", right: SYM_RIGHT, symbol: true, go: "eqTone" },
      { left: "PEQ", right: SYM_RIGHT, symbol: true, go: "eqPEQ" },
      { left: "HPF", right: SYM_RIGHT, symbol: true, go: "eqHPF" },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupChannelEQReset", {
          title: "Reset Channel EQ?",
          onYes() { resetChannelEQ(ch()); },
        });
      } },
      { left: "Presets", right: SYM_RIGHT, symbol: true, go: "channelEQPresets" },
    ];
  },
  back: backToInputChannel,
});

function resetChannelEQ(c) {
  c.eqOn = false;
  c.tone = { treb: idxOf(TONE_DB, 0), mid: idxOf(TONE_DB, 0), bass: idxOf(TONE_DB, 0) };
  c.peq = [
    makePeqBand(idxOf(DSP_EQ_FREQ, 80), IDX_Q100),
    makePeqBand(idxOf(DSP_EQ_FREQ, 250), IDX_Q100),
    makePeqBand(idxOf(DSP_EQ_FREQ, 1000), IDX_Q100),
    makePeqBand(idxOf(DSP_EQ_FREQ, 4000), IDX_Q100),
  ];
  c.hpf = { freq: IDX_FREQ20, slope: 1 };
}

standardListPage("eqTone", {
  title: { super: "EQ", sub: "TONE" },
  label: "EQ Tone",
  group: "Input",
  backPage: "channelEQ",
  items() {
    const t = ch().tone;
    const row = (key, label) => ({
      left: label, right: fmtDb1(TONE_DB[t[key]]).replace(" dB", "dB"),
      adjust(d) { t[key] = stepIdx(t[key], d, TONE_DB.length); },
    });
    return [row("treb", "Treb"), row("mid", "Mid"), row("bass", "Bass")];
  },
});

standardListPage("eqPEQ", {
  title: { super: "EQ", sub: "PEQ" },
  label: "EQ PEQ",
  group: "Input",
  backPage: "channelEQ",
  items() {
    return ["Band1", "Band2", "Band3", "Band4"].map((n, i) => ({
      left: n, right: SYM_RIGHT, symbol: true,
      action() { UI.currentPeqBand = i; enterPage("peqBand"); },
    }));
  },
});

standardListPage("peqBand", {
  title() { return { super: "PEQ", sub: "Band" + (UI.currentPeqBand + 1) }; },
  label: "PEQ Band",
  group: "Input",
  backPage: "eqPEQ",
  items() {
    const b = ch().peq[UI.currentPeqBand];
    return [
      { left: "Gain", right: eqGainText(b.gain), adjust(d) { b.gain = stepIdx(b.gain, d, DSP_EQ_GAIN.length); } },
      { left: "Freq", right: eqFreqText(b.freq), adjust(d) { b.freq = stepIdx(b.freq, d, DSP_EQ_FREQ.length); } },
      { left: "Q", right: eqQText(b.q), adjust(d) { b.q = stepIdx(b.q, d, DSP_EQ_Q.length); } },
    ];
  },
});

standardListPage("eqHPF", {
  title: { super: "EQ", sub: "HPF" },
  label: "EQ HPF",
  group: "Input",
  backPage: "channelEQ",
  items() {
    const h = ch().hpf;
    return [
      { left: "Freq", right: DSP_EQ_FREQ[h.freq] + " Hz", adjust(d) { h.freq = stepIdx(h.freq, d, DSP_EQ_FREQ.length); } },
      { left: "Slope", right: HPF_SLOPES[h.slope] + " dB", adjust(d) { h.slope = stepIdx(h.slope, d, HPF_SLOPES.length); } },
    ];
  },
});

/* Channel EQ presets */
function presetMenu(id, cfg) {
  standardListPage(id, {
    title: cfg.title,
    label: cfg.label,
    group: cfg.group,
    backPage: cfg.backPage,
    items() {
      return [
        { left: "Load Preset", right: SYM_RIGHT, symbol: true, go: cfg.load },
        { left: "Save Preset", right: SYM_RIGHT, symbol: true, go: cfg.save },
        { left: "Delete Preset", right: SYM_RIGHT, symbol: true, go: cfg.del },
      ];
    },
  });
}
function loadPresetPage(id, cfg) {
  standardListPage(id, {
    title: { super: "Presets", sub: "Load Preset" },
    label: cfg.label,
    group: cfg.group,
    backPage: cfg.back,
    items() {
      const factory = cfg.factory.map((name, i) => ({
        left: name,
        action() {
          openPopup(cfg.popup, {
            title: cfg.loadTitle ? cfg.loadTitle(name) : ("Load " + name + " Preset?"),
            onYes() { cfg.applyFactory(i); },
          });
        },
      }));
      const users = cfg.users().map((u, i) => ({
        left: u.used ? u.name : ("User " + (i + 1)),
        disabled: !u.used && cfg.requireUsed !== false ? false : false,
        action() {
          if (!u.used) {
            openPopup(cfg.popup, { title: "User " + (i + 1) + " is empty", onYes() {}, yes: "OK", no: "Cancel" });
            // still allow confirm close
            return;
          }
          openPopup(cfg.popup, {
            title: "Load " + u.name + "?",
            onYes() { cfg.applyUser(i); },
          });
        },
      }));
      return factory.concat(users);
    },
  });
}
function savePresetPage(id, cfg) {
  standardListPage(id, {
    title: { super: "Presets", sub: "Save Preset" },
    label: cfg.label,
    group: cfg.group,
    backPage: cfg.back,
    items() {
      return cfg.users().map((u, i) => ({
        left: u.used ? u.name : ("User " + (i + 1)),
        action() {
          openPopup(cfg.popup, {
            title: "Save to " + (u.used ? u.name : ("User " + (i + 1))) + "?",
            onYes() { cfg.saveUser(i); },
          });
        },
      }));
    },
  });
}
function deletePresetPage(id, cfg) {
  standardListPage(id, {
    title: { super: "Presets", sub: "Delete Preset" },
    label: cfg.label,
    group: cfg.group,
    backPage: cfg.back,
    items() {
      return cfg.users().map((u, i) => ({
        left: u.used ? u.name : ("User " + (i + 1)),
        disabled: !u.used,
        action() {
          if (!u.used) return;
          openPopup(cfg.popup, {
            title: "Delete " + u.name + "?",
            onYes() { u.used = false; u.data = null; },
          });
        },
      }));
    },
  });
}

presetMenu("channelEQPresets", {
  title: { super: "EQ", sub: "Presets" },
  label: "Channel EQ Presets",
  group: "Input",
  backPage: "channelEQ",
  load: "channelEQLoad", save: "channelEQSave", del: "channelEQDelete",
});
loadPresetPage("channelEQLoad", {
  label: "Load Channel EQ Preset", group: "Input", back: "channelEQPresets",
  factory: EQ_FACTORY, users: () => ch().userEq, popup: "popupChannelEQPreset",
  applyFactory(i) { applyNamedEQPreset(ch(), EQ_FACTORY[i]); },
  applyUser(i) { const u = ch().userEq[i]; if (u.data) Object.assign(ch(), deepClone(u.data)); },
});
savePresetPage("channelEQSave", {
  label: "Save Channel EQ Preset", group: "Input", back: "channelEQPresets",
  users: () => ch().userEq, popup: "popupChannelEQPreset",
  saveUser(i) {
    const c = ch();
    const u = c.userEq[i];
    u.used = true;
    u.name = "User " + (i + 1);
    u.data = {
      eqOn: c.eqOn, tone: deepClone(c.tone), peq: deepClone(c.peq), hpf: deepClone(c.hpf),
    };
  },
});
deletePresetPage("channelEQDelete", {
  label: "Delete Channel EQ Preset", group: "Input", back: "channelEQPresets",
  users: () => ch().userEq, popup: "popupChannelEQPreset",
});

function applyNamedEQPreset(c, name) {
  resetChannelEQ(c);
  c.eqOn = true;
  // Mildly distinctive values so loading a preset is visible
  const shift = EQ_FACTORY.indexOf(name);
  c.tone.treb = idxOf(TONE_DB, clamp(shift * 0.5, -3, 3));
  c.tone.mid = idxOf(TONE_DB, 0);
  c.tone.bass = idxOf(TONE_DB, clamp((3 - shift) * 0.5, -3, 3));
}

/* Channel FX */
standardListPage("channelFX", {
  title() { return { super: CH_NAMES[UI.currentChannel], sub: "FX" }; },
  label: "Channel FX",
  group: "Input",
  items() {
    return ["reverb", "chorus", "delay", "subsynth", "echo"].map((k) => ({
      left: k[0].toUpperCase() + k.slice(1),
      right: SYM_RIGHT, symbol: true,
      action() { UI.currentFx = k; enterPage("channelFXSub"); },
    }));
  },
  back: backToInputChannel,
});

standardListPage("channelFXSub", {
  title() {
    const name = UI.currentFx[0].toUpperCase() + UI.currentFx.slice(1);
    return { super: "FX", sub: " " + name };
  },
  label: "Channel FX Send",
  group: "Input",
  backPage: "channelFX",
  items() {
    const fx = ch().fx[UI.currentFx];
    const name = UI.currentFx[0].toUpperCase() + UI.currentFx.slice(1);
    return [
      { left: name, right: onOff(fx.on), toggle() { fx.on = !fx.on; } },
      { left: "Level", right: fmtDb(FX_LEVEL_DB[fx.level]), adjust(d) { fx.level = stepIdx(fx.level, d, FX_LEVEL_DB.length); } },
    ];
  },
});

/* Gate */
standardListPage("channelGate", {
  title() { return { super: CH_NAMES[UI.currentChannel], sub: "Gate" }; },
  label: "Channel Gate",
  group: "Input",
  items() {
    const g = ch().gate;
    return [
      { left: "Gate", right: onOff(g.on), toggle() { g.on = !g.on; } },
      { left: "Threshold", right: GATE_THRESH[g.threshold] + "dB", adjust(d) { g.threshold = stepIdx(g.threshold, d, GATE_THRESH.length); } },
      { left: "Depth", right: GATE_DEPTH[g.depth] + "dB", adjust(d) { g.depth = stepIdx(g.depth, d, GATE_DEPTH.length); } },
      { left: "Attack", right: TIME_MS[g.attack] + "ms", adjust(d) { g.attack = stepIdx(g.attack, d, TIME_MS.length); } },
      { left: "Hold", right: TIME_MS[g.hold] + "ms", adjust(d) { g.hold = stepIdx(g.hold, d, TIME_MS.length); } },
      { left: "Release", right: TIME_MS[g.release] + "ms", adjust(d) { g.release = stepIdx(g.release, d, TIME_MS.length); } },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupGateReset", { title: "Reset Gate?", onYes() { Object.assign(ch().gate, makeGate()); } });
      } },
      { left: "Presets", right: SYM_RIGHT, symbol: true, go: "gatePresets" },
    ];
  },
  back: backToInputChannel,
});
presetMenu("gatePresets", {
  title: { super: "Gate", sub: "Presets" },
  label: "Gate Presets", group: "Input", backPage: "channelGate",
  load: "gateLoad", save: "gateSave", del: "gateDelete",
});
loadPresetPage("gateLoad", {
  label: "Load Gate Preset", group: "Input", back: "gatePresets",
  factory: GATE_FACTORY, users: () => ch().userGate, popup: "popupGatePreset",
  applyFactory(i) { const g = ch().gate; g.on = true; g.threshold = idxOf(GATE_THRESH, -50 + i * 4); },
  applyUser(i) { const u = ch().userGate[i]; if (u.data) Object.assign(ch().gate, deepClone(u.data)); },
});
savePresetPage("gateSave", {
  label: "Save Gate Preset", group: "Input", back: "gatePresets",
  users: () => ch().userGate, popup: "popupGatePreset",
  saveUser(i) { const u = ch().userGate[i]; u.used = true; u.name = "User " + (i + 1); u.data = deepClone(ch().gate); },
});
deletePresetPage("gateDelete", {
  label: "Delete Gate Preset", group: "Input", back: "gatePresets",
  users: () => ch().userGate, popup: "popupGatePreset",
});

/* Compressor */
standardListPage("channelCompressor", {
  title() { return { super: CH_NAMES[UI.currentChannel], sub: "Compressor" }; },
  label: "Channel Compressor",
  group: "Input",
  items() {
    const c = ch().comp;
    return [
      { left: "Compressor", right: onOff(c.on), toggle() { c.on = !c.on; } },
      { left: "Threshold", right: COMP_THRESH[c.threshold] + "dB", adjust(d) { c.threshold = stepIdx(c.threshold, d, COMP_THRESH.length); } },
      { left: "Ratio", right: (COMP_RATIO[c.ratio] % 1 === 0 ? COMP_RATIO[c.ratio].toFixed(0) : COMP_RATIO[c.ratio].toFixed(1)) + ":1",
        adjust(d) { c.ratio = stepIdx(c.ratio, d, COMP_RATIO.length); } },
      { left: "Knee", right: c.knee ? "Hard" : "Soft", toggle() { c.knee = c.knee ? 0 : 1; } },
      { left: "Attack", right: TIME_MS[c.attack] + "ms", adjust(d) { c.attack = stepIdx(c.attack, d, TIME_MS.length); } },
      { left: "Hold", right: TIME_MS[c.hold] + "ms", adjust(d) { c.hold = stepIdx(c.hold, d, TIME_MS.length); } },
      { left: "Release", right: TIME_MS[c.release] + "ms", adjust(d) { c.release = stepIdx(c.release, d, TIME_MS.length); } },
      { left: "Makeup Gain", right: COMP_MAKEUP[c.makeup] + "dB", adjust(d) { c.makeup = stepIdx(c.makeup, d, COMP_MAKEUP.length); } },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupCompReset", { title: "Reset Compressor?", onYes() { Object.assign(ch().comp, makeComp()); } });
      } },
      { left: "Preset", right: SYM_RIGHT, symbol: true, go: "compPresets" },
    ];
  },
  back: backToInputChannel,
});
presetMenu("compPresets", {
  title: { super: "Compressor", sub: "Presets" },
  label: "Compressor Presets", group: "Input", backPage: "channelCompressor",
  load: "compLoad", save: "compSave", del: "compDelete",
});
loadPresetPage("compLoad", {
  label: "Load Compressor Preset", group: "Input", back: "compPresets",
  factory: COMP_FACTORY, users: () => ch().userComp, popup: "popupCompPreset",
  applyFactory(i) { const c = ch().comp; c.on = true; c.threshold = idxOf(COMP_THRESH, -24 + i * 2); c.ratio = idxOf(COMP_RATIO, [2, 3, 4, 6, 8, 10][i]); },
  applyUser(i) { const u = ch().userComp[i]; if (u.data) Object.assign(ch().comp, deepClone(u.data)); },
});
savePresetPage("compSave", {
  label: "Save Compressor Preset", group: "Input", back: "compPresets",
  users: () => ch().userComp, popup: "popupCompPreset",
  saveUser(i) { const u = ch().userComp[i]; u.used = true; u.name = "User " + (i + 1); u.data = deepClone(ch().comp); },
});
deletePresetPage("compDelete", {
  label: "Delete Compressor Preset", group: "Input", back: "compPresets",
  users: () => ch().userComp, popup: "popupCompPreset",
});


/* ============================================================
   Ducking / Output / Limiter / Mixout
   ============================================================ */
standardListPage("ducking", {
  title: { super: "Main Menu", sub: "Ducking" },
  label: "Ducking", group: "Ducking", backPage: "mainMenu",
  items() {
    const d = S.ducking;
    return [
      { left: "Ducking", right: onOff(d.on), toggle() { d.on = !d.on; } },
      { left: "Channel Sensors", right: SYM_RIGHT, symbol: true, go: "duckingSensor" },
      { left: "Channel Threshold", right: SYM_RIGHT, symbol: true, go: "duckingThreshold" },
      { left: "Range", right: DUCK_RANGE[d.range] + "dB", adjust(dir) { d.range = stepIdx(d.range, dir, DUCK_RANGE.length); } },
      { left: "Release Time", right: TIME_MS[d.release] + "ms", adjust(dir) { d.release = stepIdx(d.release, dir, TIME_MS.length); } },
    ];
  },
});
standardListPage("duckingSensor", {
  title: { super: "Ducking ", sub: " Sensor" },
  label: "Ducking Sensor", group: "Ducking", backPage: "ducking",
  items() {
    const names = ["Channel 1", "Channel 2", "Channel 3", "Wireless 1", "Wireless 2"];
    return names.map((n, i) => ({
      left: n, right: onOff(S.ducking.sensor[i]),
      toggle() { S.ducking.sensor[i] = !S.ducking.sensor[i]; },
    }));
  },
});
standardListPage("duckingThreshold", {
  title: { super: "Ducking", sub: "Threshold" },
  label: "Ducking Threshold", group: "Ducking", backPage: "ducking",
  items() {
    const names = ["Channel 1", "Channel 2", "Channel 3", "Wireless 1", "Wireless 2"];
    return names.map((n, i) => ({
      left: n, right: DUCK_THRESH[S.ducking.threshold[i]] + "dB",
      adjust(d) { S.ducking.threshold[i] = stepIdx(S.ducking.threshold[i], d, DUCK_THRESH.length); },
    }));
  },
});

standardListPage("output", {
  title: { super: "Main Menu", sub: "Output" },
  label: "Output", group: "Output", backPage: "mainMenu",
  items() {
    return [
      { left: "Output EQ", right: SYM_RIGHT, symbol: true, go: "outputEQ" },
      { left: "Bass Boost", right: onOff(S.bassBoost), toggle() { S.bassBoost = !S.bassBoost; } },
    ];
  },
});
standardListPage("outputEQ", {
  title: { super: "Output", sub: "EQ" },
  label: "Output EQ", group: "Output", backPage: "output",
  items() {
    return [
      { left: "Output EQ", right: onOff(S.outputEqOn), toggle() { S.outputEqOn = !S.outputEqOn; } },
      { left: "Band select", right: SYM_RIGHT, symbol: true, go: "outputBandSelect" },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupOutputEQReset", { title: "Reset Output EQ?", onYes() { resetOutputEQ(); } });
      } },
      { left: "Presets", right: SYM_RIGHT, symbol: true, go: "outputEQPresets" },
    ];
  },
});
function resetOutputEQ() {
  S.outputEqOn = false;
  S.outputBands = [80, 160, 315, 630, 1250, 2500, 5000, 10000].map((hz, i) =>
    makeOutBand(hz, i === 0 ? IDX_Q205 : IDX_Q100)
  );
}
standardListPage("outputBandSelect", {
  title: { super: "Output EQ", sub: "Band select" },
  label: "Output EQ Band Select", group: "Output", backPage: "outputEQ",
  items() {
    return Array.from({ length: 8 }, (_, i) => ({
      left: "Band" + (i + 1), right: SYM_RIGHT, symbol: true,
      action() { UI.currentOutBand = i; enterPage("outputEQBand"); },
    }));
  },
});
standardListPage("outputEQBand", {
  title() { return { super: "Output EQ", sub: "Band" + (UI.currentOutBand + 1) }; },
  label: "Output EQ Band", group: "Output", backPage: "outputBandSelect",
  items() {
    const b = S.outputBands[UI.currentOutBand];
    return [
      { left: "Gain", right: eqGainText(b.gain), adjust(d) { b.gain = stepIdx(b.gain, d, DSP_EQ_GAIN.length); } },
      { left: "Freq", right: eqFreqText(b.freq), adjust(d) { b.freq = stepIdx(b.freq, d, DSP_EQ_FREQ.length); } },
      { left: "Q", right: eqQText(b.q), adjust(d) { b.q = stepIdx(b.q, d, DSP_EQ_Q.length); } },
    ];
  },
});
presetMenu("outputEQPresets", {
  title: { super: "EQ", sub: "Presets" },
  label: "Output EQ Presets", group: "Output", backPage: "outputEQ",
  load: "outputEQLoad", save: "outputEQSave", del: "outputEQDelete",
});
loadPresetPage("outputEQLoad", {
  label: "Load Output EQ Preset", group: "Output", back: "outputEQPresets",
  factory: OUT_EQ_FACTORY, users: () => S.userOutEq, popup: "popupOutputEQPreset",
  applyFactory(i) {
    S.outputEqOn = true;
    S.outputBands.forEach((b, bi) => { b.gain = idxOf(DSP_EQ_GAIN, clamp((i - 2) * 0.5 + (bi % 3 - 1), -6, 6)); });
  },
  applyUser(i) { const u = S.userOutEq[i]; if (u.data) { S.outputEqOn = u.data.on; S.outputBands = deepClone(u.data.bands); } },
});
savePresetPage("outputEQSave", {
  label: "Save Output EQ Preset", group: "Output", back: "outputEQPresets",
  users: () => S.userOutEq, popup: "popupOutputEQPreset",
  saveUser(i) { const u = S.userOutEq[i]; u.used = true; u.name = "User " + (i + 1); u.data = { on: S.outputEqOn, bands: deepClone(S.outputBands) }; },
});
deletePresetPage("outputEQDelete", {
  label: "Delete Output EQ Preset", group: "Output", back: "outputEQPresets",
  users: () => S.userOutEq, popup: "popupOutputEQPreset",
});

standardListPage("limiter", {
  title: { super: "Main Menu", sub: " Limiter" },
  label: "Limiter", group: "Limiter", backPage: "mainMenu",
  items() {
    const L = S.limiter;
    return [
      { left: "ON/OFF", right: onOff(L.on), toggle() { L.on = !L.on; } },
      { left: "Threshold", right: fmtDb(LIMIT_THRESH[L.threshold]), adjust(d) { L.threshold = stepIdx(L.threshold, d, LIMIT_THRESH.length); } },
      { left: "Makeup Gain", right: fmtDb(LIMIT_MAKEUP[L.makeup]), adjust(d) { L.makeup = stepIdx(L.makeup, d, LIMIT_MAKEUP.length); } },
      { left: "Attack Time", right: LIMIT_ATK[L.attack] + " ms", adjust(d) { L.attack = stepIdx(L.attack, d, LIMIT_ATK.length); } },
      { left: "Hold Time", right: LIMIT_HOLD[L.hold] + " ms", adjust(d) { L.hold = stepIdx(L.hold, d, LIMIT_HOLD.length); } },
      { left: "Release Time", right: LIMIT_REL[L.release] + " ms", adjust(d) { L.release = stepIdx(L.release, d, LIMIT_REL.length); } },
      { left: "Soft Knee", right: onOff(L.softKnee), toggle() { L.softKnee = !L.softKnee; } },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupLimiterReset", {
          title: "Reset Limiter?",
          onYes() {
            S.limiter = { on: false, threshold: idxOf(LIMIT_THRESH, 0), makeup: idxOf(LIMIT_MAKEUP, 0),
              attack: idxOf(LIMIT_ATK, 5), hold: idxOf(LIMIT_HOLD, 10), release: idxOf(LIMIT_REL, 100), softKnee: false };
          },
        });
      } },
      { left: "Preset", right: SYM_RIGHT, symbol: true, go: "limiterPresets" },
    ];
  },
});
presetMenu("limiterPresets", {
  title: { super: "Limiter", sub: "Presets" },
  label: "Limiter Presets", group: "Limiter", backPage: "limiter",
  load: "limiterLoad", save: "limiterSave", del: "limiterDelete",
});
loadPresetPage("limiterLoad", {
  label: "Load Limiter Preset", group: "Limiter", back: "limiterPresets",
  factory: LIMIT_FACTORY, users: () => S.userLimiter, popup: "popupLimiterPreset",
  applyFactory(i) { S.limiter.on = true; S.limiter.threshold = idxOf(LIMIT_THRESH, -6 + i); },
  applyUser(i) { const u = S.userLimiter[i]; if (u.data) S.limiter = deepClone(u.data); },
});
savePresetPage("limiterSave", {
  label: "Save Limiter Preset", group: "Limiter", back: "limiterPresets",
  users: () => S.userLimiter, popup: "popupLimiterPreset",
  saveUser(i) { const u = S.userLimiter[i]; u.used = true; u.name = "User " + (i + 1); u.data = deepClone(S.limiter); },
});
deletePresetPage("limiterDelete", {
  label: "Delete Limiter Preset", group: "Limiter", back: "limiterPresets",
  users: () => S.userLimiter, popup: "popupLimiterPreset",
});

standardListPage("mixout", {
  title: { super: "Main Menu", sub: "Mixout" },
  label: "Mixout", group: "Mixout", backPage: "mainMenu",
  items() {
    const m = S.mixout;
    return [
      { left: "Mixout", right: onOff(m.on), toggle() { m.on = !m.on; } },
      { left: "Pre/Post", right: m.prePost ? "Post" : "Pre", toggle() { m.prePost = m.prePost ? 0 : 1; } },
      { left: "Presets", right: m.preset, adjust(d) {
        const opts = ["User", "Speech", "Music", "DJ"];
        let i = opts.indexOf(m.preset); if (i < 0) i = 0;
        m.preset = opts[stepIdx(i, d, opts.length)];
      } },
      { left: "HPF", right: DSP_EQ_FREQ[m.hpf] + " Hz", adjust(d) { m.hpf = stepIdx(m.hpf, d, DSP_EQ_FREQ.length); } },
      { left: "LPF", right: DSP_EQ_FREQ[m.lpf] + " Hz", adjust(d) { m.lpf = stepIdx(m.lpf, d, DSP_EQ_FREQ.length); } },
      { left: "Delay Speaker", right: MIX_DELAY[m.delaySpk] + " ms", adjust(d) { m.delaySpk = stepIdx(m.delaySpk, d, MIX_DELAY.length); } },
      { left: "Delay Mixout", right: MIX_DELAY[m.delayMix] + " ms", adjust(d) { m.delayMix = stepIdx(m.delayMix, d, MIX_DELAY.length); } },
      { left: "Mixout Level", right: fmtDb(FX_LEVEL_DB[m.level]), adjust(d) { m.level = stepIdx(m.level, d, FX_LEVEL_DB.length); } },
    ];
  },
});

/* ============================================================
   FX
   ============================================================ */
standardListPage("fx", {
  title: { super: "Main Menu", sub: "FX" },
  label: "FX", group: "FX", backPage: "mainMenu",
  items() {
    const f = S.fx;
    return [
      { left: "FX", right: onOff(f.on), toggle() { f.on = !f.on; } },
      { left: "FX Return Level", right: SYM_RIGHT, symbol: true, go: "fxReturns" },
      { left: "Reverb", right: SYM_RIGHT, symbol: true, go: "fxReverb" },
      { left: "Chorus", right: SYM_RIGHT, symbol: true, go: "fxChorus" },
      { left: "Delay", right: SYM_RIGHT, symbol: true, go: "fxDelay" },
      { left: "Subsynth", right: SYM_RIGHT, symbol: true, go: "fxSubsynth" },
      { left: "Echo", right: SYM_RIGHT, symbol: true, go: "fxEcho" },
      { left: "FX Level", right: fmtDb(FX_LEVEL_DB[f.fxLevel]).replace(" dB","dB"),
        adjust(d) { f.fxLevel = stepIdx(f.fxLevel, d, FX_LEVEL_DB.length); } },
    ];
  },
});
standardListPage("fxReturns", {
  title: { super: "FX", sub: " Returns" },
  label: "FX Returns", group: "FX", backPage: "fx",
  items() {
    const r = S.fx.returns;
    return ["reverb", "chorus", "delay", "subsynth", "echo"].map((k) => ({
      left: k[0].toUpperCase() + k.slice(1),
      right: fmtDb(FX_LEVEL_DB[r[k]]),
      adjust(d) { r[k] = stepIdx(r[k], d, FX_LEVEL_DB.length); },
    }));
  },
});
standardListPage("fxReverb", {
  title: { super: "FX", sub: " Reverb" },
  label: "FX Reverb", group: "FX", backPage: "fx",
  items() {
    const r = S.fx.reverb;
    return [
      { left: "Reverb", right: onOff(r.on), toggle() { r.on = !r.on; } },
      { left: "Level", right: fmtDb(FX_LEVEL_DB[r.level]), adjust(d) { r.level = stepIdx(r.level, d, FX_LEVEL_DB.length); } },
      { left: "Time", right: FX_REV_TIME[r.time], adjust(d) { r.time = stepIdx(r.time, d, FX_REV_TIME.length); } },
      { left: "Pre-Delay", right: FX_PREDELAY[r.predelay] + " ms", adjust(d) { r.predelay = stepIdx(r.predelay, d, FX_PREDELAY.length); } },
      { left: "Hi", right: FX_REV_TONE[r.hi], adjust(d) { r.hi = stepIdx(r.hi, d, FX_REV_TONE.length); } },
      { left: "Lo", right: FX_REV_AMT[r.lo], adjust(d) { r.lo = stepIdx(r.lo, d, FX_REV_AMT.length); } },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupFxReverbReset", { title: "Reset FX Reverb?", onYes() {
          Object.assign(S.fx.reverb, { on: false, level: idxOf(FX_LEVEL_DB, 0), time: 1, predelay: idxOf(FX_PREDELAY, 10), hi: 1, lo: 0 });
        } });
      } },
      { left: "Presets", right: SYM_RIGHT, symbol: true, go: "fxReverbPresets" },
    ];
  },
});
standardListPage("fxChorus", {
  title: { super: "FX", sub: " Chorus" },
  label: "FX Chorus", group: "FX", backPage: "fx",
  items() {
    const c = S.fx.chorus;
    return [
      { left: "Chorus", right: onOff(c.on), toggle() { c.on = !c.on; } },
      { left: "Level", right: fmtDb(FX_LEVEL_DB[c.level]), adjust(d) { c.level = stepIdx(c.level, d, FX_LEVEL_DB.length); } },
      { left: "Rate", right: FX_RATE[c.rate].toFixed(1) + "Hz", adjust(d) { c.rate = stepIdx(c.rate, d, FX_RATE.length); } },
      { left: "Depth", right: FX_PCT[c.depth] + "%", adjust(d) { c.depth = stepIdx(c.depth, d, FX_PCT.length); } },
      { left: "Width", right: FX_WIDTH_MS[c.width] + "ms", adjust(d) { c.width = stepIdx(c.width, d, FX_WIDTH_MS.length); } },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupFxChorusReset", { title: "Reset FX Chorus?", onYes() {
          Object.assign(S.fx.chorus, { on: false, level: idxOf(FX_LEVEL_DB, 0), rate: idxOf(FX_RATE, 0.4), depth: idxOf(FX_PCT, 50), width: idxOf(FX_WIDTH_MS, 5) });
        } });
      } },
      { left: "Presets", right: SYM_RIGHT, symbol: true, go: "fxChorusPresets" },
    ];
  },
});
standardListPage("fxDelay", {
  title: { super: "FX", sub: " Delay" },
  label: "FX Delay", group: "FX", backPage: "fx",
  items() {
    const dly = S.fx.delay;
    return [
      { left: "Delay", right: onOff(dly.on), toggle() { dly.on = !dly.on; } },
      { left: "Level", right: fmtDb(FX_LEVEL_DB[dly.level]), adjust(d) { dly.level = stepIdx(dly.level, d, FX_LEVEL_DB.length); } },
      { left: "BPM", right: String(DELAY_BPM[dly.bpm]), adjust(d) { dly.bpm = stepIdx(dly.bpm, d, DELAY_BPM.length); } },
      { left: "Subdivision", right: DELAY_SUB[dly.sub], adjust(d) { dly.sub = stepIdx(dly.sub, d, DELAY_SUB.length); } },
      { left: "Delay", right: DELAY_MS[dly.time] + "ms", adjust(d) { dly.time = stepIdx(dly.time, d, DELAY_MS.length); } },
      { left: "Feedback", right: FX_PCT[dly.feedback] + "%", adjust(d) { dly.feedback = stepIdx(dly.feedback, d, FX_PCT.length); } },
      { left: "LPF", right: (DSP_EQ_FREQ[dly.lpf] >= 10000 ? Math.round(DSP_EQ_FREQ[dly.lpf]/1000) + "kHz" : DSP_EQ_FREQ[dly.lpf] + "Hz"),
        adjust(d) { dly.lpf = stepIdx(dly.lpf, d, DSP_EQ_FREQ.length); } },
      { left: "Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupFxDelayReset", { title: "Reset FX Delay?", onYes() {
          Object.assign(S.fx.delay, { on: false, level: idxOf(FX_LEVEL_DB, 0), sync: true,
            bpm: idxOf(DELAY_BPM, 120), sub: 0, time: idxOf(DELAY_MS, 470),
            feedback: idxOf(FX_PCT, 50), lpf: IDX_FREQ20K });
        } });
      } },
      { left: "Presets", right: SYM_RIGHT, symbol: true, go: "fxDelayPresets" },
    ];
  },
});
standardListPage("fxSubsynth", {
  title: { super: "FX", sub: " Subsynth" },
  label: "FX Subsynth", group: "FX", backPage: "fx",
  items() {
    const s = S.fx.subsynth;
    return [
      { left: "Subsynth", right: onOff(s.on), toggle() { s.on = !s.on; } },
      { left: "Level", right: fmtDb(FX_LEVEL_DB[s.level]), adjust(d) { s.level = stepIdx(s.level, d, FX_LEVEL_DB.length); } },
    ];
  },
});
standardListPage("fxEcho", {
  title: { super: "FX", sub: " Echo" },
  label: "FX Echo", group: "FX", backPage: "fx",
  items() {
    const s = S.fx.echo;
    return [
      { left: "Echo", right: onOff(s.on), toggle() { s.on = !s.on; } },
      { left: "Level", right: fmtDb(FX_LEVEL_DB[s.level]), adjust(d) { s.level = stepIdx(s.level, d, FX_LEVEL_DB.length); } },
    ];
  },
});

function fxPresetBundle(prefix, factory, usersFn, applyFactory) {
  const cap = prefix.replace("fx", "FX ");
  presetMenu(prefix + "Presets", {
    title: { super: cap.replace("FX ", ""), sub: "Presets" },
    label: cap + " Presets", group: "FX", backPage: prefix,
    load: prefix + "Load", save: prefix + "Save", del: prefix + "Delete",
  });
  loadPresetPage(prefix + "Load", {
    label: "Load " + cap + " Preset", group: "FX", back: prefix + "Presets",
    factory, users: usersFn, popup: "popup" + prefix[0].toUpperCase() + prefix.slice(1) + "Preset",
    applyFactory, applyUser(i) {
      const u = usersFn()[i];
      if (!u.data) return;
      if (prefix === "fxReverb") S.fx.reverb = deepClone(u.data);
      if (prefix === "fxChorus") S.fx.chorus = deepClone(u.data);
      if (prefix === "fxDelay") S.fx.delay = deepClone(u.data);
    },
  });
  savePresetPage(prefix + "Save", {
    label: "Save " + cap + " Preset", group: "FX", back: prefix + "Presets",
    users: usersFn, popup: "popup" + prefix[0].toUpperCase() + prefix.slice(1) + "Preset",
    saveUser(i) {
      const u = usersFn()[i];
      u.used = true; u.name = "User " + (i + 1);
      u.data = deepClone(prefix === "fxReverb" ? S.fx.reverb : prefix === "fxChorus" ? S.fx.chorus : S.fx.delay);
    },
  });
  deletePresetPage(prefix + "Delete", {
    label: "Delete " + cap + " Preset", group: "FX", back: prefix + "Presets",
    users: usersFn, popup: "popup" + prefix[0].toUpperCase() + prefix.slice(1) + "Preset",
  });
}
fxPresetBundle("fxReverb", REV_FACTORY, () => S.fx.userReverb, (i) => {
  S.fx.reverb.on = true; S.fx.reverb.time = i % FX_REV_TIME.length;
});
fxPresetBundle("fxChorus", CHO_FACTORY, () => S.fx.userChorus, (i) => {
  S.fx.chorus.on = true; S.fx.chorus.rate = idxOf(FX_RATE, [0.2, 0.2, 1.5, 1.5, 0.5, 0.4][i]);
  S.fx.chorus.depth = idxOf(FX_PCT, [30, 70, 30, 70, 50, 40][i]);
});
fxPresetBundle("fxDelay", DEL_FACTORY, () => S.fx.userDelay, (i) => {
  S.fx.delay.on = true; S.fx.delay.sub = Math.min(i, DELAY_SUB.length - 1);
});


/* ============================================================
   Settings
   ============================================================ */
standardListPage("settings", {
  title: { super: "Main Menu", sub: "Settings" },
  label: "Settings", group: "Settings", backPage: "mainMenu",
  items() {
    return [
      { left: "BT Audio Pairing", right: SYM_RIGHT, symbol: true, action() { startPairing("popupBTAudio"); } },
      { left: "BT Control Pairing", right: SYM_RIGHT, symbol: true, action() { startPairing("popupBTControl"); } },
      { left: "TWS Pairing", right: SYM_RIGHT, symbol: true, go: "settingsTWS" },
      { left: "Run Roadie", right: SYM_RIGHT, symbol: true, action() { startRoadie(); } },
      { left: "Wireless Devices", right: SYM_RIGHT, symbol: true, go: "settingsWireless" },
      { left: "NFC", right: SYM_RIGHT, symbol: true, go: "settingsNFC" },
      { left: "Energy Management", right: SYM_RIGHT, symbol: true, go: "settingsEnergy" },
      { left: "Screen Settings", right: SYM_RIGHT, symbol: true, go: "settingsScreen" },
      { left: "Playback Source", right: SYM_RIGHT, symbol: true, go: "settingsPbSource" },
      { left: "USB Charging", right: onOff(S.usbCharging), toggle() { S.usbCharging = !S.usbCharging; } },
      { left: "Front LED", right: onOff(S.frontLed), toggle() { S.frontLed = !S.frontLed; } },
      { left: "Firmware version", right: S.firmware },
      { left: "Wireless RX version", right: S.wirelessRx },
      { left: "Factory Reset", right: SYM_RIGHT, symbol: true, action() {
        openPopup("popupFactoryReset", {
          title: "Do you want to reset the device to factory settings?",
          yes: "Reset", no: "Cancel",
          onYes() { factoryReset(); },
        });
      } },
    ];
  },
});

function factoryReset() {
  const contrast = S.lcdContrast;
  S = defaultState();
  S.lcdContrast = contrast;
  focusClearAll();
  enterPage("startup");
}

standardListPage("settingsTWS", {
  title: { super: "Settings", sub: "TWS Pairing" },
  label: "TWS Pairing", group: "Settings", backPage: "settings",
  items() {
    const modes = ["OFF", "MONO", "Left", "Right"];
    return modes.map((n, i) => ({
      left: n,
      right: S.twsMode === i ? "●" : "",
      action() {
        S.twsMode = i;
        if (i > 0) {
          const titles = ["", "TWS STEREO IS PAIRING", "TWS LEFT IS PAIRING", "TWS RIGHT IS PAIRING"];
          // MONO uses stereo title in some firmware paths; keep explicit.
          const t = i === 1 ? "TWS STEREO IS PAIRING" : titles[i];
          startPairing("popupTWSPair", t);
        } else render();
      },
    }));
  },
});

standardListPage("settingsNFC", {
  title: { super: "Settings", sub: "NFC" },
  label: "NFC", group: "Settings", backPage: "settings",
  items() {
    return [
      { left: "NFC", right: onOff(S.nfc), toggle() { S.nfc = !S.nfc; } },
      { left: "Pair BT Audio", right: onOff(S.nfcBtAudio), toggle() { S.nfcBtAudio = !S.nfcBtAudio; } },
      { left: "Pair BT Control", right: onOff(S.nfcBtControl), toggle() { S.nfcBtControl = !S.nfcBtControl; } },
    ];
  },
});

standardListPage("settingsEnergy", {
  title: { super: "Settings", sub: "Energy Management" },
  label: "Energy Management", group: "Settings", backPage: "settings",
  items() {
    const sleepOperable = S.sleepOn;
    return [
      { left: "ECO mode", right: onOff(S.eco), toggle() { S.eco = !S.eco; } },
      { left: "Sleep", right: onOff(S.sleepOn), action() {
        if (S.sleepOn) {
          // turning off triggers warning
          openPopup("popupSleepModeWarning", {
            title: "WARNING\nDisabling power management may increase energy consumption.",
            onYes() { S.sleepOn = false; },
          });
        } else {
          S.sleepOn = true;
          render();
        }
      } },
      { left: "Sleep time", right: sleepText(S.sleepTime), disabled: !sleepOperable,
        adjust(d) {
          if (!S.sleepOn) return;
          const next = stepIdx(S.sleepTime, d, SLEEP_TIMES.length);
          if (SLEEP_TIMES[next] > 20 && SLEEP_TIMES[S.sleepTime] <= 20 && d > 0) {
            S.sleepTime = next;
            openPopup("popupSleepTimeWarning", {
              title: "WARNING\nA longer sleep time may increase energy consumption.",
            });
          } else {
            S.sleepTime = next;
          }
        } },
      { left: "Battery health", right: S.batteryHealth + " %" },
      { left: "Time to empty", right: S.acPower ? "" : tteText(S.timeToEmptyMin) },
    ];
  },
});
function tteText(min) {
  if (!min) return "";
  const h = Math.floor(min / 60), m = min % 60;
  if (h >= 10) return h + "h";
  return h + "h " + m + "m";
}

standardListPage("settingsScreen", {
  title: { super: "Settings", sub: " Screen Settings" },
  label: "Screen Settings", group: "Settings", backPage: "settings",
  items() {
    return [
      { left: "LCD Contrast", right: S.lcdContrast + "%",
        adjust(d) { S.lcdContrast = clamp(S.lcdContrast + d * 5, 10, 100); applyBrightness(); } },
      { left: "System Lock", right: onOff(S.systemLock), action() {
        if (!S.systemLock) {
          S.systemLock = true;
          enterPage("lock");
        } else {
          S.systemLock = false;
          render();
        }
      } },
    ];
  },
});

standardListPage("settingsPbSource", {
  title: { super: "Settings", sub: "Playback Source" },
  label: "Playback Source", group: "Settings", backPage: "settings",
  items() {
    return [
      { left: "Single", right: S.pbSource === 0 ? "●" : "", action() { S.pbSource = 0; render(); } },
      { left: "Combined", right: S.pbSource === 1 ? "●" : "", action() { S.pbSource = 1; render(); } },
    ];
  },
});

standardListPage("settingsWireless", {
  title: { super: "Settings", sub: "Wireless Devices" },
  label: "Wireless Devices", group: "Settings", backPage: "settings",
  items() {
    return [
      { left: "Wireless: ", right: "", action() { startPairing("popupLookForDevice", "Looking for device..."); } },
      { left: "Wireless 1", right: S.w1 ? "●" : SYM_RIGHT, symbol: !S.w1, action() {
        UI.wirelessIndex = 0;
        if (S.w1) enterPage("wirelessStatus1");
        else startPairing("popupLookForDevice", "Looking for device...");
      } },
      { left: "Wireless 2", right: S.w2 ? "●" : SYM_RIGHT, symbol: !S.w2, action() {
        UI.wirelessIndex = 1;
        if (S.w2) enterPage("wirelessStatus2");
        else startPairing("popupLookForDevice", "Looking for device...");
      } },
    ];
  },
});

function wirelessStatusItems(idx) {
  const w = S.wireless[idx];
  const connected = idx === 0 ? S.w1 : S.w2;
  return [
    { left: "", right: "UNPAIR", action() {
      if (idx === 0) { S.w1 = false; } else { S.w2 = false; }
      w.paired = false;
      enterPage("settingsWireless");
    } },
    { left: "NAME", right: connected ? w.name : "—" },
    { left: "Battery lvl", right: connected ? (w.battery + "%") : "—" },
    { left: "Tx Version", right: connected ? w.version : "—" },
    { left: "Signal strength", right: connected ? w.signal : "—" },
  ];
}
standardListPage("wirelessStatus1", {
  title: { super: "Wireless", sub: "W1" },
  label: "Wireless Status W1", group: "Settings", backPage: "settingsWireless",
  items() { return wirelessStatusItems(0); },
});
standardListPage("wirelessStatus2", {
  title: { super: "Wireless", sub: "W2" },
  label: "Wireless Status W2", group: "Settings", backPage: "settingsWireless",
  items() { return wirelessStatusItems(1); },
});

/* ============================================================
   Soundcheck / Roadie
   ============================================================ */
defPage("soundcheck", {
  type: "custom",
  label: "Soundcheck",
  group: "Roadie",
  render() {
    const name = CH_NAMES[S.soundcheckCh];
    const c = S.channels[S.soundcheckCh];
    const gainLine = (S.soundcheckCh <= 1)
      ? (name + " G:" + CH_GAIN_DB[c.gain] + "dB")
      : (name + " L:" + CH_LEVEL_DB[c.level] + "dB");
    return statusBarHTML() +
      `<div class="sc-title">SOUNDCHECK ${escHtml(name)}</div>
       <div class="sc-db">${S.soundcheckDb} dB</div>
       <div class="sc-sub">${escHtml(gainLine)}</div>`;
  },
  rotate(dir) {
    const c = S.channels[S.soundcheckCh];
    if (S.soundcheckCh <= 1) c.gain = stepIdx(c.gain, dir, CH_GAIN_DB.length);
    else c.level = stepIdx(c.level, dir, 33);
    S.soundcheckDb = clamp(S.soundcheckDb + dir * 2, -100, 0);
  },
  click() { enterPage("soundcheckSum"); },
  back() { enterPage("startup"); },
  onEnter() {
    if (S.soundcheckDb === -100) S.soundcheckDb = -18;
  },
  hint: () => "ROTATE: LEVEL   ENTER: SUMMARY   ESC: STARTUP",
});
defPage("soundcheckSum", {
  type: "custom",
  label: "Soundcheck Summary",
  group: "Roadie",
  render() {
    const chn = S.soundcheckCh;
    const c = S.channels[chn];
    const rows = [];
    let y = 40;
    if (chn <= 1) {
      rows.push([ "Gain", CH_GAIN_DB[c.gain] + " dB", y ]); y += 22;
    }
    rows.push([ "DSP level", CH_LEVEL_DB[c.level] + " dB", y ]); y += 22;
    if (chn <= 1) {
      rows.push([ "Phantom power", onOff(c.phantom), y ]);
    }
    return statusBarHTML() +
      `<div class="sc-title">CH${chn + 1} Summary</div>` +
      rows.map(([l, v, yy]) =>
        `<div class="sum-row" style="top:${yy}px"><span>${escHtml(l)}</span><span>${escHtml(v)}</span></div>`
      ).join("");
  },
  rotate() {},
  click() { enterPage("startup"); },
  back() { enterPage("startup"); },
  hint: () => "ENTER / ESC: STARTUP",
});

function startRoadie() {
  UI.detectTick = 0;
  openPopup("popupRoadieDetect");
  if (UI.detectTimer) clearInterval(UI.detectTimer);
  UI.detectTimer = setInterval(() => {
    UI.detectTick++;
    render();
    if (UI.detectTick >= 8) {
      clearInterval(UI.detectTimer);
      UI.detectTimer = null;
      const types = ["Dynamic Microphone", "Condenser Microphone", "DI Active", "DI Passive", "Line Out", "HIZ", "Guitar Line"];
      S.roadieType = types[Math.floor(Math.random() * types.length)];
      closePopup();
      openPopup("popupRoadiePop");
    }
  }, 300);
}

defPage("popupRoadieDetect", {
  type: "message",
  label: "Roadie Detect",
  group: "Roadie",
  hiddenFromIndex: false,
  render() {
    const on = UI.detectTick % 3;
    return popupMessageHTML("DETECTING\nINPUT",
      `<div class="dots"><span class="dot${on===0?" on":""}"></span><span class="dot${on===1?" on":""}"></span><span class="dot${on===2?" on":""}"></span></div>`);
  },
  rotate() {},
  click() {},
  back() {
    if (UI.detectTimer) { clearInterval(UI.detectTimer); UI.detectTimer = null; }
    closePopup();
  },
  hint: () => "DETECTING…   ESC: CANCEL",
});
defPage("popupRoadiePop", {
  type: "message",
  label: "Roadie Result",
  group: "Roadie",
  hiddenFromIndex: false,
  render() { return popupMessageHTML(S.roadieType); },
  rotate() {},
  click() { closePopup(); S.soundcheckCh = 0; enterPage("soundcheck"); },
  back() { closePopup(); },
  hint: () => "ENTER: SOUNDCHECK   ESC: CLOSE",
});

/* ============================================================
   Popups: pairing, confirmations
   ============================================================ */
function startPairing(id, title) {
  UI.pairLeft = 30;
  openPopup(id, { title: title });
  if (UI.pairTimer) clearInterval(UI.pairTimer);
  UI.pairTimer = setInterval(() => {
    UI.pairLeft--;
    if (UI.pairLeft <= 0) {
      clearInterval(UI.pairTimer);
      UI.pairTimer = null;
      closePopup();
      return;
    }
    render();
  }, 1000);
}

function pairingMessage(text) {
  const t = (text || "").replace("30 seconds", UI.pairLeft + " seconds");
  return popupMessageHTML(t);
}

defPage("popupBTAudio", {
  type: "message", label: "BT Audio Pairing", group: "Popups", hiddenFromIndex: false,
  render() { return pairingMessage("Please, Audio pair in 30 seconds"); },
  rotate() {},
  click() { /* simulate a pin request */ openPin(); },
  back() { if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; } closePopup(); },
  hint: () => "ENTER: SIMULATE PIN   ESC: CANCEL",
});
defPage("popupBTControl", {
  type: "message", label: "BT Control Pairing", group: "Popups", hiddenFromIndex: false,
  render() { return pairingMessage("Please, pair in 30 seconds..."); },
  rotate() {},
  click() { openPin(); },
  back() { if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; } closePopup(); },
  hint: () => "ENTER: SIMULATE PIN   ESC: CANCEL",
});
defPage("popupLookForDevice", {
  type: "message", label: "Looking for Device", group: "Popups", hiddenFromIndex: false,
  render() { return pairingMessage("Looking for device..."); },
  rotate() {},
  click() {
    if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; }
    S.pendingBtName = "WL Mic " + (UI.wirelessIndex + 1);
    openPopup("popupWirelessFound", { title: S.pendingBtName + " found" });
  },
  back() { if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; } closePopup(); },
  hint: () => "ENTER: DEVICE FOUND   ESC: CANCEL",
});
defPage("popupTWSPair", {
  type: "message", label: "TWS Pairing", group: "Popups", hiddenFromIndex: false,
  render() {
    const d = UI.popupData || {};
    return pairingMessage(d.title || "TWS STEREO IS PAIRING");
  },
  rotate() {},
  click() { if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; } closePopup(); },
  back() { if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; } closePopup(); },
  hint: () => "PAIRING…   ESC: CANCEL",
});
defPage("popupWirelessFound", {
  type: "confirm", label: "Wireless Found", group: "Popups", hiddenFromIndex: false,
  render() {
    const d = UI.popupData || {};
    return popupConfirmHTML(d.title || "Device found", "Pair", "Cancel", UI.yes);
  },
  rotate(dir) { UI.yes = dir < 0; },
  click() {
    if (UI.yes) {
      openPopup("popupWirelessPairing", { title: "Pairing..." });
      startPairingFlow();
    } else closePopup();
  },
  back() { closePopup(); },
  hint: () => "ROTATE: PAIR/CANCEL   ENTER: OK",
});
function startPairingFlow() {
  if (UI.pairTimer) clearInterval(UI.pairTimer);
  UI.pairLeft = 2;
  UI.pairTimer = setInterval(() => {
    UI.pairLeft--;
    if (UI.pairLeft <= 0) {
      clearInterval(UI.pairTimer); UI.pairTimer = null;
      if (UI.wirelessIndex === 0) { S.w1 = true; S.wireless[0].paired = true; }
      else { S.w2 = true; S.wireless[1].paired = true; }
      closePopup();
      enterPage(UI.wirelessIndex === 0 ? "wirelessStatus1" : "wirelessStatus2");
    } else render();
  }, 800);
}
defPage("popupWirelessPairing", {
  type: "message", label: "Wireless Pairing", group: "Popups", hiddenFromIndex: false,
  render() { return popupMessageHTML("Pairing..."); },
  rotate() {}, click() {}, back() { if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; } closePopup(); },
  hint: () => "PAIRING…",
});

function openPin() {
  if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; }
  openPopup("popupBTPin");
}
defPage("popupBTPin", {
  type: "pin", label: "BT PIN Code", group: "Popups", hiddenFromIndex: false,
  render() {
    return `<div class="popup-dim"><div class="popup-box wide">
      <div class="popup-border" style="width:136px;height:104px"></div>
      <div class="pin-cap">PIN</div>
      <div class="pin-code">${escHtml(S.pinCode)}</div>
      <div class="pin-q">Do you want to connect?</div>
      <div class="pin-btn connect${UI.yes ? " sel" : ""}">Connect</div>
      <div class="pin-btn cancel${!UI.yes ? " sel" : ""}">Cancel</div>
    </div></div>`;
  },
  rotate(dir) { UI.yes = dir < 0; },
  click() {
    if (UI.yes) S.btConnected = true;
    closePopup();
  },
  back() { closePopup(); },
  hint: () => "ROTATE: CONNECT/CANCEL   ENTER: OK",
});

const CONFIRM_POPUPS = [
  ["popupFactoryReset", "Factory Reset"],
  ["popupSleepModeWarning", "Sleep Mode Warning"],
  ["popupSleepTimeWarning", "Sleep Time Warning"],
  ["popupChannelEQReset", "Reset Channel EQ"],
  ["popupChannelEQPreset", "Channel EQ Preset"],
  ["popupOutputEQReset", "Reset Output EQ"],
  ["popupOutputEQPreset", "Output EQ Preset"],
  ["popupLimiterReset", "Reset Limiter"],
  ["popupLimiterPreset", "Limiter Preset"],
  ["popupGateReset", "Reset Gate"],
  ["popupGatePreset", "Gate Preset"],
  ["popupCompReset", "Reset Compressor"],
  ["popupCompPreset", "Compressor Preset"],
  ["popupFxReverbReset", "Reset FX Reverb"],
  ["popupFxReverbPreset", "FX Reverb Preset"],
  ["popupFxChorusReset", "Reset FX Chorus"],
  ["popupFxChorusPreset", "FX Chorus Preset"],
  ["popupFxDelayReset", "Reset FX Delay"],
  ["popupFxDelayPreset", "FX Delay Preset"],
];
CONFIRM_POPUPS.forEach(([id, label]) => confirmPopup(id, { label, group: "Popups", hiddenFromIndex: false }));

/* Generic yes/no already used; sleep warnings are confirm too (Yes/No). */


/* ============================================================
   Knobs / keyboard / unlock
   ============================================================ */
function syncKnobs() {
  el.knobMaster.querySelector(".tick").style.transform = `rotate(${UI.knobAngle}deg)`;
  el.knobCh.forEach((k, i) => {
    k.querySelector(".tick").style.transform = `rotate(${UI.chAngle[i]}deg)`;
  });
}
function bumpKnob(elKnob, store, dir, step) {
  if (store === "master") UI.knobAngle = (UI.knobAngle + dir * (step || 18) + 360) % 360;
  else UI.chAngle[store] = (UI.chAngle[store] + dir * (step || 18) + 360) % 360;
  syncKnobs();
}

function bindKnob(node, onStep, onPress) {
  let dragging = false, lastAng = 0, acc = 0, moved = false;
  function angleAt(e) {
    const r = node.getBoundingClientRect();
    const cx = e.clientX ?? (e.touches && e.touches[0] && e.touches[0].clientX);
    const cy = e.clientY ?? (e.touches && e.touches[0] && e.touches[0].clientY);
    const x = cx - (r.left + r.width / 2);
    const y = cy - (r.top + r.height / 2);
    return Math.atan2(y, x);
  }
  node.addEventListener("pointerdown", (e) => {
    node.setPointerCapture(e.pointerId);
    dragging = true;
    moved = false;
    lastAng = angleAt(e);
    acc = 0;
    node.classList.add("press");
  });
  node.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const a = angleAt(e);
    let d = a - lastAng;
    if (d > Math.PI) d -= Math.PI * 2;
    if (d < -Math.PI) d += Math.PI * 2;
    lastAng = a;
    acc += d;
    const thresh = 0.22; // ~12.5°
    while (acc > thresh) { acc -= thresh; moved = true; onStep(1); }
    while (acc < -thresh) { acc += thresh; moved = true; onStep(-1); }
  });
  node.addEventListener("pointerup", () => {
    node.classList.remove("press");
    dragging = false;
  });
  node.addEventListener("click", (e) => {
    if (moved) { e.preventDefault(); e.stopPropagation(); return; }
    if (onPress) onPress();
  });
}

bindKnob(el.knobMaster, (dir) => { bumpKnob(el.knobMaster, "master", dir); onRotate(dir); }, () => onClick());
el.knobCh.forEach((node, i) => {
  bindKnob(node, (dir) => {
    bumpKnob(node, i, dir);
    handleChannelKey(i, dir);
  }, () => handleChannelKey(i, 0));
});
el.btnBack.addEventListener("click", () => onBack());

function handleChannelKey(chIndex, dir) {
  // Unlock combo: CH1 (0) and CH3 (2) held conceptually via successive turns
  // while on lock page — also support pointer hold on both knobs.
  if (UI.page === "lock" || UI.page === "knobSnake") return;
  if (dir === 0) {
    // click does not change volume, but will still open the page
    openChannelVolume(chIndex, 0);
    return;
  }
  openChannelVolume(chIndex, dir);
}

/* Hold CH1 + CH3 for 3s to unlock */
(function bindUnlock() {
  const knobs = { 0: el.knobCh[0], 2: el.knobCh[2] };
  function down(which) {
    if (which === 0) UI.unlockHold.ch1 = true;
    if (which === 2) UI.unlockHold.ch3 = true;
    maybeStartUnlock();
  }
  function up(which) {
    if (which === 0) UI.unlockHold.ch1 = false;
    if (which === 2) UI.unlockHold.ch3 = false;
    if (UI.unlockHold.timer) { clearTimeout(UI.unlockHold.timer); UI.unlockHold.timer = null; }
  }
  function maybeStartUnlock() {
    if (UI.page !== "lock") return;
    if (UI.unlockHold.ch1 && UI.unlockHold.ch3 && !UI.unlockHold.timer) {
      UI.unlockHold.timer = setTimeout(() => {
        UI.unlockHold.timer = null;
        S.systemLock = false;
        enterPage("startup");
      }, 3000);
    }
  }
  knobs[0].addEventListener("pointerdown", () => down(0));
  knobs[2].addEventListener("pointerdown", () => down(2));
  knobs[0].addEventListener("pointerup", () => up(0));
  knobs[2].addEventListener("pointerup", () => up(2));
  knobs[0].addEventListener("pointercancel", () => up(0));
  knobs[2].addEventListener("pointercancel", () => up(2));
})();

document.addEventListener("keydown", (e) => {
  if (e.key === "?" || (e.key === "/" && e.shiftKey)) {
    togglePageIndex();
    e.preventDefault();
    return;
  }
  const k = e.key;
  if (k === "ArrowRight" || k === "d" || k === "D") { bumpKnob(el.knobMaster, "master", 1); onRotate(1); e.preventDefault(); return; }
  if (k === "ArrowLeft" || k === "a" || k === "A") { bumpKnob(el.knobMaster, "master", -1); onRotate(-1); e.preventDefault(); return; }
  if (k === "Enter" || k === " ") { onClick(); e.preventDefault(); return; }
  if (k === "Escape" || k === "Backspace") { onBack(); e.preventDefault(); return; }
  if (k === "1" || k === "2" || k === "3") {
    const i = Number(k) - 1;
    const dir = e.shiftKey ? -1 : 1;
    bumpKnob(el.knobCh[i], i, dir);
    if (UI.page === "lock") {
      // allow unlock via holding keys 1 and 3
    } else {
      handleChannelKey(i, dir);
    }
    e.preventDefault();
  }
});

/* Hold keys 1 and 3 together to unlock */
const keyHold = { "1": false, "3": false };
document.addEventListener("keydown", (e) => {
  if (e.key === "1" || e.key === "3") keyHold[e.key] = true;
  if (UI.page === "lock" && keyHold["1"] && keyHold["3"] && !UI.unlockHold.timer) {
    UI.unlockHold.timer = setTimeout(() => {
      UI.unlockHold.timer = null;
      S.systemLock = false;
      enterPage("startup");
    }, 3000);
  }
});
document.addEventListener("keyup", (e) => {
  if (e.key === "1" || e.key === "3") {
    keyHold[e.key] = false;
    if (UI.unlockHold.timer) { clearTimeout(UI.unlockHold.timer); UI.unlockHold.timer = null; }
  }
});

/* ============================================================
   Page jump list
   ============================================================ */
function togglePageIndex() {
  el.pageIndex.classList.toggle("open");
}
el.btnPages.addEventListener("click", togglePageIndex);

function buildPageIndex() {
  const groups = {};
  const order = ["Core", "Input", "Ducking", "Output", "Limiter", "Mixout", "FX", "Settings", "Roadie", "Popups"];
  PAGE_LIST.forEach((p) => {
    const g = p.group || "Other";
    if (!groups[g]) groups[g] = [];
    groups[g].push(p);
  });
  let html = `<h3>Jump to page</h3>`;
  order.forEach((g) => {
    if (!groups[g]) return;
    html += `<div class="grp">${escHtml(g)}</div>`;
    groups[g].forEach((p) => {
      html += `<button type="button" data-id="${escHtml(p.id)}">${escHtml(p.label || p.id)}</button>`;
    });
  });
  el.pageIndex.innerHTML = html;
  el.pageIndex.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-id]");
    if (!b) return;
    const id = b.getAttribute("data-id");
    const rec = PAGES[id];
    if (!rec) return;
    if (rec.type === "confirm" || rec.type === "message" || rec.type === "pin" || id.startsWith("popup")) {
      // Open as overlay on current page (or startup)
      if (id === "popupRoadieDetect") { startRoadie(); return; }
      if (id === "popupBTAudio" || id === "popupBTControl" || id === "popupLookForDevice" || id === "popupTWSPair") {
        startPairing(id, rec.label);
        return;
      }
      openPopup(id, { title: rec.label });
    } else {
      if (UI.pairTimer) { clearInterval(UI.pairTimer); UI.pairTimer = null; }
      if (UI.detectTimer) { clearInterval(UI.detectTimer); UI.detectTimer = null; }
      UI.popup = null;
      enterPage(id);
    }
  });
}

/* ============================================================
   Boot
   ============================================================ */
buildPageIndex();
applyBrightness();
enterPage("startup");

