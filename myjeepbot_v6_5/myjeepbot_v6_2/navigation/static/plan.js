/* global L */
"use strict";

const el = id => document.getElementById(id);
const icon = name => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
const source = document.body.dataset.source;
const query = source === "sample" ? "?demo=1" : "";
const toLatLng = ([lon, lat]) => L.latLng(lat, lon);
const map = L.map("map", {
  minZoom: 14, maxZoom: 20, zoomControl: false, preferCanvas: true,
  maxBounds: [[32.859, -117.26], [32.9, -117.21]],
  zoomAnimation: false, fadeAnimation: false
}).setView([32.8794, -117.238], 16);
map.attributionControl.setPrefix(false);
map.attributionControl.addAttribution(
  '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> · ODbL'
);
L.control.scale({imperial: false}).addTo(map);

const landmarks = L.layerGroup().addTo(map);
const preview = L.layerGroup().addTo(map);
const selection = L.layerGroup().addTo(map);
const current = L.layerGroup().addTo(map);
const search = el("destination");
let data, fix, chosen, plannedStart, routeBounds;
let generation = 0;
let lastContact = 0;

function renderBase() {
  const {layers, nodes} = data;
  const path = {interactive: false, lineCap: "round", lineJoin: "round"};
  for (const [name, fill, border] of [
    ["groves", "#c3dac6", "#b4d0bb"], ["lawns", "#d0e5c0", "#bcd8b2"],
    ["water", "#9ecfe3", "#8abfd1"], ["plazas", "#f7f3e5", "#dfdbce"],
    ["buildings", "#cdd5db", "#b1bec9"]
  ]) {
    const polygons = layers[name].map(ring => [ring.map(toLatLng)]);
    L.polygon(polygons, {...path, fillColor: fill, color: border, weight: 1,
      fillOpacity: 1, fillRule: "nonzero"}).addTo(map);
  }
  const roads = layers.roads.map(line => line.map(toLatLng));
  const street = L.polyline(roads, {...path, color: "#c9d1d2"}).addTo(map);
  const surface = L.polyline(roads, {...path, color: "#f8faf9"}).addTo(map);
  const paths = layers.paths.map(([a, b]) => [toLatLng(nodes[a]), toLatLng(nodes[b])]);
  const walk = L.polyline(paths, {...path, color: "#ffffff", opacity: 0.97}).addTo(map);
  function updateWidths() {
    const scale = Math.max(0.6, 2 ** (map.getZoom() - 16));
    street.setStyle({weight: 4.5 * scale + 1.6});
    surface.setStyle({weight: 4.5 * scale});
    walk.setStyle({weight: 1.4 * scale + 0.45});
  }
  map.on("zoomend", updateWidths);
  updateWidths();
}

function symbol(className, html, size, bottom = false) {
  return L.divIcon({className, html, iconSize: [size, size],
    iconAnchor: [size / 2, bottom ? size : size / 2]});
}

function placeIcon(stop) {
  if (stop.category === "Library") return "book";
  return /walk|plaza/i.test(stop.category) ? "walk" : "building";
}

function showLandmarks() {
  landmarks.clearLayers();
  const labels = [];
  const z = map.getZoom();
  const draw = (p, text, stop) => {
    const point = map.latLngToContainerPoint(p);
    const vehicle = fix?.coordinates && map.latLngToContainerPoint(toLatLng(fix.coordinates));
    if (vehicle && Math.abs(point.x - vehicle.x) < 72 && Math.abs(point.y - vehicle.y) < 58) return;
    if (labels.some(q => Math.abs(point.x - q.x) < 133 && Math.abs(point.y - q.y) < 62)) return;
    labels.push(point);
    const label = document.createElement("b");
    label.textContent = text;
    if (stop) {
      const html = `<span>${icon(placeIcon(stop))}</span>` + label.outerHTML;
      const pin = L.marker(p, {icon: symbol("landmark", html, 27), title: text,
        keyboard: false, zIndexOffset: -500}).addTo(landmarks);
      pin.on("click", () => choose({stop_id: stop.id}, stop.name));
    } else {
      L.marker(p, {icon: symbol("area", label, 1), interactive: false, keyboard: false}).addTo(landmarks);
    }
  };
  for (const stop of data.stops) {
    if (stop.id === chosen?.stop_id) continue;
    draw(toLatLng(stop.label), stop.name, stop);
  }
  if (z >= 16 && z <= 18) {
    for (const [text, lat, lon] of [
      ["Muir College", 32.8783, -117.2421], ["Sixth College", 32.8814, -117.2421],
      ["Warren College", 32.8836, -117.2334], ["Revelle College", 32.8740, -117.2418],
      ["Marshall College", 32.8836, -117.2407], ["Medical School", 32.8747, -117.2356]
    ]) draw(L.latLng(lat, lon), text);
  }
}

