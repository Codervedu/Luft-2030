"use strict";
const $ = (id) => document.getElementById(id);
const NAMES = { no2: "NO₂", pm10: "PM10", pm25: "PM2.5" };
const LONG = { no2: "nitrogen dioxide, mostly from traffic", pm10: "coarse dust", pm25: "fine dust" };
const VERDICTS = { above: "Above", close: "Too close to call", within: "Within" };
const MODELS = {
  yesterday: "Same as yesterday", typical_week: "Average of the past week",
  trees: "Trees, readings only", trees_weather: "Trees with weather forecast",
  chronos: "Chronos-3, readings only", chronos_weather: "Chronos-3 with weather forecast",
};
const load = async (name) => {
  const reply = await fetch(`data/${name}.json`);
  if (!reply.ok) throw new Error(`Could not load ${name}`);
  return reply.json();
};
const svg = (tag, attributes = {}, text) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attributes)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
};
const element = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
};
function choices(box, options, current, choose) {
  const buttons = options.map((key) => {
    const button = element("button", NAMES[key]);
    button.onclick = () => { mark(key); choose(key); };
    box.append(button);
    return [key, button];
  });
  const mark = (key) => buttons.forEach(([k, b]) => b.setAttribute("aria-pressed", k === key));
  mark(current);
  return { mark, only: (keys) => buttons.forEach(([k, b]) => { b.hidden = !keys.includes(k); }) };
}

/* ---------- The map ---------- */
async function startMap() {
  const [germany, states] = await Promise.all([load("germany"), load("states")]);
  let pollutant = "no2", rule = "now", chosen = null, touched = false;
  const width = 620, stretch = Math.cos((51.2 * Math.PI) / 180), scale = width / ((15.1 - 5.8) * stretch);
  const place = (lon, lat) => [(lon - 5.8) * stretch * scale, (55.1 - lat) * scale];
  const map = $("map");
  map.setAttribute("viewBox", `0 0 ${width} ${Math.round((55.1 - 47.2) * scale)}`);
  for (const state of states) {
    const d = state.rings.map((ring) => "M" + ring.map((p) => place(...p).map((n) => n.toFixed(1)).join(" ")).join("L") + "Z").join("");
    map.append(svg("path", { d, class: "land", "fill-rule": "evenodd" }));
  }
  // Draw the dirtiest stations last, so they are never hidden under clean neighbours.
  const order = germany.stations.slice().sort((a, b) => (a.no2 || a.pm10 || a.pm25)[0] - (b.no2 || b.pm10 || b.pm25)[0]);
  const dots = order.map((station) => {
    const [cx, cy] = place(station.lon, station.lat);
    const dot = svg("circle", { cx, cy, r: 4 });
    dot.append(svg("title", {}, station.name));
    dot.onclick = dot.onmouseenter = () => { chosen = station; draw(); };
    map.append(dot);
    return { station, dot };
  });
  const verdict = (station) => {
    if (!station[pollutant]) return null;
    if (rule === "future") return station[pollutant][2];
    return Math.round(station[pollutant][0]) > germany.now[pollutant].year ? "above" : "within";
  };
  const key = (kind) => {
    const item = element("li"), icon = svg("svg", { width: 16, height: 16, viewBox: "0 0 16 16" });
    const look = { above: { fill: "#d9480f", r: 7 }, close: { fill: "#f7f9fa", stroke: "#d9480f", "stroke-width": 2.5, r: 5.5 }, within: { fill: "#1559a8", r: 4 } }[kind];
    icon.append(svg("circle", { cx: 8, cy: 8, ...look }));
    item.append(icon, VERDICTS[kind]);
    return item;
  };
  $("key").append(key("above"), key("close"), key("within"));

  function draw() {
    const count = { above: 0, close: 0, within: 0 };
    for (const { station, dot } of dots) {
      const v = verdict(station);
      dot.style.display = v ? "" : "none";
      if (!v) continue;
      count[v] += 1;
      dot.setAttribute("class", v + (station === chosen ? " chosen" : ""));
      dot.setAttribute("r", { above: 7, close: 5, within: 4 }[v]);
    }
    const total = count.above + count.close + count.within;
    $("tally").textContent = rule === "now"
      ? `${count.above} of ${total} stations are above today’s annual limit for ${NAMES[pollutant]} (${LONG[pollutant]}).`
      : `${count.above} of ${total} stations are above a 2030 limit for ${NAMES[pollutant]}. Another ${count.close} are too close to call.`;
    $("sign-now").textContent = germany.now[pollutant].year;
    $("sign-future").textContent = germany.future[pollutant].year;
    document.querySelectorAll(".sign").forEach((b) => b.setAttribute("aria-pressed", b.dataset.rule === rule));
    const reading = chosen && chosen[pollutant];
    $("picked").textContent = !chosen ? "Point at a station, or tap it, to see its 2025 readings."
      : !reading ? `${chosen.name} does not report enough ${NAMES[pollutant]} readings.`
      : `${chosen.name}: average ${reading[0]} µg/m³ in 2025, with ${reading[1]} ${reading[1] === 1 ? "day" : "days"} above the 2030 daily limit of ${germany.future[pollutant].day} (18 allowed).`;
    table();
  }
  function table() {
    const query = $("search").value.trim().toLowerCase();
    const rows = germany.stations
      .filter((s) => s[pollutant] && `${s.name} ${s.state}`.toLowerCase().includes(query))
      .sort((a, b) => b[pollutant][0] - a[pollutant][0])
      .map((s) => {
        const row = element("tr"), [mean, days, v] = s[pollutant];
        row.append(...[s.name, s.state, mean.toFixed(1), days, VERDICTS[v]].map((t) => element("td", t)));
        return row;
      });
    $("stations").tBodies[0].replaceChildren(...rows);
  }
  $("search").oninput = table;
  document.querySelectorAll(".sign").forEach((b) => { b.onclick = () => { touched = true; rule = b.dataset.rule; draw(); }; });
  choices($("map-pollutant"), ["no2", "pm10", "pm25"], pollutant, (key) => { touched = true; pollutant = key; draw(); });
  draw();
  // The one bit of theatre: show today's calm map first, then switch to 2030 once.
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  setTimeout(() => { if (!touched) { rule = "future"; draw(); } }, calm ? 0 : 1400);
}

