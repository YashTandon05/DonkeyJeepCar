/* global L */
"use strict";

const el = id => document.getElementById(id);
const icon = name => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
const source = document.body.dataset.source;
const query = source === "sample" ? "?demo=1" : "";
const toLatLng = ([lon, lat]) => L.latLng(lat, lon);
const campusView = L.latLngBounds([[32.859, -117.26], [32.9, -117.21]]);
const panel = document.querySelector("aside");
const map = L.map("map", {
  minZoom: 14, maxZoom: 20, zoomSnap: .25, zoomControl: false, preferCanvas: true,
  // Leave panning room for the panel when framing long routes at low zoom.
  maxBounds: campusView.pad(.55),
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
let routePoints = [];
let destinationName = "";
let activeOption = -1;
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

function panelInset() {
  return getComputedStyle(panel).position === "absolute" ? panel.getBoundingClientRect().right : 0;
}

function placeStopLabel(end) {
  const label = el("map").querySelector(".stop-label");
  if (!label) return;
  const tools = document.querySelector(".tools").getBoundingClientRect();
  const top = el("map").getBoundingClientRect().top;
  const left = panelInset() + 8;
  const right = end.y < tools.bottom - top + label.offsetHeight + 48 ? tools.left - 8 : map.getSize().x - 8;
  const half = label.offsetWidth / 2;
  const center = Math.max(left + half, Math.min(end.x, right - half));
  label.style.setProperty("--shift", Math.round(center - end.x) + "px");
  const fits = Math.abs(center - end.x) < half - 5 && end.y >= label.offsetHeight + 43;
  label.style.visibility = fits ? "visible" : "hidden";
}

function showLandmarks() {
  landmarks.clearLayers();
  const labels = [];
  const z = map.getZoom();
  const size = map.getSize();
  const vehicle = fix?.coordinates && map.latLngToContainerPoint(toLatLng(fix.coordinates));
  const goal = selection.getLayers()[0];
  const end = goal && map.latLngToContainerPoint(goal.getLatLng());
  if (end) placeStopLabel(end);
  const line = routePoints.map(p => map.latLngToContainerPoint(p));
  const panelRect = panel.getBoundingClientRect();
  const top = el("map").getBoundingClientRect().top;
  const draw = (p, text, stop) => {
    const point = map.latLngToContainerPoint(p);
    if (point.x < 14 || point.y < 14 || point.x > size.x - 14) return;
    if (point.x < panelRect.right + 65 && point.y + top < panelRect.bottom + 15 && point.y + top > panelRect.top - 55) return;
    if (line.some(q => Math.abs(q.x - point.x) < 56 && q.y > point.y - 16 && q.y < point.y + 53)) return;
    if (point.x > size.x - 124 && point.y < 235) return;
    if (point.y > size.y - 76) return;
    const halfLabel = Math.min(65, text.length * 3.5 + 6);
    if (point.x < halfLabel || point.x > size.x - halfLabel) return;
    if (vehicle && Math.abs(point.x - vehicle.x) < 72 && Math.abs(point.y - vehicle.y) < 58) return;
    if (end && Math.abs(point.x - end.x) < 125 && point.y > end.y - 130 && point.y < end.y + 25) return;
    if (labels.some(q => Math.abs(point.x - q.x) < 135 && Math.abs(point.y - q.y) < 68)) return;
    if (!stop && (point.x < 72 || point.x > size.x - 72)) return;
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
    if (stop.id !== chosen?.stop_id) draw(toLatLng(stop.label), stop.name, stop);
  }
  if (z >= 16 && z <= 18) {
    for (const [text, lat, lon] of [
      ["Muir College", 32.8783, -117.2421], ["Sixth College", 32.8814, -117.2421],
      ["Warren College", 32.8836, -117.2334], ["Revelle College", 32.8740, -117.2418],
      ["Marshall College", 32.8836, -117.2407], ["Medical School", 32.8747, -117.2356]
    ]) draw(L.latLng(lat, lon), text);
  }
}

const results = el("results");
const list = el("places");
const change = el("change");
const avoid = el("avoid");
const options = el("options");

function showPlaces() {
  const term = search.value.trim().toLowerCase();
  const match = term === destinationName.toLowerCase() ? "" : term;
  const stops = data.stops.filter(s => (s.name + " " + s.category).toLowerCase().includes(match));
  const exact = stops.findIndex(s => s.name.toLowerCase() === match);
  if (exact > 0) stops.unshift(stops.splice(exact, 1)[0]);
  list.replaceChildren();
  list.scrollTop = 0;
  activeOption = -1;
  search.removeAttribute("aria-activedescendant");
  for (const stop of stops) {
    const item = document.createElement("div");
    item.className = "place";
    item.id = "place-" + stop.id;
    item.setAttribute("role", "option");
    item.setAttribute("aria-label", stop.name);
    item.setAttribute("aria-selected", "false");
    item.innerHTML = icon(placeIcon(stop)) + "<span></span><small></small>";
    item.querySelector("span").textContent = stop.name;
    item.querySelector("small").textContent = stop.category;
    item.onmousedown = event => event.preventDefault();
    item.onclick = () => choose({stop_id: stop.id}, stop.name);
    list.append(item);
  }
  el("empty").hidden = !!stops.length;
  el("search-status").textContent = stops.length
    ? `${stops.length} destination${stops.length === 1 ? "" : "s"}` : "No destinations found.";
}

function setOptions(open) {
  options.setAttribute("aria-expanded", String(open));
  el("preferences").hidden = !open;
}

function displaySelection(editing = false) {
  const selected = !!chosen && !editing;
  change.hidden = !selected;
  search.hidden = selected;
  results.hidden = !editing;
  el("route").hidden = !selected;
  search.setAttribute("aria-expanded", String(editing));
  const clear = el("clear");
  clear.hidden = !editing && !chosen;
  clear.title = editing ? "Cancel search" : "Clear route";
  clear.setAttribute("aria-label", clear.title);
}

// Keep the committed route while a replacement destination is being typed.
function edit() {
  el("pin-tip").hidden = true;
  setOptions(false);
  displaySelection(true);
  showPlaces();
  if (document.activeElement !== search) search.focus({preventScroll: true});
  search.select();
}

function cancelSearch(focus = false) {
  search.value = destinationName;
  search.removeAttribute("aria-activedescendant");
  el("search-status").textContent = "";
  displaySelection();
  if (focus && chosen) change.focus({preventScroll: true});
  else if (!chosen) search.blur();
}

function searchKey(event) {
  if (event.isComposing) return;
  const items = list.children;
  if (event.key === "Escape") {
    event.preventDefault();
    cancelSearch(true);
  } else if (event.key === "Enter") {
    event.preventDefault();
    if (activeOption >= 0) items[activeOption].click();
    else if (chosen && search.value === destinationName) cancelSearch(true);
    else if (items.length === 1 || items[0]?.getAttribute("aria-label").toLowerCase() === search.value.trim().toLowerCase()) {
      items[0].click();
    }
  } else if (items.length && ["ArrowDown", "ArrowUp"].includes(event.key)) {
    event.preventDefault();
    items[activeOption]?.setAttribute("aria-selected", "false");
    if (event.key === "ArrowDown") activeOption = (activeOption + 1) % items.length;
    else activeOption = activeOption <= 0 ? items.length - 1 : activeOption - 1;
    const item = items[activeOption];
    item.setAttribute("aria-selected", "true");
    search.setAttribute("aria-activedescendant", item.id);
    item.scrollIntoView({block: "nearest"});
  }
}

function summarize(title, detail = "", action = "", issue = false) {
  const summary = el("summary");
  summary.classList.add("message");
  summary.classList.toggle("issue", issue);
  el("result").textContent = title;
  el("detail").hidden = !detail;
  el("detail").textContent = detail;
  el("replan").onclick = plan;
  el("replan").hidden = !action;
  el("replan").textContent = action;
  el("crossings").hidden = true;
}

function clearPreview() {
  ++generation;
  preview.clearLayers();
  plannedStart = null;
  routeBounds = null;
  routePoints = [];
  el("crossings").onclick = null;
  summarize("");
}

function clearSelection() {
  clearPreview();
  selection.clearLayers();
  chosen = null;
  destinationName = "";
  change.textContent = "";
  setOptions(false);
  cancelSearch();
  showLandmarks();
}

const failures = {
  no_route: "Try a different destination or drop a pin on another path.",
  ambiguous_start: "The Jeep could be on either of two paths. Check its position.",
  off_network: "Choose a start and destination near campus paths.",
  position_unavailable: "A fresh RTK fixed position is needed.",
  position_changed: "The Jeep moved. Replan from its current position.",
  stale_data: "The path map changed. Reload the dashboard.",
  invalid_destination: "Choose a campus destination or tap a path."
};

// Reserve room for the floating panel and map controls when framing a route.
function frame(bounds, maxZoom) {
  const inset = panelInset();
  const size = map.getSize();
  const margin = Math.min(70, (size.x - inset) * .14);
  map.fitBounds(bounds, {
    paddingTopLeft: [inset + margin, Math.min(96, size.y * .38)],
    paddingBottomRight: [margin + 54, Math.min(60, size.y * .18)],
    maxZoom, animate: false
  });
}

function fitRoute() {
  if (routeBounds) frame(routeBounds, 18);
  else frame(L.latLngBounds(data.boundary.map(toLatLng)), 16);
}

function centerOn(point, zoom) {
  frame(L.latLngBounds(point, point), zoom);
}

function markDestination(point) {
  selection.clearLayers();
  const label = document.createElement("span");
  label.textContent = destinationName;
  L.marker(point, {title: "Selected destination", icon: symbol("marker goal",
    `<span>${icon("pin")}</span>`, 33, true)})
    .bindTooltip(label, {permanent: true, direction: "top", offset: [0, -35], className: "stop-label"})
    .addTo(selection);
  L.DomEvent.disableClickPropagation(label.parentElement);
}

function showCrossings(points) {
  const marks = points.map(p => L.circleMarker(p, {
    color: "#714406", weight: 1.5, fillColor: "#ffcf61", fillOpacity: 1, radius: 5
  }).bindTooltip("Road crossing").addTo(preview));
  const count = el("crossings");
  count.textContent = `${marks.length} road crossing${marks.length === 1 ? "" : "s"}`;
  count.hidden = false;
  count.disabled = !marks.length;
  count.title = marks.length ? "Show road crossings on the map" : "";
  let index = 0;
  count.onclick = () => {
    const mark = marks[index];
    mark.setTooltipContent(`Road crossing ${index + 1} of ${marks.length}`);
    centerOn(mark.getLatLng(), 18);
    mark.openTooltip();
    index = (index + 1) % marks.length;
  };
}

function drawRoute(route) {
  plannedStart = toLatLng(route.start);
  const arrived = route.status === "already_there";
  const points = arrived ? [toLatLng(route.geometry.coordinates)] : route.geometry.coordinates.map(toLatLng);
  routeBounds = L.latLngBounds([...points, plannedStart]);
  routePoints = points;
  if (arrived) {
    selection.clearLayers();
  } else {
    const style = {interactive: false, lineCap: "round", lineJoin: "round"};
    L.polyline(points, {...style, color: "white", weight: 10}).addTo(preview);
    L.polyline(points, {...style, color: "#2058d9", weight: 5.5}).addTo(preview);
    markDestination(points[points.length - 1]);
  }
  if (chosen.pin && route.stop_offset_m > 1) {
    const requested = toLatLng(chosen.pin);
    routeBounds.extend(requested);
    L.circleMarker(requested, {radius: 5, color: "#875712", fillColor: "white",
      fillOpacity: 1}).bindTooltip("Requested point").addTo(preview);
  }
  const length = route.distance_m;
  const distance = length >= 1000 ? (length / 1000).toFixed(2) + " km" : Math.round(length) + " m";
  const details = [];
  if (route.start_offset_m > 1) details.push(`Start is ${route.start_offset_m} m from path`);
  if (route.stop_offset_m > 1) details.push(`Ends ${route.stop_offset_m} m from pin`);
  summarize(arrived ? "Start and destination coincide" : distance, details.join(" · "));
  if (!arrived) {
    el("summary").classList.remove("message");
    showCrossings(route.crossings.map(toLatLng));
  }
  fitRoute();
  showLandmarks();
}

async function plan() {
  clearPreview();
  if (!chosen) return;
  if (source === "offline") {
    summarize("GPS unavailable", "Connect the Jeep’s receiver or use Ridge Walk as the start.", "", true);
    return;
  }
  if (!fix?.ready) {
    summarize("Waiting for GPS", fix?.issue || failures.position_unavailable, "", true);
    return;
  }
  const ticket = generation;
  plannedStart = toLatLng(fix.coordinates);
  summarize("Finding a route…");
  try {
    const response = await fetch("/api/nav/preview" + query, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...chosen, revision: data.revision, avoid_crossings: avoid.checked}),
      signal: AbortSignal.timeout(8000)
    });
    const route = await response.json();
    if (ticket !== generation) return;
    if (!response.ok || !route.geometry || route.source !== source) {
      plannedStart = null;
      if (route.status === "no_route" && avoid.checked) {
        summarize("No route found", "No connected path avoids road crossings.", "Allow road crossings", true);
        el("replan").onclick = () => {
          avoid.checked = false;
          updateFilter();
          plan();
        };
      } else if (route.status === "stale_data") {
        summarize("Map updated", failures.stale_data, "Reload map", true);
        el("replan").onclick = () => location.reload();
      } else {
        summarize("No route found", failures[route.status] || "Try another destination.", "Replan", true);
      }
      return;
    }
    drawRoute(route);
  } catch {
    if (ticket !== generation) return;
    clearPreview();
    summarize("Connection lost", "Check the dashboard connection.", "Replan", true);
  }
}

