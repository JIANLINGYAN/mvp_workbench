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
    else pane.textContent = logLines.join("\n");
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

  Promise.all([installFont(), fetch("/api/panel").then(function (r) { return r.json(); })]).then(function (results) {
    panel = results[1]; buildPanel(); bind(); refresh(); tickFrame();
    frameTimer = setInterval(tickFrame, 900);
  }).catch(function (e) { el("hint").textContent = String(e); });
})();