/* ---------- One day, forecast and measured ---------- */
async function startReplay() {
  const info = await load("replay"), cache = {};
  const start = new Date(info.first + "T00:00:00Z");
  let station = 3099, pollutant = "no2", model = info.models[0], day = 0, revealed = false, data;
  $("year").textContent = info.first.slice(0, 4);
  for (const s of info.stations) $("station").append(new Option(`${s.city}, ${s.name} (${s.kind})`, s.id));
  $("station").value = station;
  for (const m of info.models) $("model").append(new Option(MODELS[m], m));
  $("model-label").hidden = info.models.length < 2;
  $("day").max = info.days - 1;
  const limits = (await load("germany")).future;
  const tabs = choices($("day-pollutant"), ["no2", "pm10", "pm25"], pollutant, (key) => { pollutant = key; draw(); });

  const slice = (values, d = day) => values.slice(d * 24, d * 24 + 24);
  const mean = (values, least = 1) => {
    const known = values.filter((v) => v !== null);
    return known.length >= least ? known.reduce((a, b) => a + b, 0) / known.length : null;
  };
  const H = 380, L = 44, R = 12, T = 26, B = 34;
  let W = 760, view;

  function draw() {
    const series = data[pollutant], own = series[model];
    const now = { measured: slice(series.measured), low: slice(own.low), mid: slice(own.mid), high: slice(own.high) };
    const date = new Date(start.getTime() + day * 864e5);
    const label = date.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
    $("day-title").textContent = label;
    $("day").value = day;
    $("day").setAttribute("aria-valuetext", label);
    // Fitting the scale to a hidden line would give the answer away, so it only grows on reveal.
    const top = Math.max(20, ...now.high, ...(revealed ? now.measured : []));
    const step = [5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => top / s <= 5) || 2000;
    const ceiling = Math.ceil(top / step) * step;
    W = Math.max(300, Math.round($("chart").clientWidth) || 760);
    const x = (hour) => L + ((hour + 0.5) / 24) * (W - L - R), y = (v) => H - B - (v / ceiling) * (H - T - B);
    const chart = $("chart");
    chart.setAttribute("viewBox", `0 0 ${W} ${H}`);
    chart.replaceChildren();
    for (let v = 0; v <= ceiling; v += step) {
      chart.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "#d5e2ea" }));
      chart.append(svg("text", { x: L - 8, y: y(v) + 5, "text-anchor": "end" }, v));
    }
    chart.append(svg("text", { x: 0, y: 14 }, `${NAMES[pollutant]}, µg/m³`));
    for (const hour of [0, 6, 12, 18]) chart.append(svg("text", { x: x(hour), y: H - 10, "text-anchor": "middle" }, `${String(hour).padStart(2, "0")}:00`));
    const path = (values) => values.reduce((d, v, i) => v === null ? d : d + `${d && values[i - 1] !== null ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`, "");
    const both = now.low.map((v, i) => i).filter((i) => now.low[i] !== null && now.high[i] !== null);
    if (both.length) chart.append(svg("path", { fill: "#bcd4ee", d: "M" + both.map((i) => `${x(i)} ${y(now.high[i])}`).join("L") + "L" + both.slice().reverse().map((i) => `${x(i)} ${y(now.low[i])}`).join("L") + "Z" }));
    chart.append(svg("path", { d: path(now.mid), fill: "none", stroke: "#1559a8", "stroke-width": 2.5, "stroke-linejoin": "round" }));
    if (revealed) chart.append(svg("path", { d: path(now.measured), fill: "none", stroke: "#16222c", "stroke-width": 2.5, "stroke-dasharray": "2 5", "stroke-linecap": "round", "stroke-linejoin": "round" }));
    const cursor = svg("line", { y1: T, y2: H - B, stroke: "#4b5d6a", visibility: "hidden" });
    chart.append(cursor);
    view = { now, x, cursor };

    const guess = mean(now.mid), truth = mean(now.measured, 18), limit = limits[pollutant].day;
    const entry = (name, value, unit = "µg/m³") => { const dd = element("dd", value); dd.append(" ", element("small", unit)); return [element("dt", name), dd]; };
    $("numbers").replaceChildren(
      ...entry("Forecast average for the day", guess === null ? "–" : Math.round(guess)),
      ...(revealed ? entry("Measured average", truth === null ? "–" : Math.round(truth), truth === null ? "too many gaps" : "µg/m³") : []),
      ...entry("Daily limit from 2030", limit));
    const hits = both.filter((i) => now.measured[i] !== null);
    const caught = hits.filter((i) => now.measured[i] >= now.low[i] && now.measured[i] <= now.high[i]).length;
    $("judgement").textContent = !revealed ? "The shaded band should contain about 80% of the hours."
      : !hits.length ? "The station has no readings for this day."
      : `The band caught ${caught} of ${hits.length} hours.` + (truth !== null && Math.round(truth) > limit ? " This day was above the 2030 daily limit." : "");
    $("reveal").textContent = revealed ? "Hide what was measured" : "Show what was measured";
    $("reveal").setAttribute("aria-pressed", revealed);
    legend();
  }
  function legend() {
    const line = (stroke, dash) => { const s = svg("svg", { width: 26, height: 12 }); s.append(svg("line", { x1: 2, x2: 24, y1: 6, y2: 6, stroke, "stroke-width": 2.5, "stroke-dasharray": dash || "none", "stroke-linecap": "round" })); return s; };
    const box = svg("svg", { width: 26, height: 12 });
    box.append(svg("rect", { width: 26, height: 12, fill: "#bcd4ee" }));
    const item = (icon, text) => { const li = element("li"); li.append(icon, text); return li; };
    $("chart-key").replaceChildren(item(line("#1559a8"), "Forecast"), item(box, "80% band"), ...(revealed ? [item(line("#16222c", "2 5"), "Measured")] : []));
  }
  async function change(id) {
    station = id;
    const wanted = id;
    try { cache[id] ??= await load(`station-${id}`); } catch { $("judgement").textContent = "This station’s data did not load. Reload the page to try again."; return; }
    if (wanted !== station) return;
    data = cache[id];
    tabs.only(Object.keys(data));
    if (!data[pollutant]) { pollutant = "no2"; tabs.mark(pollutant); }
    draw();
  }
  function dirtiest() {
    let best = 0, high = -1;
    for (let d = 0; d < info.days; d++) { const m = mean(slice(data[pollutant].measured, d), 18); if (m !== null && m > high) [best, high] = [d, m]; }
    return best;
  }
  const move = (d) => { day = Math.max(0, Math.min(info.days - 1, d)); draw(); };
  $("station").onchange = (e) => change(Number(e.target.value));
  $("model").onchange = (e) => { model = e.target.value; draw(); };
  $("day").oninput = (e) => move(Number(e.target.value));
  $("previous").onclick = () => move(day - 1);
  $("next").onclick = () => move(day + 1);
  $("worst").onclick = () => move(dirtiest());
  $("reveal").onclick = () => { revealed = !revealed; draw(); };
  const chart = $("chart"), tip = $("tip");
  chart.onpointermove = (event) => {
    const box = chart.getBoundingClientRect();
    const at = ((event.clientX - box.left) / box.width) * W;
    const hour = Math.max(0, Math.min(23, Math.floor(((at - L) / (W - L - R)) * 24)));
    const { now, x, cursor } = view;
    cursor.setAttribute("x1", x(hour)); cursor.setAttribute("x2", x(hour)); cursor.setAttribute("visibility", "visible");
    const show = (v) => (v === null ? "no reading" : v);
    tip.textContent = `${String(hour).padStart(2, "0")}:00 to ${String(hour + 1).padStart(2, "0")}:00\nForecast ${show(now.mid[hour])} (${show(now.low[hour])} to ${show(now.high[hour])})` + (revealed ? `\nMeasured ${show(now.measured[hour])}` : "");
    tip.hidden = false;
    const left = (x(hour) / W) * box.width;
    tip.style.top = `${box.top - chart.parentElement.getBoundingClientRect().top + 30}px`;
    tip.style.left = `${left > box.width / 2 ? left - tip.offsetWidth - 12 : left + 12}px`;
  };
  chart.onpointerleave = () => { tip.hidden = true; view.cursor.setAttribute("visibility", "hidden"); };
  addEventListener("resize", () => { if (data) draw(); });
  await change(station);
  move(info.days - 1);
}