function choose(destination, label) {
  el("pin-tip").hidden = true;
  const editing = !results.hidden;
  chosen = destination;
  destinationName = label;
  change.textContent = label;
  change.setAttribute("aria-label", "Change destination, " + label);
  setOptions(false);
  cancelSearch(editing);
  const stop = data.stops.find(s => s.id === destination.stop_id);
  const point = toLatLng(stop ? data.nodes[stop.node] : destination.pin);
  markDestination(point);
  if (!fix?.ready || !map.getBounds().contains(point)) centerOn(point, map.getZoom());
  showLandmarks();
  plan();
}

function updateFilter() {
  options.classList.toggle("active", avoid.checked);
  options.title = avoid.checked ? "Route options, avoiding road crossings" : "Route options";
  options.setAttribute("aria-label", options.title);
  setOptions(false);
}

function movedFromStart(point) {
  const [east, north] = data.metres_per_degree;
  return Math.hypot((point.lng - plannedStart.lng) * east,
    (point.lat - plannedStart.lat) * north) > data.max_start_movement_m;
}

function showPosition(next) {
  const first = !fix?.coordinates;
  const regained = !fix?.ready && next.ready;
  fix = next;
  current.clearLayers();
  const status = next.issue && next.coordinates ? "GPS degraded" : next.fix;
  el("fix").textContent = source === "live" ? status : "GPS offline";
  el("receiver").classList.toggle("ready", source === "live" && next.ready);
  el("locate").disabled = !next.coordinates;
  const p = next.coordinates && toLatLng(next.coordinates);
  if (p) {
    const marker = L.marker(p, {icon: symbol("marker", `<span>${icon("jeep")}</span>`, 37),
      title: source === "sample" ? "Ridge Walk start" : "Jeep position",
      zIndexOffset: 1000, keyboard: false, interactive: false});
    marker.addTo(current);
    if (first && source === "live") centerOn(p, 17);
    if (first) showLandmarks();
    const stats = [next.protocol, next.age != null && next.age + " s", next.satellites && next.satellites + " satellites",
      next.error_m != null && "σ " + next.error_m.toFixed(2) + " m",
      next.correction_age != null && "Corrections " + next.correction_age.toFixed(1) + " s",
      next.issue];
    const prefix = source === "sample" ? "Fixed start at Ridge Walk" : "Jeep position";
    el("telemetry").textContent = `${prefix}\n${p.lat.toFixed(6)}, ${p.lng.toFixed(6)}\n${stats.filter(Boolean).join(" · ")}`;
  } else {
    el("telemetry").textContent = next.issue || (source === "offline"
      ? "No GPS receiver is connected. Use Ridge Walk to plan from a fixed location."
      : "Waiting for a current position from the Jeep’s GPS receiver.");
    if (!first) showLandmarks();
  }
  if (plannedStart && (!next.ready || !p || movedFromStart(p))) {
    clearPreview();
    summarize("Route cleared", next.issue || (next.ready ? failures.position_changed : failures.position_unavailable),
      next.ready ? "Replan" : "", true);
  } else if (regained && chosen && !plannedStart) {
    summarize("GPS ready", "Replan from the Jeep’s current position.", "Replan");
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

// Only the destination and preference follow a change of start. The server supplies the origin.
function switchStart(event) {
  const url = new URL(event.currentTarget.href);
  const params = new URLSearchParams();
  if (chosen?.stop_id) params.set("stop", chosen.stop_id);
  if (chosen?.pin) params.set("pin", chosen.pin.join(","));
  if (avoid.checked) params.set("avoid", "1");
  url.hash = params.toString();
  event.currentTarget.href = url.href;
}

function restoreDestination() {
  const params = new URLSearchParams(location.hash.slice(1));
  if (params.size) history.replaceState(null, "", location.pathname + location.search);
  avoid.checked = params.get("avoid") === "1";
  updateFilter();
  const stop = data.stops.find(s => s.id === params.get("stop"));
  const pin = params.get("pin")?.split(",").map(Number);
  if (stop) choose({stop_id: stop.id}, stop.name);
  else if (pin?.length === 2 && pin.every(Number.isFinite) && campusView.contains(toLatLng(pin))) {
    choose({pin}, "Dropped pin");
  } else if (source === "sample" && data.stops.length) {
    const example = data.stops[0];
    choose({stop_id: example.id}, example.name);
  }
}

function bindSearch() {
  change.onclick = edit;
  search.onfocus = () => { if (results.hidden) edit(); };
  search.oninput = showPlaces;
  search.onkeydown = searchKey;
  el("clear").onclick = () => {
    if (!results.hidden) cancelSearch(true);
    else {
      clearSelection();
      search.focus({preventScroll: true});
    }
  };
  // Closing search resizes the map on phones. Resolve the tap on the original map first.
  document.addEventListener("click", event => {
    if (!el("receiver").contains(event.target)) el("receiver").open = false;
    if (!panel.contains(event.target)) {
      if (!results.hidden) cancelSearch();
      setOptions(false);
    }
  });
  document.addEventListener("focusin", event => {
    if (el("map").contains(event.target)) return;
    if (!results.hidden && !panel.contains(event.target)) cancelSearch();
  });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    el("pin-tip").hidden = true;
    el("reticle").hidden = true;
    if (!results.hidden) cancelSearch(true);
    if (el("receiver").open) {
      el("receiver").open = false;
      document.querySelector("summary").focus();
    }
    if (!el("preferences").hidden) {
      setOptions(false);
      options.focus();
    }
  });
}

