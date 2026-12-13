/* aiui prototype runtime — fixed format. Do not edit per project.
 *
 * Inputs:  SPEC (inline JSON), AIUI_FONTS, AIUI_ASSETS.
 * Outputs: a device canvas, an IO panel (design-time control surface), and a
 *          deterministic screenshot / self-test mode.
 *
 * Fidelity rule: this renderer only implements what the C generator can emit.
 * If a style or prop is not in the spec vocabulary, the validator rejects it.
 */
(function () {
  "use strict";

  var specEl = document.getElementById("aiui-spec");
  var SPEC = JSON.parse(specEl.textContent || "{}");
  var FONTS = window.AIUI_FONTS || {};
  var FONT_DATA = window.AIUI_FONT_DATA || {};
  var ASSETS = window.AIUI_ASSETS || {};
  var COLORS = (SPEC.theme && SPEC.theme.colors) || {};
  var RADII = (SPEC.theme && SPEC.theme.radius) || {};
  var SPACES = (SPEC.theme && SPEC.theme.space) || {};
  var META = SPEC.meta || {};
  var DISPLAY = META.display || { width: 480, height: 480 };
  var PARAMS = new URLSearchParams(window.location.search);
  var SHOT = PARAMS.get("shot") === "1";
  var SELFTEST = PARAMS.get("selftest") === "1";
  var PANEL_ENABLED = PARAMS.get("panel") !== "0";

  var SCREEN_EL = document.getElementById("aiui-screen");
  var PANEL_EL = document.getElementById("aiui-panel");
  var CAPTION_EL = document.getElementById("aiui-caption");
  var DEVICE_EL = document.getElementById("aiui-device");

  var screenById = new Map();
  var nodeById = new Map();
  var subjectByName = new Map();
  var panelRefs = { subjects: {}, screens: {}, state: null, result: null, recording: null };

  var state = {
    screen: null,
    values: {},
    recording: false,
    records: [],
    recordSeq: 0,
  };

  /* ------------------------------------------------------------ indexing */
  (SPEC.screens || []).forEach(function (screen) {
    screenById.set(screen.id, screen);
    (function walk(node, sid) {
      if (!node || typeof node !== "object") return;
      if (node.id) nodeById.set(node.id, { node: node, screenId: sid });
      (node.children || []).forEach(function (c) { walk(c, sid); });
    })(screen.root, screen.id);
  });
  (SPEC.subjects || []).forEach(function (s) { subjectByName.set(s.name, s); });

  /* --------------------------------------------------------------- fonts */
  function base64Bytes(b64) {
    var raw = atob(b64);
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  async function installFonts() {
    var families = Object.keys(FONT_DATA);
    for (var i = 0; i < families.length; i++) {
      var family = families[i];
      var rec = FONT_DATA[family] || {};
      var face = new FontFace(family, base64Bytes(rec.data), {
        style: "normal",
        weight: rec.weight || "100 900",
      });
      await face.load();
      document.fonts.add(face);
    }
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
  }

  /* ------------------------------------------------------------- helpers */
  function asList(x) {
    if (x == null) return [];
    return Array.isArray(x) ? x : [x];
  }

  function clamp(v, lo, hi) {
    if (lo != null && v < lo) v = lo;
    if (hi != null && v > hi) v = hi;
    return v;
  }

  function resolveColor(value) {
    if (typeof value !== "string") return "transparent";
    if (Object.prototype.hasOwnProperty.call(COLORS, value)) return COLORS[value];
    return value;
  }

  function hexToRgba(hex, alpha255) {
    if (typeof hex !== "string") return "transparent";
    if (hex.charAt(0) !== "#") return hex;
    var h = hex.slice(1);
    var r, g, b, a = 1;
    if (h.length === 3) {
      r = parseInt(h[0] + h[0], 16);
      g = parseInt(h[1] + h[1], 16);
      b = parseInt(h[2] + h[2], 16);
    } else if (h.length === 6 || h.length === 8) {
      r = parseInt(h.slice(0, 2), 16);
      g = parseInt(h.slice(2, 4), 16);
      b = parseInt(h.slice(4, 6), 16);
      if (h.length === 8) a = parseInt(h.slice(6, 8), 16) / 255;
    } else {
      return hex;
    }
    var alpha = (alpha255 == null ? 255 : alpha255) / 255;
    return "rgba(" + r + ", " + g + ", " + b + ", " + (a * alpha).toFixed(4) + ")";
  }

  function cssColor(value, opacity) {
    return hexToRgba(resolveColor(value), opacity);
  }

  function radiusPx(value) {
    if (typeof value === "number") return value;
    if (Object.prototype.hasOwnProperty.call(RADII, value)) return RADII[value];
    return 0;
  }

  function spacePx(value) {
    if (typeof value === "number") return value;
    if (Object.prototype.hasOwnProperty.call(SPACES, value)) return SPACES[value];
    return 0;
  }

  function fontFor(name) {
    var f = FONTS[name] || {};
    return {
      family: f.family || '"Noto Sans", system-ui, sans-serif',
      size: f.size || 16,
      weight: f.weight || 400,
    };
  }

  function defaultValue(desc) {
    if (desc.type === "int") {
      if (desc.init != null) return desc.init;
      if (desc.min != null) return desc.min;
      return 0;
    }
    if (desc.type === "bool") return !!desc.init;
    return desc.init != null ? String(desc.init) : "";
  }

  function resetValues() {
    state.values = {};
    subjectByName.forEach(function (desc, name) { state.values[name] = defaultValue(desc); });
  }

  function coerce(name, raw) {
    var desc = subjectByName.get(name);
    if (!desc) return raw;
    if (desc.type === "int") {
      var n = typeof raw === "number" ? raw : parseInt(String(raw), 10);
      return Number.isFinite(n) ? n : 0;
    }
    if (desc.type === "bool") {
      if (typeof raw === "boolean") return raw;
      return raw === 1 || raw === "1" || raw === "true" || raw === "on";
    }
    return raw == null ? "" : String(raw);
  }

  function subjectOf(bind) {
    if (!bind || !bind.subject) return null;
    return subjectByName.get(bind.subject) || null;
  }

  function bindList(node) {
    return asList(node.bind);
  }

  function bindFor(node, prop) {
    var list = bindList(node);
    for (var i = 0; i < list.length; i++) {
      if (list[i] && list[i].prop === prop) return list[i];
    }
    return null;
  }

  function formatValue(value, bind, desc) {
    if (bind && bind.fmt) {
      if (bind.fmt.indexOf("%") === -1) return bind.fmt;
      return sprintf(bind.fmt, value);
    }
    if (desc && Array.isArray(desc.values) && typeof value === "number") {
      return desc.values[value] != null ? desc.values[value] : String(value);
    }
    if (typeof value === "boolean") return value ? "On" : "Off";
    return value == null ? "" : String(value);
  }

  function sprintf(fmt, value) {
    var seen = false;
    var out = String(fmt).replace(/%%|%0?(\d*)d|%s/g, function (m, width) {
      if (m === "%%") return "%";
      seen = true;
      var s = value == null ? "" : String(value);
      if (m === "%s") return s;
      var n = width ? parseInt(width, 10) : 0;
      return n ? s.padStart(n, "0") : s;
    });
    return seen ? out : String(fmt);
  }

  function effectiveText(node) {
    var bind = bindFor(node, "text");
    if (!bind) {
      return node.props && node.props.text != null ? String(node.props.text) : "";
    }
    var desc = subjectOf(bind);
    return formatValue(state.values[bind.subject], bind, desc);
  }

  function effectiveInt(node, prop, fallback) {
    var bind = bindFor(node, prop);
    if (bind) {
      var v = state.values[bind.subject];
      return typeof v === "number" ? v : parseInt(v, 10) || 0;
    }
    var props = node.props || {};
    return props[prop] != null ? props[prop] : fallback;
  }

  function effectiveChecked(node) {
    var bind = bindFor(node, "checked");
    if (bind) return !!state.values[bind.subject];
    return !!(node.props && node.props.checked);
  }

  function effectiveBool(node, prop) {
    var bind = bindFor(node, prop);
    if (bind) return !!state.values[bind.subject];
    return false;
  }

  function rangeFor(node, prop) {
    var desc = bindFor(node, prop) ? subjectOf(bindFor(node, prop)) : null;
    var props = node.props || {};
    return {
      min: props.min != null ? props.min : (desc && desc.min != null ? desc.min : 0),
      max: props.max != null ? props.max : (desc && desc.max != null ? desc.max : 100),
    };
  }

  /* ------------------------------------------------------------- layout */
  function applyLayout(el, layout, isRoot) {
    if (!layout) {
      el.style.position = "relative";
      return;
    }
    if (layout.type === "flex") {
      el.style.position = "relative";
      el.style.display = "flex";
      el.style.flexDirection = layout.dir === "row" ? "row" : "column";
      el.style.gap = (layout.gap || 0) + "px";
      el.style.padding = (layout.pad || 0) + "px";
      var cross = layout.align_cross || "start";
      el.style.alignItems = cross === "center" ? "center" : cross === "end" ? "flex-end" : cross === "stretch" ? "stretch" : "flex-start";
      var main = layout.align_main || "start";
      el.style.justifyContent =
        main === "center" ? "center" :
        main === "end" ? "flex-end" :
        main === "space_between" ? "space-between" :
        main === "space_around" ? "space-around" : "flex-start";
      if (layout.size) {
        el.style.width = layout.size[0] + "px";
        el.style.height = layout.size[1] + "px";
        el.style.flex = "0 0 auto";
      }
      el.classList.add("flex-container");
    } else {
      el.style.position = "absolute";
      el.style.left = ((layout.pos && layout.pos[0]) || 0) + "px";
      el.style.top = ((layout.pos && layout.pos[1]) || 0) + "px";
      el.style.width = ((layout.size && layout.size[0]) || 0) + "px";
      el.style.height = ((layout.size && layout.size[1]) || 0) + "px";
    }
    if (isRoot) {
      el.style.left = "0px";
      el.style.top = "0px";
      el.style.width = DISPLAY.width + "px";
      el.style.height = DISPLAY.height + "px";
    }
  }

  /* -------------------------------------------------------------- style */
  function applyStyle(el, style) {
    if (!style) return;
    if (style.bg_color) el.style.backgroundColor = cssColor(style.bg_color, style.bg_opa);
    if (style.text_color) el.style.color = cssColor(style.text_color, style.text_opa);
    if (style.border_color || style.border_width) {
      el.style.borderStyle = "solid";
      el.style.borderWidth = (style.border_width != null ? style.border_width : 1) + "px";
      el.style.borderColor = cssColor(style.border_color || "ink", style.border_opa);
    }
    if (style.radius != null) el.style.borderRadius = radiusPx(style.radius) + "px";
    var padAll = style.pad_all != null ? spacePx(style.pad_all) : null;
    var padX = style.pad_x != null ? spacePx(style.pad_x) : padAll;
    var padY = style.pad_y != null ? spacePx(style.pad_y) : padAll;
    if (padX != null) el.style.paddingLeft = el.style.paddingRight = padX + "px";
    if (padY != null) el.style.paddingTop = el.style.paddingBottom = padY + "px";
    if (style.font) {
      var f = fontFor(style.font);
      el.style.fontFamily = f.family;
      el.style.fontSize = f.size + "px";
      el.style.fontWeight = String(f.weight);
      el.style.lineHeight = "1.16";
    }
    if (style.text_align) el.dataset.align = style.text_align;
    if (style.opa != null) el.style.opacity = String(style.opa / 255);
    if (style.shadow_width) {
      var shadow = cssColor(style.shadow_color || "ink", style.shadow_opa != null ? style.shadow_opa : 80);
      el.style.boxShadow = "0 " + Math.round(style.shadow_width / 2) + "px " + style.shadow_width + "px " + shadow;
    }
    if (style.letter_space != null) el.style.letterSpacing = style.letter_space + "px";
    if (style.line_space != null) el.style.lineHeight = String(1.16 + style.line_space / 100);
  }

  /* ------------------------------------------------------------ widgets */
  function svgEl(name) {
    return document.createElementNS("http://www.w3.org/2000/svg", name);
  }

  function createWidget(node) {
    var el = document.createElement("div");
    el.className = "node " + node.type;
    el.dataset.nodeId = node.id;
    switch (node.type) {
      case "label":
        break;
      case "button": {
        var label = document.createElement("span");
        label.className = "btn-label";
        el.appendChild(label);
        break;
      }
      case "image": {
        var img = document.createElement("img");
        img.alt = "";
        el.appendChild(img);
        break;
      }
      case "slider": {
        var track = document.createElement("div");
        track.className = "track";
        var fill = document.createElement("div");
        fill.className = "fill";
        var knob = document.createElement("div");
        knob.className = "knob";
        track.appendChild(fill);
        track.appendChild(knob);
        el.appendChild(track);
        break;
      }
      case "arc": {
        var svg = svgEl("svg");
        svg.setAttribute("viewBox", "0 0 100 100");
        var tc = svgEl("circle");
        tc.setAttribute("cx", "50");
        tc.setAttribute("cy", "50");
        tc.setAttribute("r", "42");
        tc.setAttribute("pathLength", "100");
        tc.setAttribute("stroke-width", "8");
        tc.setAttribute("stroke-dasharray", "100 100");
        tc.setAttribute("class", "arc-track");
        var fc = svgEl("circle");
        fc.setAttribute("cx", "50");
        fc.setAttribute("cy", "50");
        fc.setAttribute("r", "42");
        fc.setAttribute("pathLength", "100");
        fc.setAttribute("stroke-width", "8");
        fc.setAttribute("class", "arc-fill");
        svg.appendChild(tc);
        svg.appendChild(fc);
        el.appendChild(svg);
        break;
      }
      case "bar": {
        var btrack = document.createElement("div");
        btrack.className = "track";
        var bfill = document.createElement("div");
        bfill.className = "fill";
        btrack.appendChild(bfill);
        el.appendChild(btrack);
        break;
      }
      case "switch": {
        var st = document.createElement("div");
        st.className = "track";
        var sk = document.createElement("div");
        sk.className = "knob";
        st.appendChild(sk);
        el.appendChild(st);
        break;
      }
      case "checkbox": {
        var box = document.createElement("div");
        box.className = "box";
        var clabel = document.createElement("span");
        clabel.className = "box-label";
        el.appendChild(box);
        el.appendChild(clabel);
        break;
      }
      case "dropdown": {
        var dtext = document.createElement("span");
        dtext.className = "dropdown-label";
        var caret = document.createElement("span");
        caret.className = "caret";
        el.appendChild(dtext);
        el.appendChild(caret);
        break;
      }
      case "roller": {
        var list = document.createElement("div");
        list.className = "roller-list";
        el.appendChild(list);
        break;
      }
      case "led": {
        var dot = document.createElement("div");
        dot.className = "dot";
        el.appendChild(dot);
        break;
      }
      case "line": {
        var lsvg = svgEl("svg");
        var poly = svgEl("polyline");
        poly.setAttribute("fill", "none");
        poly.setAttribute("stroke", "currentColor");
        poly.setAttribute("stroke-width", "2");
        lsvg.appendChild(poly);
        el.appendChild(lsvg);
        break;
      }
      default:
        break;
    }
    return el;
  }

  function updateText(el, type, text) {
    if (type === "label") {
      el.textContent = text;
    } else if (type === "button") {
      var span = el.querySelector(".btn-label");
      if (span) span.textContent = text;
    } else if (type === "checkbox") {
      var lbl = el.querySelector(".box-label");
      if (lbl) lbl.textContent = text;
    }
  }

  function updateSlider(el, value, min, max) {
    var span = max - min || 1;
    var pct = Math.max(0, Math.min(1, (value - min) / span));
    var fill = el.querySelector(".fill");
    var knob = el.querySelector(".knob");
    if (fill) fill.style.width = (pct * 100).toFixed(3) + "%";
    if (knob) knob.style.left = (pct * 100).toFixed(3) + "%";
  }

  function updateArc(el, value, min, max) {
    var span = max - min || 1;
    var pct = Math.max(0, Math.min(1, (value - min) / span));
    var fill = el.querySelector(".arc-fill");
    if (fill) fill.setAttribute("stroke-dasharray", (pct * 100).toFixed(3) + " 100");
  }

  function updateBar(el, value, min, max) {
    var span = max - min || 1;
    var pct = Math.max(0, Math.min(1, (value - min) / span));
    var fill = el.querySelector(".fill");
    if (fill) fill.style.width = (pct * 100).toFixed(3) + "%";
  }

  function updateSwitch(el, checked) {
    el.dataset.checked = checked ? "1" : "0";
  }

  function updateCheckbox(el, checked) {
    el.dataset.checked = checked ? "1" : "0";
  }

  function updateDropdown(el, options, selected) {
    var span = el.querySelector(".dropdown-label");
    if (span) span.textContent = options[selected] != null ? options[selected] : "";
  }

  function updateRoller(node, el, options, selected) {
    var visible = node.props && node.props.visible_rows ? node.props.visible_rows : Math.min(3, options.length);
    visible = Math.max(1, Math.min(visible, options.length));
    var start = Math.max(0, Math.min(options.length - visible, selected - Math.floor(visible / 2)));
    var list = el.querySelector(".roller-list");
    if (!list) return;
    list.innerHTML = "";
    list.style.display = "flex";
    list.style.flexDirection = "column";
    list.style.height = "100%";
    for (var i = 0; i < visible; i++) {
      var idx = start + i;
      if (idx >= options.length) break;
      var opt = document.createElement("div");
      opt.className = "option";
      opt.textContent = options[idx];
      opt.dataset.index = String(idx);
      opt.dataset.selected = idx === selected ? "1" : "0";
      opt.style.flex = "1 1 0";
      opt.style.minHeight = "0";
      opt.style.cursor = "pointer";
      list.appendChild(opt);
    }
  }

  function updateImage(el, src) {
    var img = el.querySelector("img");
    if (!img) return;
    img.src = ASSETS[src] || ("assets/" + src);
  }

  function applyNode(node, el) {
    var type = node.type;
    if (type === "label" || type === "button" || type === "checkbox") {
      updateText(el, type, effectiveText(node));
    }
    if (type === "image") {
      updateImage(el, (node.props && node.props.src) || "");
    }
    if (type === "slider" || type === "arc" || type === "bar") {
      var range = rangeFor(node, "value");
      var value = effectiveInt(node, "value", range.min);
      if (type === "slider") updateSlider(el, value, range.min, range.max);
      else if (type === "arc") updateArc(el, value, range.min, range.max);
      else updateBar(el, value, range.min, range.max);
    }
    if (type === "switch" || type === "checkbox") {
      if (type === "switch") updateSwitch(el, effectiveChecked(node));
      else updateCheckbox(el, effectiveChecked(node));
    }
    if (type === "dropdown" || type === "roller") {
      var options = (node.props && node.props.options) || [];
      var selected = effectiveInt(node, "selected", (node.props && node.props.selected) || 0);
      if (type === "dropdown") updateDropdown(el, options, selected);
      else updateRoller(node, el, options, selected);
    }
    if (type === "led") {
      var dot = el.querySelector(".dot");
      if (dot) dot.style.background = cssColor((node.props && node.props.color) || "accent");
    }
    if (type === "line") {
      var poly = el.querySelector("polyline");
      var points = (node.props && node.props.points) || [];
      if (poly) poly.setAttribute("points", points.map(function (p) { return p[0] + "," + p[1]; }).join(" "));
      var w = (node.layout && node.layout.size && node.layout.size[0]) || 100;
      var h = (node.layout && node.layout.size && node.layout.size[1]) || 100;
      var svg = el.querySelector("svg");
      if (svg) svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    }
    if (node.style && node.style.text_align) el.dataset.align = node.style.text_align;
    el.classList.toggle("hidden", effectiveBool(node, "hidden"));
    el.classList.toggle("disabled", effectiveBool(node, "disabled"));
  }

  function buildNode(node, parent, isRoot) {
    var el = createWidget(node);
    applyLayout(el, node.layout, isRoot);
    applyStyle(el, node.style);
    parent.appendChild(el);
    (node.children || []).forEach(function (child) { buildNode(child, el, false); });
    applyNode(node, el);
    wireEvents(node, el);
    return el;
  }

  /* ------------------------------------------------------------- events */
  function recordStep(step) {
    if (!state.recording) return;
    state.records.push(step);
    updateRecordUI();
  }

  function recordTap(node) {
    recordStep({ tap: node.id });
  }

  function recordSet(node, value) {
    recordStep({ set: node.id, value: value });
  }

  function fireActions(node, on, arg) {
    (node.events || []).forEach(function (ev) {
      if (ev.on !== on) return;
      var value = arg != null ? arg : (ev.arg != null ? ev.arg : 0);
      if (ev.cmd) dispatch("cmd", ev.cmd, value, false);
      else if (ev.event) dispatch("event", ev.event, value, false);
    });
  }

  function hasAction(node, on) {
    return (node.events || []).some(function (ev) { return ev.on === on; });
  }

  function wireEvents(node, el) {
    var type = node.type;
    if (type === "slider" || type === "arc" || type === "bar") {
      wireValueDrag(node, el);
      return;
    }
    if (type === "switch" || type === "checkbox") {
      el.addEventListener("click", function (e) {
        e.stopPropagation();
        var bind = bindFor(node, "checked");
        var next = bind ? !state.values[bind.subject] : !effectiveChecked(node);
        if (bind) state.values[bind.subject] = next;
        recordTap(node);
        fireActions(node, "checked", next ? 1 : 0);
        render();
      });
      return;
    }
    if (type === "dropdown") {
      el.addEventListener("click", function (e) {
        e.stopPropagation();
        var options = (node.props && node.props.options) || [];
        if (!options.length) return;
        var current = effectiveInt(node, "selected", 0);
        var next = (current + 1) % options.length;
        var bind = bindFor(node, "selected");
        if (bind) state.values[bind.subject] = next;
        recordTap(node);
        fireActions(node, "value_changed", next);
        render();
      });
      return;
    }
    if (type === "roller") {
      el.addEventListener("click", function (e) {
        var option = e.target.closest ? e.target.closest(".option") : null;
        if (!option) return;
        var idx = parseInt(option.dataset.index, 10);
        var bind = bindFor(node, "selected");
        if (bind) state.values[bind.subject] = idx;
        recordTap(node);
        fireActions(node, "value_changed", idx);
        render();
      });
      return;
    }
    var wantsClick = hasAction(node, "click") || hasAction(node, "long_press");
    if (!wantsClick) return;
    var longTimer = null;
    var longFired = false;
    el.addEventListener("pointerdown", function () {
      if (!hasAction(node, "long_press")) return;
      longFired = false;
      longTimer = window.setTimeout(function () {
        longFired = true;
        recordTap(node);
        fireActions(node, "long_press", 0);
        render();
      }, 650);
    });
    el.addEventListener("pointerup", function () {
      if (longTimer) window.clearTimeout(longTimer);
      longTimer = null;
    });
    el.addEventListener("pointerleave", function () {
      if (longTimer) window.clearTimeout(longTimer);
      longTimer = null;
    });
    el.addEventListener("click", function (e) {
      e.stopPropagation();
      if (longFired) { longFired = false; return; }
      recordTap(node);
      fireActions(node, "click", 0);
      render();
    });
  }

  function wireValueDrag(node, el) {
    var bind = bindFor(node, "value");
    if (!bind) return;
    var desc = subjectOf(bind);
    var track = el.querySelector(".track") || el;
    var active = false;

    function valueFromEvent(clientX) {
      var rect = track.getBoundingClientRect();
      var pct = rect.width ? (clientX - rect.left) / rect.width : 0;
      pct = Math.max(0, Math.min(1, pct));
      var range = rangeFor(node, "value");
      return Math.round(range.min + pct * (range.max - range.min));
    }

    function preview(v) {
      state.values[bind.subject] = v;
      var range = rangeFor(node, "value");
      if (node.type === "slider") updateSlider(el, v, range.min, range.max);
      else if (node.type === "arc") updateArc(el, v, range.min, range.max);
      else updateBar(el, v, range.min, range.max);
    }

    el.addEventListener("pointerdown", function (e) {
      active = true;
      if (el.setPointerCapture) el.setPointerCapture(e.pointerId);
      preview(valueFromEvent(e.clientX));
    });
    el.addEventListener("pointermove", function (e) {
      if (!active) return;
      preview(valueFromEvent(e.clientX));
    });
    el.addEventListener("pointerup", function (e) {
      if (!active) return;
      active = false;
      var v = valueFromEvent(e.clientX);
      preview(v);
      recordSet(node, v);
      fireActions(node, "value_changed", v);
      render();
    });
    el.addEventListener("pointercancel", function () {
      active = false;
      render();
    });
  }

  /* ------------------------------------------------------------- rules */
  function dispatch(kind, name, arg, recordIt) {
    if (recordIt) {
      if (kind === "cmd") recordStep({ cmd: name, arg: arg || 0 });
      else recordStep({ event: name, arg: arg || 0 });
    }
    (SPEC.rules || []).forEach(function (rule) {
      if (!rule.on || rule.on[kind] !== name) return;
      (rule.do || []).forEach(function (op) { applyOp(op, arg); });
    });
    if (kind === "cmd") {
      (SPEC.nav || []).forEach(function (edge) {
        if (edge.cmd === name && screenById.has(edge.screen)) state.screen = edge.screen;
      });
    }
    return true;
  }

  function applyOp(op, arg) {
    if (!op || typeof op !== "object") return;
    if (op.goto) {
      if (screenById.has(op.goto)) state.screen = op.goto;
      return;
    }
    var name = op.target;
    var desc = subjectByName.get(name);
    if (!desc) return;
    var current = state.values[name];
    var kind = op.op || "set";
    var raw;
    if (op.value_from === "arg") raw = arg;
    else if (op.value_from === "current") raw = current;
    else if (Object.prototype.hasOwnProperty.call(op, "value")) raw = op.value;
    else raw = current;

    if (kind === "toggle") {
      state.values[name] = !current;
      return;
    }
    if (kind === "add") {
      state.values[name] = coerce(name, (Number(current) || 0) + (Number(raw) || 0));
    } else if (kind === "clamp") {
      if (desc.type === "int") {
        state.values[name] = clamp(Number(current) || 0, desc.min, desc.max);
      }
    } else {
      state.values[name] = coerce(name, raw);
    }
    if (desc.type === "int" && desc.min != null && desc.max != null && kind !== "clamp") {
      state.values[name] = clamp(Number(state.values[name]) || 0, desc.min, desc.max);
    }
  }

  /* ------------------------------------------------------------- render */
  function render() {
    var screen = screenById.get(state.screen) || (SPEC.screens || [])[0];
    if (!screen) return;
    state.screen = screen.id;
    SCREEN_EL.style.width = DISPLAY.width + "px";
    SCREEN_EL.style.height = DISPLAY.height + "px";
    SCREEN_EL.style.background = COLORS.bg || "#000";
    Object.keys(COLORS).forEach(function (name) {
      SCREEN_EL.style.setProperty("--aiui-" + name.replace(/[^a-zA-Z0-9_-]/g, "-"), COLORS[name]);
    });
    SCREEN_EL.style.setProperty("--aiui-accent", COLORS.accent || "#e96b3a");
    SCREEN_EL.innerHTML = "";
    buildNode(screen.root, SCREEN_EL, true);
    updatePanel();
    updateCaption(screen);
  }

  function updateCaption(screen) {
    if (!CAPTION_EL) return;
    var bits = [
      (META.name || "prototype"),
      DISPLAY.width + "×" + DISPLAY.height,
      META.input || "touch",
      (SPEC.screens || []).length + " screens",
      "screen: " + screen.id,
    ];
    if (SHOT) bits.push("shot");
    CAPTION_EL.textContent = bits.join("  ·  ");
  }

  function goto(screenId) {
    if (!screenById.has(screenId)) return false;
    state.screen = screenId;
    render();
    return true;
  }

  /* -------------------------------------------------------------- panel */
  function mk(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  function buildPanel() {
    if (!PANEL_ENABLED || SHOT || !PANEL_EL) return;
    PANEL_EL.innerHTML = "";
    var head = mk("div", "panel-head");
    head.appendChild(mk("div", "kicker", "aiui prototype"));
    head.appendChild(mk("h1", null, (META.name || "untitled")));
    head.appendChild(mk("div", "meta", DISPLAY.width + "×" + DISPLAY.height + " · " + (META.input || "touch") + " · " + (META.language || "en")));
    PANEL_EL.appendChild(head);

    // screens
    var screensGroup = mk("div", "group");
    screensGroup.appendChild(mk("h2", null, "Screens"));
    var screenRow = mk("div", "row wrap");
    (SPEC.screens || []).forEach(function (screen) {
      var b = mk("button", "btn", screen.id);
      b.type = "button";
      b.addEventListener("click", function () { goto(screen.id); });
      panelRefs.screens[screen.id] = b;
      screenRow.appendChild(b);
    });
    screensGroup.appendChild(screenRow);
    PANEL_EL.appendChild(screensGroup);

    // commands
    if ((SPEC.commands || []).length) {
      var cg = mk("div", "group");
      cg.appendChild(mk("h2", null, "Commands → model"));
      (SPEC.commands || []).forEach(function (cmd) {
        if (cmd.exposed === false) return;
        var row = mk("div", "row");
        var b = mk("button", "btn", cmd.name);
        b.type = "button";
        var arg = null;
        if (cmd.arg === "int") {
          arg = document.createElement("input");
          arg.type = "number";
          arg.className = "num";
          arg.value = "0";
          row.appendChild(arg);
        }
        b.addEventListener("click", function () {
          dispatch("cmd", cmd.name, arg ? parseInt(arg.value, 10) || 0 : 0, true);
          render();
        });
        row.insertBefore(b, row.firstChild);
        cg.appendChild(row);
      });
      PANEL_EL.appendChild(cg);
    }

    // events
    if ((SPEC.events || []).length) {
      var eg = mk("div", "group");
      eg.appendChild(mk("h2", null, "Events → model"));
      (SPEC.events || []).forEach(function (ev) {
        if (ev.exposed === false) return;
        var row = mk("div", "row");
        var b = mk("button", "btn", ev.name);
        b.type = "button";
        var arg = null;
        if (ev.arg === "int") {
          arg = document.createElement("input");
          arg.type = "number";
          arg.className = "num";
          arg.value = "0";
          row.appendChild(arg);
        }
        b.addEventListener("click", function () {
          dispatch("event", ev.name, arg ? parseInt(arg.value, 10) || 0 : 0, true);
          render();
        });
        row.insertBefore(b, row.firstChild);
        eg.appendChild(row);
      });
      PANEL_EL.appendChild(eg);
    }

    // subjects
    var sg = mk("div", "group");
    sg.appendChild(mk("h2", null, "Subjects (state → view)"));
    (SPEC.subjects || []).forEach(function (desc) {
      if (desc.exposed === false) return;
      var wrap = mk("div", "subject");
      var nameEl = mk("div", "name", desc.name);
      var valEl = mk("div", "val", String(state.values[desc.name]));
      wrap.appendChild(nameEl);
      wrap.appendChild(valEl);
      if (desc.type === "int") {
        var input = document.createElement("input");
        input.type = "range";
        var lo = desc.min != null ? desc.min : (Array.isArray(desc.values) ? 0 : -100);
        var hi = desc.max != null ? desc.max : (Array.isArray(desc.values) ? desc.values.length - 1 : 100);
        input.min = String(lo);
        input.max = String(hi);
        input.step = "1";
        input.value = String(state.values[desc.name]);
        input.addEventListener("input", function () {
          state.values[desc.name] = parseInt(input.value, 10) || 0;
          render();
        });
        wrap.appendChild(input);
      } else if (desc.type === "bool") {
        var boxline = mk("label", "boxline");
        var cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = !!state.values[desc.name];
        cb.addEventListener("change", function () {
          state.values[desc.name] = !!cb.checked;
          render();
        });
        boxline.appendChild(cb);
        boxline.appendChild(document.createTextNode(" " + desc.name));
        wrap.appendChild(boxline);
      } else {
        var text = document.createElement("input");
        text.type = "text";
        text.className = "text";
        text.value = String(state.values[desc.name] == null ? "" : state.values[desc.name]);
        text.addEventListener("change", function () {
          state.values[desc.name] = text.value;
          render();
        });
        wrap.appendChild(text);
      }
      panelRefs.subjects[desc.name] = valEl;
      sg.appendChild(wrap);
    });
    PANEL_EL.appendChild(sg);

    // scenarios
    if ((SPEC.scenarios || []).length) {
      var scg = mk("div", "group");
      scg.appendChild(mk("h2", null, "Scenarios"));
      var list = mk("div", "scenario-list");
      (SPEC.scenarios || []).forEach(function (scenario) {
        var b = mk("button", "btn ghost", "▶ " + scenario.name);
        b.type = "button";
        b.addEventListener("click", function () {
          var result = runScenario(scenario);
          panelRefs.result.className = "scenario-result " + (result.pass ? "ok" : "fail");
          panelRefs.result.textContent = JSON.stringify(result, null, 2);
        });
        list.appendChild(b);
      });
      var all = mk("button", "btn", "run all");
      all.type = "button";
      all.addEventListener("click", function () {
        var results = (SPEC.scenarios || []).map(runScenario);
        var ok = results.every(function (r) { return r.pass; });
        panelRefs.result.className = "scenario-result " + (ok ? "ok" : "fail");
        panelRefs.result.textContent = JSON.stringify({ ok: ok, results: results }, null, 2);
      });
      list.appendChild(all);
      scg.appendChild(list);
      panelRefs.result = mk("div", "scenario-result", "");
      scg.appendChild(panelRefs.result);
      PANEL_EL.appendChild(scg);
    }

    // recording
    var rg = mk("div", "group");
    rg.appendChild(mk("h2", null, "Record → scenario"));
    var row = mk("div", "row record-row");
    var dot = mk("span", "record-dot");
    var recBtn = mk("button", "btn", "record");
    recBtn.type = "button";
    recBtn.addEventListener("click", function () {
      state.recording = !state.recording;
      if (state.recording) state.records = [];
      document.body.classList.toggle("recording", state.recording);
      recBtn.classList.toggle("active", state.recording);
      recBtn.textContent = state.recording ? "stop" : "record";
      updateRecordUI();
    });
    var exportBtn = mk("button", "btn ghost", "export JSON");
    exportBtn.type = "button";
    exportBtn.addEventListener("click", function () {
      var scenario = {
        name: "recorded_" + (state.recordSeq++),
        steps: state.records.slice(),
      };
      panelRefs.result.className = "scenario-result";
      panelRefs.result.textContent = JSON.stringify({ scenarios: [scenario] }, null, 2);
    });
    row.appendChild(dot);
    row.appendChild(recBtn);
    row.appendChild(exportBtn);
    rg.appendChild(row);
    rg.appendChild(mk("div", "hint", "Clicks become taps; drags become sets. Export and paste into prototype.spec.json → scenarios."));
    PANEL_EL.appendChild(rg);

    // state
    var stg = mk("div", "group");
    stg.appendChild(mk("h2", null, "State"));
    panelRefs.state = mk("pre", "state-pre", "");
    stg.appendChild(panelRefs.state);
    PANEL_EL.appendChild(stg);

    updatePanel();
  }

  function updatePanel() {
    if (!PANEL_ENABLED || SHOT) return;
    Object.keys(panelRefs.screens).forEach(function (id) {
      panelRefs.screens[id].classList.toggle("active", id === state.screen);
    });
    Object.keys(panelRefs.subjects).forEach(function (name) {
      var el = panelRefs.subjects[name];
      if (!el) return;
      var desc = subjectByName.get(name);
      var value = state.values[name];
      if (desc && Array.isArray(desc.values) && typeof value === "number") {
        el.textContent = (desc.values[value] != null ? desc.values[value] : value) + " (" + value + ")";
      } else {
        el.textContent = String(value);
      }
    });
    if (panelRefs.state) {
      panelRefs.state.textContent = JSON.stringify({ screen: state.screen, subjects: state.values }, null, 2);
    }
  }

  function updateRecordUI() {
    if (panelRefs.result && state.recording) {
      panelRefs.result.className = "scenario-result";
      panelRefs.result.textContent = JSON.stringify({ recorded_steps: state.records.length }, null, 2);
    }
  }

  /* ----------------------------------------------------------- scenarios */
  function resetForScenario() {
    resetValues();
    state.screen = (SPEC.screens && SPEC.screens[0] && SPEC.screens[0].id) || null;
    state.recording = false;
  }

  function nodeOnScreen(nodeId, screenId) {
    var found = nodeById.get(nodeId);
    if (!found) return null;
    if (found.screenId !== screenId) return null;
    return found.node;
  }

  function setWidgetValue(node, value) {
    var prop = null;
    if (node.type === "switch" || node.type === "checkbox") prop = "checked";
    else if (node.type === "dropdown" || node.type === "roller") prop = "selected";
    else if (node.type === "slider" || node.type === "arc" || node.type === "bar") prop = "value";
    if (!prop) return false;
    var bind = bindFor(node, prop);
    if (bind) state.values[bind.subject] = coerce(bind.subject, value);
    var evName = prop === "checked" ? "checked" : "value_changed";
    fireActions(node, evName, value);
    return true;
  }

  function activateNode(node) {
    if (!node) return false;
    if (node.type === "switch" || node.type === "checkbox") {
      var bind = bindFor(node, "checked");
      var next = bind ? !state.values[bind.subject] : !effectiveChecked(node);
      if (bind) state.values[bind.subject] = next;
      fireActions(node, "checked", next ? 1 : 0);
      return true;
    }
    if (node.type === "dropdown" || node.type === "roller") {
      var options = (node.props && node.props.options) || [];
      if (!options.length) return false;
      var current = effectiveInt(node, "selected", 0);
      var nextIndex = (current + 1) % options.length;
      var bind = bindFor(node, "selected");
      if (bind) state.values[bind.subject] = nextIndex;
      fireActions(node, "value_changed", nextIndex);
      return true;
    }
    if (!hasAction(node, "click")) return false;
    fireActions(node, "click", 0);
    return true;
  }

  function expectStep(expect, failures) {
    if (expect.subject) {
      var actual = state.values[expect.subject];
      var expected = expect.value;
      var ok = String(actual) === String(expected);
      if (!ok) failures.push({ expect: "subject", subject: expect.subject, expected: expected, actual: actual });
    }
    if (expect.screen) {
      if (state.screen !== expect.screen) {
        failures.push({ expect: "screen", expected: expect.screen, actual: state.screen });
      }
    }
    if (expect.widget) {
      var found = nodeById.get(expect.widget);
      if (!found) {
        failures.push({ expect: "widget", widget: expect.widget, error: "unknown widget" });
        return;
      }
      var node = found.node;
      if (Object.prototype.hasOwnProperty.call(expect, "text")) {
        var text = effectiveText(node);
        if (text !== String(expect.text)) failures.push({ expect: "widget.text", widget: expect.widget, expected: expect.text, actual: text });
      }
      if (Object.prototype.hasOwnProperty.call(expect, "value")) {
        var value;
        if (node.type === "switch" || node.type === "checkbox") value = effectiveChecked(node) ? 1 : 0;
        else if (node.type === "dropdown" || node.type === "roller") value = effectiveInt(node, "selected", 0);
        else value = effectiveInt(node, "value", 0);
        if (String(value) !== String(expect.value)) failures.push({ expect: "widget.value", widget: expect.widget, expected: expect.value, actual: value });
      }
    }
  }

  function runScenario(scenario) {
    resetForScenario();
    var failures = [];
    var steps = scenario.steps || [];
    for (var i = 0; i < steps.length; i++) {
      var step = steps[i];
      try {
        if (step.cmd) {
          dispatch("cmd", step.cmd, step.arg != null ? step.arg : 0, false);
        } else if (step.event) {
          dispatch("event", step.event, step.arg != null ? step.arg : 0, false);
        } else if (step.tap) {
          var node = nodeOnScreen(step.tap, state.screen);
          if (!node) {
            failures.push({ step: i + 1, error: "tap target not on current screen", widget: step.tap, screen: state.screen });
          } else if (!activateNode(node)) {
            failures.push({ step: i + 1, error: "widget cannot be activated", widget: step.tap });
          }
        } else if (step.set) {
          var setNode = nodeOnScreen(step.set, state.screen);
          if (!setNode) failures.push({ step: i + 1, error: "set target not on current screen", widget: step.set });
          else if (!setWidgetValue(setNode, step.value)) failures.push({ step: i + 1, error: "widget cannot be set", widget: step.set });
        } else if (step.expect) {
          expectStep(step.expect, failures);
        } else {
          failures.push({ step: i + 1, error: "unknown step" });
        }
      } catch (err) {
        failures.push({ step: i + 1, error: String(err) });
      }
    }
    return { name: scenario.name, pass: failures.length === 0, failures: failures };
  }

  function runSelftest() {
    var scenarios = SPEC.scenarios || [];
    var results = scenarios.map(runScenario);
    var ok = results.every(function (r) { return r.pass; });
    var pre = document.createElement("pre");
    pre.id = "aiui-selftest";
    pre.style.display = "none";
    pre.textContent = JSON.stringify({ ok: ok, results: results });
    document.body.appendChild(pre);
    document.title = "aiui-selftest " + (ok ? "ok" : "fail");
    resetForScenario();
    render();
    return { ok: ok, results: results };
  }

  /* --------------------------------------------------------------- boot */
  function applyQuery() {
    var screen = PARAMS.get("screen");
    if (screen && screenById.has(screen)) state.screen = screen;
    var set = PARAMS.get("set");
    if (set) {
      set.split(",").forEach(function (pair) {
        var idx = pair.indexOf(":");
        if (idx === -1) return;
        var name = decodeURIComponent(pair.slice(0, idx));
        var raw = decodeURIComponent(pair.slice(idx + 1));
        if (subjectByName.has(name)) state.values[name] = coerce(name, raw);
      });
    }
  }

  async function boot() {
    resetValues();
    state.screen = (SPEC.screens && SPEC.screens[0] && SPEC.screens[0].id) || null;
    document.body.classList.toggle("shot", SHOT);
    if (SHOT) {
      if (DEVICE_EL) {
        DEVICE_EL.style.padding = "0";
        DEVICE_EL.style.borderRadius = "0";
        DEVICE_EL.style.background = "transparent";
        DEVICE_EL.style.boxShadow = "none";
      }
      document.documentElement.style.background = COLORS.bg || "#000";
    }
    applyQuery();
    try {
      await installFonts();
    } catch (err) {
      window.__AIUI_BOOT_ERROR__ = "font: " + String(err);
    }
    buildPanel();
    render();
    if (SELFTEST) runSelftest();
    window.AIUI = {
      spec: SPEC,
      state: state,
      dispatch: dispatch,
      render: render,
      goto: goto,
      runScenario: runScenario,
      runSelftest: runSelftest,
    };
    window.__AIUI_READY__ = true;
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { boot(); });
  } else {
    boot();
  }
})();