function showPlaces() {
  const match = chosen ? "" : search.value.trim().toLowerCase();
  const stops = data.stops.filter(s => (s.name + " " + s.category).toLowerCase().includes(match));
  el("places-title").textContent = match ? "Search results" : chosen ? "Other destinations" : "Choose a destination";
  const list = el("places");
  list.replaceChildren();
  for (const stop of stops) {
    if (stop.id === chosen?.stop_id) continue;
    const key = placeIcon(stop);
    const button = document.createElement("button");
    button.className = "place";
    button.setAttribute("aria-label", stop.name);
    button.innerHTML = `<span class="icon ${key}">${icon(key)}</span><span><b></b><small></small></span>${icon("right")}`;
    button.querySelector("b").textContent = stop.name;
    button.querySelector("small").textContent = stop.category;
    button.onclick = () => choose({stop_id: stop.id}, stop.name);
    list.append(button);
  }
  el("count").textContent = list.childElementCount;
  if (!list.childElementCount) {
    const hint = document.createElement("p");
    hint.textContent = "No matching places. Try a different name or tap a path.";
    list.append(hint);
  }
}

function summarize(title, detail, issue = false, retry = false) {
  el("summary").hidden = !title;
  el("summary").classList.toggle("issue", issue);
  el("result").textContent = title;
  el("detail").textContent = detail;
  el("replan").hidden = !retry;
}

function clearPreview() {
  ++generation;
  preview.clearLayers();
  plannedStart = null;
  routeBounds = null;
  summarize("", "");
}

function clearSelection() {
  clearPreview();
  selection.clearLayers();
  chosen = null;
  el("clear").hidden = !search.value;
  showLandmarks();
  showPlaces();
  el("hint").textContent = "Tap a path to drop a destination pin";
}

const failures = {
  no_route: "No connected path for this selection. Try another stop or check the crossing filter.",
  ambiguous_start: "The Jeep could be on either of two paths. Check the start position.",
  off_network: "The start or destination is too far from a mapped campus path.",
  position_unavailable: "A fresh RTK fixed position is needed.",
  position_changed: "The Jeep moved. Replan from its current position.",
  stale_data: "The path map changed. Reload the dashboard.",
  invalid_destination: "Choose a campus destination or tap a path."
};

function fitRoute() {
  const bounds = routeBounds || L.latLngBounds(data.boundary.map(toLatLng));
  map.fitBounds(bounds, {paddingTopLeft: [44, 54], paddingBottomRight: [64, 85],
    maxZoom: routeBounds ? 18 : 16, animate: false});
}

function drawRoute(route) {
  plannedStart = toLatLng(route.start);
  const arrived = route.status === "already_there";
  const points = arrived ? [toLatLng(route.geometry.coordinates)] : route.geometry.coordinates.map(toLatLng);
  const end = points[points.length - 1];
  routeBounds = L.latLngBounds([...points, plannedStart]);
  if (!arrived) {
    const style = {interactive: false, lineCap: "round", lineJoin: "round"};
    L.polyline(points, {...style, color: "white", weight: 10}).addTo(preview);
    L.polyline(points, {...style, color: "#2058d9", weight: 5.5}).addTo(preview);
    for (const p of route.crossings) {
      L.circleMarker(toLatLng(p), {color: "#714406", weight: 1.5, fillColor: "#ffcf61",
        fillOpacity: 1, radius: 5}).bindTooltip("Check this crossing").addTo(preview);
    }
  }
  markDestination(end);
  if (chosen.pin && route.stop_offset_m > 1) {
    const requested = toLatLng(chosen.pin);
    routeBounds.extend(requested);
    L.circleMarker(requested, {radius: 5, color: "#875712", fillColor: "white",
      fillOpacity: 1}).bindTooltip("Requested point").addTo(preview);
  }
  const length = route.distance_m;
  const distance = length >= 1000 ? (length / 1000).toFixed(2) + " km" : Math.round(length) + " m";
  const count = route.crossings?.length || 0;
  const details = [arrived ? "Same point on the path" : `${count} mapped crossing${count === 1 ? "" : "s"}`];
  if (route.start_offset_m > 1) details.push(`Start is ${route.start_offset_m} m from path`);
  if (route.stop_offset_m > 1) details.push(`Ends ${route.stop_offset_m} m from pin`);
  summarize(arrived ? "Same path position" : distance, details.join(" · "));
  el("hint").textContent = count ? "Check highlighted crossings · Preview only" : "Unverified path · Preview only";
  fitRoute();
}

async function plan() {
  clearPreview();
  if (!chosen) return;
  if (!fix?.ready) {
    summarize("Waiting for GPS", fix?.issue || failures.position_unavailable, true, true);
    return;
  }
  const ticket = generation;
  plannedStart = toLatLng(fix.coordinates);
  summarize("Finding a path…", "");
  try {
    const response = await fetch("/api/nav/preview" + query, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...chosen, revision: data.revision, avoid_crossings: el("avoid").checked}),
      signal: AbortSignal.timeout(8000)
    });
    const route = await response.json();
    if (ticket !== generation) return;
    if (!response.ok || !route.geometry || route.source !== source) {
      plannedStart = null;
      summarize("No preview", failures[route.status] || "Try another destination.", true, true);
      el("hint").textContent = "Route unavailable";
      return;
    }
    drawRoute(route);
  } catch {
    if (ticket !== generation) return;
    clearPreview();
    summarize("Connection lost", "Check the dashboard connection.", true, true);
  }
}