function showPinTipOnce() {
  const key = "jeepbot.pinTipSeen";
  try {
    if (localStorage.getItem(key)) return;
    localStorage.setItem(key, "1");
  } catch {
    // Storage may be disabled. The tip still dismisses for this page.
  }
  const tip = el("pin-tip");
  tip.hidden = false;
  el("dismiss-pin-tip").onclick = () => {
    tip.hidden = true;
    el("map").focus({preventScroll: true});
  };
}

function bindMap() {
  const drop = p => choose({pin: [p.lng, p.lat]}, "Dropped pin");
  map.on("moveend", showLandmarks);
  map.on("click", e => drop(e.latlng));
  const hideTarget = () => { el("reticle").hidden = true; };
  el("map").addEventListener("pointerdown", hideTarget);
  el("map").addEventListener("blur", hideTarget);
  el("map").addEventListener("keydown", e => {
    if (e.target !== el("map")) return;
    if (e.key.startsWith("Arrow")) el("reticle").hidden = false;
    if (e.key === "Enter") {
      drop(map.getCenter());
      change.focus({preventScroll: true});
    }
  });
  el("fit").onclick = fitRoute;
  el("plus").onclick = () => map.zoomIn(1, {animate: false});
  el("minus").onclick = () => map.zoomOut(1, {animate: false});
  el("locate").onclick = () => centerOn(toLatLng(fix.coordinates), 18);
  if (source === "sample") {
    el("locate").title = "Center on Ridge Walk";
    el("locate").setAttribute("aria-label", el("locate").title);
  }
  for (const name of ["fit", "plus", "minus"]) el(name).disabled = false;
  new ResizeObserver(() => {
    map.invalidateSize({animate: false});
    if (routeBounds && results.hidden) fitRoute();
    showLandmarks();
  }).observe(el("map"));
}

async function boot() {
  const response = await fetch("/api/nav/catalog", {signal: AbortSignal.timeout(12000)});
  if (!response.ok) throw new Error();
  data = await response.json();
  renderBase();
  bindMap();
  bindSearch();
  options.onclick = () => setOptions(el("preferences").hidden);
  avoid.onchange = () => {
    updateFilter();
    options.focus({preventScroll: true});
    plan();
  };
  if (el("switch")) el("switch").onclick = switchStart;
  await refresh();
  el("loading").hidden = true;
  search.disabled = false;
  restoreDestination();
  showPinTipOnce();
  if (source === "live") {
    setInterval(() => {
      if (fix?.coordinates && Date.now() - lastContact + fix.age * 1000 > data.max_fix_age_s * 1000) {
        showPosition({fix: "Stale GPS", ready: false});
      }
    }, 250);
  }
}

boot().catch(() => {
  el("loading").textContent = "Campus map unavailable. Check the connection and reload.";
  el("fix").textContent = "Unavailable";
  el("telemetry").textContent = "Waiting for the campus map.";
  el("retry").hidden = false;
  el("retry").onclick = () => location.reload();
});