/* ---------- The scoreboard ---------- */
async function startScores() {
  const scores = await load("scores");
  const nice = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  $("score-intro").textContent = `Every forecaster faced the same ${scores.hours.toLocaleString("en-GB")} station hours, from ${nice(scores.first)} to ${nice(scores.last)}. Shorter bars are better.`;
  function draw(pollutant) {
    const rows = Object.entries(scores.pollutant[pollutant]).sort((a, b) => b[1].error - a[1].error);
    const longest = rows[0][1].error;
    const head = element("thead"), line = element("tr");
    line.append(...["Forecaster", "Typical miss, µg/m³", "", "Hours inside the 80% band"].map((t) => element("th", t)));
    head.append(line);
    const body = element("tbody");
    for (const [name, s] of rows) {
      const row = element("tr", undefined, s.inside === null ? "simple" : ""), bar = element("td", undefined, "bar"), fill = element("span");
      fill.style.width = `${(s.error / longest) * 100}%`;
      bar.append(fill);
      row.append(element("td", MODELS[name]), element("td", s.error.toFixed(1)), bar, element("td", s.inside_adjusted === null ? "gives no band" : `${Math.round(s.inside_adjusted * 100)}%`));
      body.append(row);
    }
    $("scores").replaceChildren(head, body);
  }
  choices($("score-pollutant"), ["no2", "pm10", "pm25"], "no2", draw);
  draw("no2");
  const w = scores.warnings.trees_weather;
  $("score-note").textContent = `Rare bad days are the hard part. There were ${w.bad} station days above a 2030 daily limit. The best guess of the trees with weather flagged ${w.caught} of them. Warning as soon as the top of the band crosses the limit catches ${w.caught_cautious}, but sends ${w.warned_cautious - w.caught_cautious} false alarms.`;
}

for (const [start, box] of [[startMap, "tally"], [startReplay, "judgement"], [startScores, "score-intro"]]) {
  start().catch((error) => { console.error(error); $(box).textContent = "The data did not load. If you opened this file directly, start a small web server instead: python -m http.server -d docs"; });
}