function markDestination(point) {
  selection.clearLayers();
  const label = document.createElement("span");
  label.textContent = search.value;
  L.marker(point, {title: "Selected destination", icon: symbol("marker goal",
    `<span>${icon("pin")}</span>`, 33, true)})
    .bindTooltip(label, {permanent: true, direction: "top", offset: [0, -35]})
    .addTo(selection);
}

function choose(destination, label) {
  chosen = destination;
  search.value = label;
  search.blur();
  const stop = data.stops.find(s => s.id === destination.stop_id);
  const point = toLatLng(stop ? data.nodes[stop.node] : destination.pin);
  markDestination(point);
  if (!map.getBounds().contains(point)) map.panTo(point, {animate: false});
  el("clear").hidden = false;
  document.querySelector("aside").scrollTop = 0;
  showPlaces();
  showLandmarks();
  plan();
}

function movedFromStart(point) {
  const [east, north] = data.metres_per_degree;
  return Math.hypot((point.lng - plannedStart.lng) * east,
    (point.lat - plannedStart.lat) * north) > data.max_start_movement_m;
}

function showPosition(next) {
  const first = !fix?.coordinates;
  fix = next;
  current.clearLayers();
  el("fix").textContent = source === "sample" ? "Ridge Walk" : next.fix;
  document.querySelector(".position").classList.toggle("ready", next.ready);
  el("locate").disabled = !next.coordinates;
  const p = next.coordinates && toLatLng(next.coordinates);
  if (p) {
    const marker = L.marker(p, {icon: symbol("marker", `<span>${icon("jeep")}</span>`, 37),
      title: source === "sample" ? "Sample start" : "Jeep position",
      zIndexOffset: 1000, keyboard: false, interactive: false});
    marker.addTo(current);
    if (first && source === "live") map.setView(p, 17);
    if (first) showLandmarks();
    const stats = [next.protocol, next.age != null && next.age + " s", next.satellites && next.satellites + " sats",
      next.error_m != null && "σ " + next.error_m.toFixed(2) + " m",
      next.correction_age != null && "Corrections " + next.correction_age.toFixed(1) + " s",
      next.issue];
    el("telemetry").textContent = `${p.lat.toFixed(6)}, ${p.lng.toFixed(6)}\n${stats.filter(Boolean).join(" · ")}`;
  } else {
    el("telemetry").textContent = next.issue || "";
    if (!first) showLandmarks();
  }
  if (plannedStart && (!next.ready || !p || movedFromStart(p))) {
    clearPreview();
    summarize("Preview cleared", next.issue || (next.ready ? failures.position_changed : failures.position_unavailable), true, true);
    el("hint").textContent = "Check the start position";
  }
}

async function refresh() {
  try {
    const response = await fetch("/api/nav/position" + query, {signal: AbortSignal.timeout(2500)});
    const next = await response.json();
    if (!response.ok || next.source !== source) throw new Error();
    lastContact = Date.now();
    showPosition(next);
  } catch {
    showPosition({fix: "Connection lost", ready: false});
  }
  if (source === "live") setTimeout(refresh, 750);
}

async function boot() {
  const response = await fetch("/api/nav/catalog");
  if (!response.ok) throw new Error();
  data = await response.json();
  renderBase();
  clearSelection();
  map.on("zoomend", showLandmarks);
  map.on("click", e => choose({pin: [e.latlng.lng, e.latlng.lat]}, "Dropped pin"));
  el("fit").onclick = fitRoute;
  el("plus").onclick = () => map.zoomIn(1, {animate: false});
  el("minus").onclick = () => map.zoomOut(1, {animate: false});
  el("locate").onclick = () => map.setView(toLatLng(fix.coordinates), 18, {animate: false});
  el("replan").onclick = plan;
  el("avoid").onchange = plan;
  el("clear").onclick = () => {
    search.value = "";
    clearSelection();
    search.focus();
  };
  search.oninput = clearSelection;
  search.onfocus = () => search.select();
  search.onkeydown = event => {
    if (event.key === "Enter") el("places").querySelector("button")?.click();
    if (event.key === "Escape") el("clear").click();
  };
  await refresh();
  if (source === "sample" && !chosen && !search.value) {
    const example = data.stops[0];
    if (example) choose({stop_id: example.id}, example.name);
  }
  if (source === "live") {
    setInterval(() => {
      if (fix?.coordinates && Date.now() - lastContact + fix.age * 1000 > data.max_fix_age_s * 1000) {
        showPosition({fix: "Stale GPS", ready: false});
      }
    }, 250);
  }
}

boot().catch(() => {
  el("hint").textContent = "Map unavailable. Reload to try again.";
});
