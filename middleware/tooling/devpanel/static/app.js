(function () {
  "use strict";
  var panel = null;
  var tree = null;
  var state = null;
  var perf = null;
  var logLines = [];
  var recording = false;
  var records = [];
  var activeTab = "state";
  var frameTimer = null;
  var liveMode = false;
  var liveTree = null;
  var liveHit = null;
  var lastInspect = null;

  function el(id) { return document.getElementById(id); }

  function installFont() {
    // CSS @font-face on a WOFF sometimes errors in headless Chromium; loading
    // the bytes through FontFace(ArrayBuffer) is deterministic.
    return fetch("/AIUISans.woff")
      .then(function (r) { return r.arrayBuffer(); })
      .then(function (buf) { return new FontFace("AIUI Panel", buf).load(); })
      .then(function (face) { document.fonts.add(face); })
      .catch(function () {});
  }
  function button(text, cls, fn) { var b = document.createElement("button"); b.textContent = text; if (cls) b.className = cls; b.onclick = fn; return b; }
  function post(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json(); })
      .catch(function (e) { setHint(String(e)); });
  }
  function setHint(t) { el("hint").textContent = t; }
  function record(kind, name, value) {
    if (!recording) return;
    var step = {}; step[kind] = name; if (value !== undefined && value !== null) step.value = value;
    records.push(step);
    el("recordLog").textContent = JSON.stringify({ steps: records }, null, 2);
  }
  function send(kind, name, value, recordIt) {
    if (recordIt !== false) record(kind, name, value);
    return post("/api/send", { kind: kind, name: name, value: value || 0 }).then(function (r) {
      if (r && r.ok) { state = r.state; renderState(); refresh(); }
      else setHint((r && r.error) || "send failed");
    });
  }

  function buildPanel() {
    el("project").textContent = panel.project || "project";
    var input = panel.input;
    if (input && typeof input === "object") input = input.kind || "touch";
    el("meta").textContent = panel.display ? (panel.display.width + "×" + panel.display.height + " · " + (input || "touch") + " · " + panel.screens.length + " screens") : "";
    var screens = el("screens");
    panel.screens.forEach(function (s) {
      screens.appendChild(button(s.id, "", function () { send("screen", s.id, 0); }));
    });
    function addControl(parent, c) {
      var box = document.createElement("div"); box.className = "ctrl";
      var name = document.createElement("div"); name.className = "name";
      name.textContent = c.label || c.id; box.appendChild(name);
      if (c.kind === "command") {
        box.appendChild(button(c.label || c.command, c.primary ? "primary" : "", function () { send("cmd", c.command, 0); }));
      } else if (c.kind === "event") {
        if (c.control === "number") {
          var n = document.createElement("input"); n.type = "number"; n.value = "0"; n.className = "num";
          var sendBtn = button("send", "", function () { send("event", c.event, parseInt(n.value, 10)); });
          var er = document.createElement("div"); er.className = "row"; er.appendChild(n); er.appendChild(sendBtn); box.appendChild(er);
        } else {
          box.appendChild(button(c.label || c.event, "", function () { send("event", c.event, 0); }));
        }
      } else if (c.kind === "subject") {
        var val = document.createElement("span"); val.className = "value";
        if (c.control === "slider") {
          var s = document.createElement("input"); s.type = "range";
          s.min = c.min != null ? c.min : 0; s.max = c.max != null ? c.max : 100; s.step = 1;
          s.value = c.init != null ? c.init : s.min;
          s.oninput = function () { val.textContent = s.value + (c.unit || ""); };
          s.onchange = function () { send("state", c.subject, parseInt(s.value, 10)); };
          box.appendChild(s); box.appendChild(val); val.textContent = s.value + (c.unit || "");
        } else if (c.control === "switch") {
          var cb = document.createElement("input"); cb.type = "checkbox";
          cb.onchange = function () { send("state", c.subject, cb.checked ? "true" : "false"); };
          box.appendChild(cb); box.appendChild(val); val.textContent = "off";
        } else {
          var t = document.createElement("input"); t.type = "text"; t.value = c.init || ""; t.style.width = "100%";
          t.onchange = function () { send("state", c.subject, t.value); };
          box.appendChild(t);
        }
      }
      if (c.hint) { var h = document.createElement("div"); h.className = "hint"; h.textContent = c.hint; box.appendChild(h); }
      parent.appendChild(box);
    }

    if (panel.controls && panel.controls.length) {
      el("events").parentElement.style.display = "none";
      el("subjects").parentElement.style.display = "none";
      var byGroup = {};
      panel.controls.forEach(function (c) {
        if (c.kind === "screen") return;
        var g = c.group || "actions";
        (byGroup[g] = byGroup[g] || []).push(c);
      });
      var groups = (panel.groups || []).filter(function (g) { return byGroup[g.id]; });
      groups.forEach(function (g) {
        var h = document.createElement("h2"); h.textContent = g.label || g.id;
        el("commands").appendChild(h);
        byGroup[g.id].forEach(function (c) { addControl(el("commands"), c); });
      });
    } else {
      panel.commands.forEach(function (c) {
        if (c.exposed === false) return;
        var row = document.createElement("div"); row.className = "row";
        var arg = null;
        if (c.arg === "int") { arg = document.createElement("input"); arg.type = "number"; arg.value = "0"; arg.className = "num"; }
        row.appendChild(button(c.name, "", function () { send("cmd", c.name, arg ? parseInt(arg.value, 10) : 0); }));
        if (arg) row.appendChild(arg);
        el("commands").appendChild(row);
      });
      panel.events.forEach(function (e) {
        if (e.exposed === false) return;
        var row = document.createElement("div"); row.className = "row";
        var arg = null;
        if (e.arg === "int") { arg = document.createElement("input"); arg.type = "number"; arg.value = "0"; arg.className = "num"; }
        row.appendChild(button(e.name, "", function () { send("event", e.name, arg ? parseInt(arg.value, 10) : 0); }));
        if (arg) row.appendChild(arg);
        el("events").appendChild(row);
      });
      panel.subjects.forEach(function (s) {
        if (s.exposed === false) return;
        var wrap = document.createElement("div"); wrap.className = "subject";
        var head = document.createElement("div"); head.className = "head";
        head.appendChild(document.createElement("span")).textContent = s.name;
        var val = document.createElement("span"); val.textContent = ""; head.appendChild(val);
        wrap.appendChild(head);
        if (s.type === "int") {
          var input = document.createElement("input"); input.type = "range";
          var lo = s.min != null ? s.min : (s.values ? 0 : -100);
          var hi = s.max != null ? s.max : (s.values ? s.values.length - 1 : 100);
          input.min = lo; input.max = hi; input.step = 1; input.value = s.init != null ? s.init : lo;
          input.oninput = function () { val.textContent = input.value; };
          input.onchange = function () { send("state", s.name, parseInt(input.value, 10)); };
          wrap.appendChild(input); val.textContent = input.value;
        } else if (s.type === "bool") {
          var cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!s.init;
          cb.onchange = function () { send("state", s.name, cb.checked ? "true" : "false"); };
          wrap.appendChild(cb); val.textContent = String(!!s.init);
        } else {
          var text = document.createElement("input"); text.type = "text"; text.value = s.init || ""; text.style.width = "100%";
          text.onchange = function () { send("state", s.name, text.value); };
          wrap.appendChild(text); val.textContent = text.value;
        }
        el("subjects").appendChild(wrap);
      });
    }
    var sel = el("widgetSelect");
    panel.widgets.forEach(function (w) {
      if (!w.id) return;
      var o = document.createElement("option"); o.value = w.id; o.textContent = w.screen + "/" + w.id; sel.appendChild(o);
    });
    var ref = el("referenceSelect");
    (panel.shots || []).forEach(function (s) {
      var o = document.createElement("option"); o.value = s.file.replace(/^reference\//, ""); o.textContent = s.name; ref.appendChild(o);
    });
  }

  function findNode(node, x, y) {
    var best = null;
    function walk(n) {
      if (!n) return;
      var inside = x >= n.x && x <= n.x + n.w && y >= n.y && y <= n.y + n.h;
      if (inside && n.name) best = n;
      (n.children || []).forEach(walk);
    }
    walk(node);
    return best;
  }

  function refresh() {
    if (liveMode) return liveRefresh();
    return Promise.all([
      fetch("/api/state").then(function (r) { return r.json(); }).then(function (d) { state = d; renderState(); }).catch(function () {}),
      fetch("/api/tree").then(function (r) { return r.json(); }).then(function (d) { tree = d; if (activeTab === "tree") renderPane(); }).catch(function () {}),
      fetch("/api/perf").then(function (r) { return r.json(); }).then(function (d) { perf = d; if (activeTab === "perf") renderPane(); }).catch(function () {}),
      fetch("/api/log").then(function (r) { return r.json(); }).then(function (d) { logLines = d.log || []; if (activeTab === "log") renderPane(); }).catch(function () {})
    ]);
  }

  function renderState() {
    if (activeTab === "state") renderPane();
  }
  function renderPane() {
    var pane = el("pane");
    if (activeTab === "state") pane.textContent = JSON.stringify(state, null, 2);
    else if (activeTab === "tree") pane.textContent = JSON.stringify(tree, null, 2);
    else if (activeTab === "perf") pane.textContent = JSON.stringify(perf, null, 2);
    else pane.textContent = (typeof logLines[0] === "string") ? logLines.join("\n") : JSON.stringify(logLines, null, 2);
  }

  function tickFrame() {
    el("frame").src = "/api/frame.png?t=" + Date.now();
  }

  function bind() {
    el("frame").onerror = function () { setHint("simulator not running — run aiui build"); };
    el("refreshBtn").onclick = function () { refresh(); tickFrame(); };
    el("snapBtn").onclick = tickFrame;
    el("tapBtn").onclick = function () { send("tap", el("widgetSelect").value); };
    el("setBtn").onclick = function () { send("set", el("widgetSelect").value, parseInt(el("setValue").value, 10)); };
    el("frame").onclick = function (ev) {
      if (!tree || !state) return;
      var img = el("frame"); var r = img.getBoundingClientRect();
      var x = (ev.clientX - r.left) * (img.naturalWidth / r.width);
      var y = (ev.clientY - r.top) * (img.naturalHeight / r.height);
      var node = findNode(tree, x, y);
      if (node) send("tap", node.name);
      else setHint("no widget at " + Math.round(x) + "," + Math.round(y));
    };
    el("recordBtn").onclick = function () {
      recording = !recording;
      el("recordBtn").classList.toggle("active", recording);
      el("recordBtn").textContent = recording ? "■ stop" : "● record";
      if (recording) { records = []; el("recordLog").textContent = "recording…"; }
    };
    el("exportBtn").onclick = function () {
      var blob = new Blob([JSON.stringify({ name: "panel_recorded", steps: records }, null, 2)], { type: "application/json" });
      var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "scenario.json"; a.click();
    };
    el("replayBtn").onclick = function () { post("/api/replay", { steps: records }).then(function (r) { if (r.ok) { state = r.state; refresh(); tickFrame(); } }); };
    el("diffBtn").onclick = function () {
      var ref = el("referenceSelect").value;
      if (!ref) { setHint("no reference"); return; }
      post("/api/diff", { reference: ref }).then(function (r) {
        if (!r.ok) { setHint(r.error || "diff failed"); return; }
        el("diffResult").textContent = JSON.stringify({ pass: r.report.pass, diff_ratio: r.report.diff_ratio, mean_abs_diff: r.report.mean_abs_diff });
        var h = el("heatmap"); h.src = "/api/heatmap.png?t=" + Date.now(); h.style.display = "block";
      });
    };
    document.querySelectorAll(".tabs button").forEach(function (b) {
      b.onclick = function () {
        document.querySelectorAll(".tabs button").forEach(function (x) { x.classList.remove("active"); });
        b.classList.add("active"); activeTab = b.dataset.tab; renderPane();
      };
    });
  }

  // ---- live console mode (LIVE-API v1: click -> inspect -> /api/spec/apply) ----
  function bootLive(status) {
    liveMode = true;
    document.body.classList.add("live");
    el("inspector").hidden = false;
    installFont();
    el("project").textContent = status.project || "live project";
    el("meta").textContent = "session " + ((status.session && status.session.id) || "?") +
      " · spec " + String(status.spec_sha256 || "").slice(0, 10);
    bind();
    bindLiveInspector();
    liveRefresh();
    refreshLiveWidgets();
    tickFrame();
    frameTimer = setInterval(tickFrame, 1200);
    setInterval(liveRefresh, 2500);
  }

  function liveRefresh() {
    return Promise.all([
      fetch("/api/status").then(function (r) { return r.json(); }).then(function (d) {
        if (!d || !d.ok) return;
        el("meta").textContent = "session " + ((d.session && d.session.id) || "?") +
          " · spec " + String(d.spec_sha256 || "").slice(0, 10) +
          " · reload " + ((d.reload && d.reload.last_ms) || 0) + "ms/" + ((d.reload && d.reload.count) || 0);
      }).catch(function () {}),
      fetch("/api/state").then(function (r) { return r.json(); }).then(function (d) { if (d && d.ok) { state = d; renderState(); } }).catch(function () {}),
      fetch("/api/tree").then(function (r) { return r.json(); }).then(function (d) { if (d && d.ok) { liveTree = d; tree = d; if (activeTab === "tree") renderPane(); } }).catch(function () {}),
      fetch("/api/perf").then(function (r) { return r.json(); }).then(function (d) { if (d && d.ok) { perf = d; if (activeTab === "perf") renderPane(); } }).catch(function () {}),
      fetch("/api/log?limit=120").then(function (r) { return r.json(); }).then(function (d) { if (d && d.ok) { logLines = d.entries || []; if (activeTab === "log") renderPane(); } }).catch(function () {})
    ]);
  }

  function refreshLiveWidgets() {
    return fetch("/api/tree").then(function (r) { return r.json(); }).then(function (d) {
      if (!d || !d.ok) return;
      liveTree = d; tree = d;
      var screens = el("screens"); screens.innerHTML = "";
      d.screens.forEach(function (s) {
        screens.appendChild(button(s.id, "", function () { liveSend("screen", s.id, 0); }));
      });
      var sel = el("widgetSelect"); sel.innerHTML = "";
      d.screens.forEach(function (s) {
        (s.widgets || []).forEach(function (w) {
          if (!w.name) return;
          var o = document.createElement("option"); o.value = w.name; o.textContent = s.id + "/" + w.name; sel.appendChild(o);
        });
      });
    }).catch(function () {});
  }

  function liveSend(kind, name, value) {
    return post("/api/send", { kind: kind, name: name, value: value || 0 }).then(function (r) {
      if (r && r.ok) { setHint(kind + " " + name + " ok"); tickFrame(); liveRefresh(); }
      else setHint((r && r.error && r.error.message) || "send failed");
    });
  }

  function liveScreenshot() {
    var name = prompt("screenshot name", "home_idle"); if (!name) return;
    post("/api/screenshot", { name: name, screen: liveHit && liveHit.screen }).then(function (r) {
      setHint(r && r.ok ? "saved " + r.file : "screenshot failed");
    });
  }

  function bindLiveInspector() {
    el("refreshBtn").onclick = function () { liveRefresh(); tickFrame(); };
    el("snapBtn").onclick = liveScreenshot;
    el("tapBtn").onclick = function () { liveSend("tap", el("widgetSelect").value, 0); };
    el("setBtn").onclick = function () { liveSend("set", el("widgetSelect").value, parseInt(el("setValue").value, 10)); };
    el("recordBtn").onclick = function () {
      recording = !recording;
      el("recordBtn").classList.toggle("active", recording);
      el("recordBtn").textContent = recording ? "■ stop" : "● record";
      if (recording) {
        records = []; el("recordLog").textContent = "recording…";
        post("/api/scenario/record", { action: "start" });
      } else {
        var save = prompt("save trace as (project-relative)", "design/traces/console.json");
        post("/api/scenario/record", { action: "stop", save: save || undefined }).then(function (r) {
          el("recordLog").textContent = r && r.ok ? ("saved " + r.file + " (" + r.steps + " steps)") : "record stop failed";
        });
      }
    };
    el("exportBtn").onclick = function () {
      var blob = new Blob([JSON.stringify({ name: "console_recorded", steps: records }, null, 2)], { type: "application/json" });
      var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "scenario.json"; a.click();
    };
    el("replayBtn").onclick = function () {
      post("/api/replay", { steps: records }).then(function (r) {
        setHint(r && r.ok ? ("replay " + (r.pass ? "passed" : "failed")) : "replay failed");
        liveRefresh(); tickFrame();
      });
    };
    el("frame").onclick = function (ev) {
      var img = el("frame"); var r = img.getBoundingClientRect();
      var x = Math.round((ev.clientX - r.left) * (img.naturalWidth / r.width));
      var y = Math.round((ev.clientY - r.top) * (img.naturalHeight / r.height));
      post("/api/inspect", { x: x, y: y }).then(function (hit) {
        if (!hit || !hit.ok) {
          liveHit = null; lastInspect = null;
          el("inspectHeader").textContent = "no widget at " + x + "," + y;
          el("inspectJson").textContent = ""; clearEditFields(); return;
        }
        liveHit = hit; lastInspect = { x: x, y: y };
        renderInspection(hit);
        setHint("inspecting " + hit.id + " @" + hit.source.line + ":" + hit.source.column);
      });
    };
    el("applyEditBtn").onclick = applyLiveEdit;
    el("clearEditBtn").onclick = function () { if (liveHit) renderInspection(liveHit); };
    el("themeTokenSelect").onchange = function () {
      var value = el("themeTokenSelect").value; if (!value || !liveHit) return;
      var theme = (liveHit.markup && liveHit.markup.theme) || {};
      var parts = value.split(":"); var found = (theme[parts[0] + "s"] || {})[parts[1]];
      el("themeTokenValue").value = (found != null && typeof found === "object")
        ? JSON.stringify(found) : (found == null ? "" : String(found));
    };
    document.querySelectorAll(".tabs button").forEach(function (b) {
      b.onclick = function () {
        document.querySelectorAll(".tabs button").forEach(function (x) { x.classList.remove("active"); });
        b.classList.add("active"); activeTab = b.dataset.tab; renderPane();
      };
    });
  }

  function clearEditFields() {
    el("editText").value = ""; el("editStyleName").value = ""; el("editStyleValue").value = "";
    el("themeTokenSelect").innerHTML = '<option value="">token…</option>';
    el("themeTokenValue").value = "";
    el("diagnostics").textContent = ""; el("diagnostics").className = "small diag";
  }

  function renderInspection(hit, keepDiagnostics) {
    var attrs = (hit.markup && hit.markup.attrs) || {};
    el("inspectHeader").textContent = hit.type + " · " + hit.id + " · " + hit.screen +
      " · node " + hit.node + " · " + (hit.rect || []).join(",");
    el("inspectWhere").textContent = (hit.source && (hit.source.file + ":" + hit.source.line + ":" + hit.source.column)) || "";
    el("inspectJson").textContent = JSON.stringify({
      props: hit.props, style: hit.style, bind: hit.bind, events: hit.events
    }, null, 2);
    el("editText").value = attrs.text == null ? "" : attrs.text;
    var styleKeys = Object.keys(hit.style || {});
    if (styleKeys.length) {
      var byKey = (hit.markup && hit.markup.style_attr_by_key) || {};
      el("editStyleName").value = byKey[styleKeys[0]] || styleKeys[0];
      el("editStyleValue").value = String(hit.style[styleKeys[0]]);
    } else {
      el("editStyleName").value = ""; el("editStyleValue").value = "";
    }
    var select = el("themeTokenSelect");
    select.innerHTML = '<option value="">token…</option>';
    var theme = (hit.markup && hit.markup.theme) || {};
    [["color", "colors"], ["font", "fonts"], ["radius", "radius"], ["space", "space"]].forEach(function (pair) {
      Object.keys(theme[pair[1]] || {}).forEach(function (name) {
        var o = document.createElement("option"); o.value = pair[0] + ":" + name;
        o.textContent = pair[0] + "/" + name; select.appendChild(o);
      });
    });
    if (!keepDiagnostics) {
      el("diagnostics").textContent = ""; el("diagnostics").className = "small diag";
    }
  }

  function formatDiagnostics(payload) {
    if (!payload) return "apply failed";
    var err = payload.error || {};
    if (Array.isArray(err.details) && err.details.length) {
      return (err.message || err.code || "compile failed") + "\n" + err.details.map(function (d) {
        return (d.file || "?") + ":" + d.line + ":" + d.column + "  " + d.code + "  " + d.message +
          (d.hint ? "\n    hint: " + d.hint : "");
      }).join("\n");
    }
    return (err.message || err.code || "apply failed") + (err.hint ? "\n" + err.hint : "");
  }

  function applyLiveEdit() {
    if (!liveHit) { setHint("click the device frame to inspect a widget first"); return; }
    var node = liveHit.id;
    var attrs = (liveHit.markup && liveHit.markup.attrs) || {};
    var ops = [];
    var text = el("editText").value;
    if (text !== (attrs.text == null ? "" : attrs.text)) {
      ops.push({ op: "set-attr", node: node, name: "text", value: text });
    }
    var styleName = el("editStyleName").value.trim();
    if (styleName) {
      ops.push({ op: "set-style", node: node, name: styleName, value: el("editStyleValue").value });
    }
    var token = el("themeTokenSelect").value;
    if (token) {
      var parts = token.split(":");
      ops.push({ op: "set-token", name: parts[1], kind: parts[0], value: el("themeTokenValue").value });
    }
    if (!ops.length) { setHint("nothing to apply"); return; }
    var diagnostics = el("diagnostics");
    post("/api/spec/apply", { ops: ops }).then(function (r) {
      if (!r || !r.ok) {
        diagnostics.textContent = formatDiagnostics(r);
        diagnostics.className = "small diag bad";
        setHint("apply rejected — markup untouched"); return;
      }
      diagnostics.textContent = "reloaded in " + ((r.reload && r.reload.ms) || 0) + " ms · spec " +
        String(r.spec_sha256 || "").slice(0, 12) + " · warnings: " + ((r.diagnostics || []).length);
      diagnostics.className = "small diag ok";
      setHint("applied");
      refreshLiveWidgets(); liveRefresh(); tickFrame();
      if (lastInspect) {
        post("/api/inspect", lastInspect).then(function (hit) {
          if (hit && hit.ok) { liveHit = hit; renderInspection(hit, true); }
        });
      }
    });
  }

  // ---- mode boot: live console when /api/status answers, else aiui panel ----
  function bootPanel() {
    Promise.all([installFont(), fetch("/api/panel").then(function (r) { return r.json(); })]).then(function (results) {
      panel = results[1]; buildPanel(); bind(); refresh(); tickFrame();
      frameTimer = setInterval(tickFrame, 900);
    }).catch(function (e) { el("hint").textContent = String(e); });
  }

  fetch("/api/status").then(function (r) { return r.ok ? r.json() : null; }).then(function (status) {
    if (status && status.ok) { bootLive(status); return; }
    bootPanel();
  }).catch(function () { bootPanel(); });
})();
