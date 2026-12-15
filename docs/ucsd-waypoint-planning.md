# UC San Diego interior path planning for JeepBot

For the first milestone, see the [dashboard guide](dashboard.md). The implemented planner uses a direct Overpass import and shows unverified candidate paths. This design also covers future field review, vehicle access and route following.

**Scope.** Map the outdoor pedestrian network inside the La Jolla campus, including Ridge Walk, Library Walk, plazas, ramps and the smaller paths connecting them. Start each preview at the Jeep’s **current Point One RTK GNSS position**. The operator selects the destination and sees the live start. Exclude travel along regular roads, including service roads. Treat a crossing as a separate movement that needs review.

**Recommendation.** Add a **Plan route** page to the Flask dashboard. Use Leaflet and local OpenStreetMap (OSM) layers to show the campus. Build a candidate path network on a workstation with OSMnx, then search a versioned graph on the Jeep with NetworkX. Include all interior paths in the survey view. Offer Jeep routes only over paths, crossings and turns confirmed for this vehicle. Keep previews separate from drive modes.

## 1. What the operator does

1. **Check the live start.** Center the map on the Jeep and show its position, uncertainty, fix type and age. Show the matched path and departure direction separately. If the position cannot be used, keep destination search available and explain what is missing. Never substitute the browser’s location, a manual pin or an old fix.
2. **Choose a destination.** Search names and aliases, select a marker or tap a point. Show named access points along a long path. A search for “Ridge Walk” should prompt for a particular point along it. Disambiguate similarly named places.
3. **Confirm the stopping point.** Keep the requested pin visible. Show the nearest reviewed stop serving that place on the same level and side, its approach and the gap to the pin. On a surveyed stretch where stopping is allowed, project a free pin onto it within a field-tested tolerance and split that edge for this request. Never route across a lawn or into a building to reach the literal pin.
4. **Preview.** Show the route, length, endpoint and review status. Distinguish “Waiting for RTK”, “Two possible start paths”, “No verified stop here” and “No verified route”. Explain a blocking closure or crossing when known. Clear invalid previews. Alternative stops require a new selection.

### What is actually mapped on Ridge Walk and Library Walk

I queried [named OSM ways on both walks](https://ovp.dresel.systems/api-na/interpreter?data=%5Bout%3Ajson%5D%5Btimeout%3A25%5D%3Bway%5B%22highway%22%5D%5B%22name%22~%22%5E%28Ridge+%3FWalk%7CLibrary+%3FWalk%29%28+.%2A%29%3F%24%22%2Ci%5D%2832.866%2C-117.252%2C32.898%2C-117.221%29%3Bout+tags%3B) on 14 December 2026. A way is one mapped piece of a path. These counts exclude unnamed connectors and give no assurance of vehicle access.

| Corridor | Finding | Routing consequence |
| --- | --- | --- |
| Ridge Walk | 21 ways. 13 are tagged `highway=pedestrian` and 8 are `cycleway`. Of the latter, 6 explicitly allow walking via `foot=yes` or `designated` and 2 say `foot=no`. | Include shared stretches for review. Keep parallel pedestrian and cycle lanes distinct. Never infer access from the name. |
| Library Walk | 3 pedestrian ways, including a [signalized crossing](https://www.openstreetmap.org/way/29043380). Two carry [estimated width](https://wiki.openstreetmap.org/wiki/Key:est_width) only. | Review the crossing separately and survey clear space during events. Never infer a road connection from a crossing node. |

None of these 24 ways had `width`, `maxwidth` or `maxwidth:physical`. The [Overpass extract](https://ovp.dresel.systems/) reported a base time of `2026-12-13T21:20:59Z`. [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright). The linked query returns current tags.

### UCSD search, access and closures

- **Search.** A [UCSD building-point query for “Geisel”](https://admin-enterprise-gis.ucsd.edu/server/rest/services/BaseData/Campus_Map_Vector/MapServer/26/query?where=UPPER%28FacilityLongName%29+LIKE+%27%25GEISEL%25%27&outFields=FacilityLongName%2CBuildingAliases&returnGeometry=true&outSR=4326&f=geojson) returned Geisel Library and Audrey Geisel University House. The [building layer](https://admin-enterprise-gis.ucsd.edu/server/rest/services/BaseData/Campus_Map_Vector/MapServer/26) exposes names, aliases, addresses and points. The [campus POI locator](https://admin-enterprise-gis.ucsd.edu/server/rest/services/Wayfinding/POI_Locator/GeocodeServer) advertises suggestions and geocoding, but [suggesting “Geisel”](https://admin-enterprise-gis.ucsd.edu/server/rest/services/Wayfinding/POI_Locator/GeocodeServer/suggest?text=Geisel&maxSuggestions=5&f=json) and [looking up “Geisel Library”](https://admin-enterprise-gis.ucsd.edu/server/rest/services/Wayfinding/POI_Locator/GeocodeServer/findAddressCandidates?SingleLine=Geisel+Library&outSR=4326&maxLocations=3&f=json) both returned empty lists in this check. Use team-authored aliases first. If UCSD permits integration, test the [ArcGIS layer query](https://developers.arcgis.com/rest/services-reference/enterprise/query-map-service-layer/) with `outSR=4326` and `f=geojson` against a list of known destinations.
- **Wayfinding.** Link to the [official campus map](https://campusmap.ucsd.edu/) using the [address UCSD recommends](https://facilityservices.ucsd.edu/resources/maps.html). The [campus route service](https://admin-enterprise-gis.ucsd.edu/server/rest/services/Wayfinding/Campus_Wayfinding_Network/NAServer/Route?f=pjson) lists only **Walking** and **ADA** in `supportedTravelModes`. UCSD’s [250+ QR waypoints](https://transportation.ucsd.edu/campus/waypoints.html) help people orient themselves. None of these identifies an approved Jeep approach to Geisel.
- **Access.** [Library Walk](https://universitycenters.ucsd.edu/events-and-reservations/policies-and-forms-pages/library-walk-policy.html) serves pedestrians, events and emergency access. [UCSD Police](https://police.ucsd.edu/resources/bike-skate.html) describes different location and time rules for bikes and skateboards on the two walks. Those rules cannot determine the Jeep’s status. UCSD’s [service vehicle policy](https://secure4.compliancebridge.com/ucsd/public/getdoc.php?file=551-6) limits covered vehicles to official business and restricts pedestrian-path use. [Micromobility rules](https://secure4.compliancebridge.com/ucsd/public/getdoc.php?file=270-11) depend in part on human transport. Confirm the Jeep’s category, test conditions and corridor permissions with UCSD. The [Autonomous Vehicle Laboratory](https://avl.ucsd.edu/?page_id=87) describes a campus project with Fleet Services and Police that could inform this review.
- **Detours.** [Ground-level polygons](https://admin-enterprise-gis.ucsd.edu/server/rest/services/BaseData/Campus_Map_Vector/MapServer/21) distinguish street, sidewalk and path surfaces. Check [Construction Alerts](https://plandesignbuild.ucsd.edu/news/alerts.html) for the planned visit. [Alert points](https://admin-enterprise-gis.ucsd.edu/server/rest/services/Construction/Construction_Alert_Approved/MapServer/0) flag road closures, emergency-only and no-vehicle areas. [Detour lines](https://admin-enterprise-gis.ucsd.edu/server/rest/services/Construction/Construction_Alert_Approved/MapServer/1) distinguish carts, pedestrians and vehicles and carry impact dates. Map relevant closures to reviewed segment IDs. A missing alert cannot establish that a gate is open.
- **Reuse.** [Public basemap metadata](https://admin-enterprise-gis.ucsd.edu/portal/sharing/rest/content/items/5cfd2c6c6b894e709a1cf16747b1c2cd?f=pjson) does not specify a reuse license. [UCSD’s website terms](https://ucsd.edu/about/terms-of-use.html) restrict copying and redistribution. Confirm API, storage and redistribution rights with [Administrative GIS](https://facilityservices.ucsd.edu/resources/gis-instructions.html) before relying on these services or bundling their data.

## 2. Maps and routing tools

**A concrete offline setup.** On a workstation, extract building outlines, paths and plaza polygons within the campus boundary using [OSMnx features](https://osmnx.readthedocs.io/en/stable/user-reference.html#osmnx.features.features_from_polygon). Export a compact `context.geojson` in WGS84. On the Jeep, serve it with Leaflet’s JS, CSS and icons from Flask. Draw this layer in muted colors, then draw selectable stops, reviewed corridors and the preview above it. Offer a campus overview alongside the live position. Keep the background data separate from the graph so a map update cannot change access permissions.

| Option | What it provides | Decision for the Jeep |
| --- | --- | --- |
| [Leaflet](https://leafletjs.com/examples/quick-start/) + [GeoJSON](https://leafletjs.com/examples/geojson/) | Browser click events, markers, lines and polygons over a configurable basemap | **Start here.** The small campus overlay can work without a tile server or API key. |
| [MapLibre GL JS + PMTiles](https://docs.protomaps.com/pmtiles/maplibre) | Styleable vector tiles from an archive served with [HTTP range support](https://docs.protomaps.com/pmtiles/) | Use if detailed offline campus cartography becomes important. Package licensed tiles, styles, fonts and sprites locally. |
| Google [Maps JavaScript](https://developers.google.com/maps/documentation/javascript/examples/event-click-latlng) + [Routes](https://developers.google.com/maps/documentation/routes/compute_route_directions) | Click coordinates, road directions and polylines with [billing](https://developers.google.com/maps/documentation/routes/usage-and-billing) | [Avoidance preferences](https://developers.google.com/maps/documentation/routes/route-modifiers) cannot express this team’s exact allowed turns. [Standard terms §3.2.3](https://cloud.google.com/maps-platform/terms) restrict embedded vehicle use. [Routes terms §20](https://cloud.google.com/maps-platform/terms/maps-service-terms) have a limited large-vehicle exception and prohibit combining Routes content with a non-Google map. Keep Google directions out of the OSM UI. |
| [Mapbox Directions](https://docs.mapbox.com/api/navigation/directions/) | Road profiles accept vehicle width, height and weight, with regional gaps in restriction coverage | Useful for ordinary road planning. A width parameter cannot supply missing bollard spacing or campus authorization. |
| [OSRM](https://project-osrm.org/docs/v5.24.0/api/) or [GraphHopper](https://docs.graphhopper.com/guides/custom-model) | Road routing with [OSRM extraction profiles](https://github.com/Project-OSRM/osrm-backend/blob/master/docs/profiles.md) or GraphHopper rules for speed and priority | Revisit if the project grows into a road network. A small explicit graph is easier to audit and update for one closure. |
| [OSMnx](https://osmnx.readthedocs.io/en/stable/user-reference.html#osmnx.graph.graph_from_polygon) + [NetworkX](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.shortest_paths.weighted.single_source_dijkstra.html) | Import candidate paths on a workstation, then search the reviewed graph locally in Python | **Use NetworkX at runtime.** Import the campus network, then review individual corridors. Search runs locally. |

OSM data, tile hosting and search have different terms. Keep [attribution visible](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines) and account for [ODbL share-alike obligations](https://www.openstreetmap.org/copyright) if publishing an adapted database. The [public tile service](https://operations.osmfoundation.org/policies/tiles/) prohibits offline prefetching. Use self-hosted assets or a provider allowing the intended use. [Public Nominatim](https://operations.osmfoundation.org/policies/nominatim/) prohibits client autocomplete and caps usage at one request per second. Local stop search needs no external geocoder. The RTK correction link has separate connectivity requirements.

## 3. Starting at the live Point One position

**Read the receiver on the Jeep.** Add a single reader in `navigation/position.py` outside the drive loop. Publish an immutable latest fix with a sequence ID, measurement time, monotonic arrival time, coordinates, reference frame, solution type, horizontal uncertainty, correction age and optional heading with uncertainty. Keep a short history to detect jumps. Read the newest sample for each preview. Reject a degraded newest sample even when a previous fixed solution remains in memory.

The exact receiver model and output protocol are unconfirmed. [Point One RTK corrections](https://docs.pointonenav.com/docs/resources/downloads/) can be used with multiple receivers. The planner consumes the resulting position solution. Choose the decoder after checking the device and a sample log.

- **FusionEngine output.** Use [Point One’s Python client](https://github.com/PointOneNav/fusion-engine-client). Read [PoseMessage](https://docs.pointonenav.com/docs/fusion-engine-client/structs/point-one/fusion-engine/messages/posemessage/) for `lla_deg` (latitude, longitude, altitude), `solution_type`, `position_std_enu_m` and optional attitude. Associate [GNSSInfoMessage](https://docs.pointonenav.com/docs/fusion-engine-client/structs/point-one/fusion-engine/messages/gnssinfomessage/) using `p1_time`. The [Python decoder](https://github.com/PointOneNav/fusion-engine-client/blob/master/python/fusion_engine_client/messages/solution.py#L249-L326) exposes correction age as `corrections_age_sec`. Handle unavailable fields explicitly.
- **NMEA output.** Decode [GGA](https://help.fieldsystems.trimble.com/r10/nmea0183-messages-gga.htm) for fix quality, time and coordinates and use [GST](https://help.fieldsystems.trimble.com/r580/nmea0183-messages-gst.htm) or a receiver-specific accuracy message for uncertainty. Verify message support and fix codes against the actual receiver. HDOP alone does not express error in metres.

**Align the survey and the receiver.** Record the correction profile, datum, epoch and vehicle reference point with the graph. [Point One’s reference table](https://support.pointonenav.com/connect-to-point-one-rtk) lists ITRF2014 at the current epoch for default AUTO and NAD83(2011) at epoch 2010 for US LOCAL. Use the actual configuration, transform coordinates into the survey frame and verify against known checkpoints. Account for the offset between the antenna and the vehicle reference point exactly once, including any [receiver-configured offset](https://pointonenav.com/wp-content/uploads/2025/07/Atlas-User-Guide.pdf#page=9). RTK precision cannot correct a misplaced OSM centerline.

**Decide whether a start is usable.** For the first demo, require a fresh RTK-fixed solution with valid uncertainty and current correction status. Show float, stale or invalid fixes as unavailable for routing. Derive limits from logs at open-sky and obstructed checkpoints, map residuals, path separation and clearance. Check both the measurement time and arrival age so buffered packets cannot masquerade as live fixes. If network corrections drop, keep the local map available and withhold routes when quality checks fail.

**Match before searching.** Consider every plausible nearby corridor, including ineligible neighbors. Compare position and map uncertainty against surveyed boundaries, barriers, level and approach. Reject an off-network start or an unresolved choice between adjacent paths. Never pull a fix on a cycle-only lane over to a pedestrian lane. Show the raw point and the matched position, with the offset visible.

A stationary coordinate alone gives no facing direction. When available, validate [FusionEngine attitude](https://docs.pointonenav.com/docs/fusion-engine-client/structs/point-one/fusion-engine/messages/posemessage/) and convert east-referenced yaw to compass heading with `(90 - yaw_deg) % 360`. If direction matters and heading is unavailable, ask which way the Jeep faces while keeping the RTK coordinate fixed. If the location itself is ambiguous, wait for a better fix.

## 4. Building and searching the path graph

### Import the whole interior network for review

The [OSMnx walk preset](https://github.com/gboeing/osmnx/blob/main/osmnx/_overpass.py#L55-L67) excludes cycleways and can include streets. It would miss the six cycleway sections on Ridge Walk with explicit pedestrian access. Use a [custom filter](https://osmnx.readthedocs.io/en/stable/user-reference.html#osmnx.graph.graph_from_polygon) on the campus polygon. For example, the following is an inventory query. It deliberately includes stairs and cycleways so the reviewer can see why connections might fail.

```python
import osmnx as ox

candidate_graph = ox.graph_from_polygon(
    campus_polygon_wgs84,
    custom_filter='["highway"~"^(footway|pedestrian|path|cycleway|steps)$"]["area"!="yes"]',
    simplify=False,
    retain_all=True,
)
```

Before importing, extend OSMnx’s [node and way tag lists](https://osmnx.readthedocs.io/en/stable/user-reference.html#module-osmnx.settings) with `foot`, `segregated`, `footway`, `crossing`, `kerb`, `barrier`, `width`, `est_width`, `incline`, `surface`, `access`, `vehicle`, `level`, `layer`, `bridge`, `tunnel`, `indoor` and other relevant restrictions. Load plaza polygons and standalone [barrier nodes](https://wiki.openstreetmap.org/wiki/Key:barrier) separately. If a sidewalk is only a road attribute or an unnamed walkway is missing, survey its own alignment. Never substitute the road centerline. Check [access](https://wiki.openstreetmap.org/wiki/Key:access) and [turn restrictions](https://wiki.openstreetmap.org/wiki/Relation:restriction) against the original data.

**Campus connectivity check.** A [second OSM query covering part of both walks](https://ovp.dresel.systems/api-na/interpreter?data=%5Bout%3Ajson%5D%5Btimeout%3A30%5D%3Bway%5B%22highway%22~%22%5E%28pedestrian%7Cfootway%7Cpath%7Ccycleway%7Csteps%29%24%22%5D%2832.874%2C-117.242%2C32.881%2C-117.236%29%3Bout+geom%3B) returned 482 ways, 459 unnamed. I joined consecutive OSM nodes, ignoring direction for this connectivity check. I skipped steps, `area=yes`, `indoor=yes`, `foot=no`, `access=no`, `access=private` and cycleways without `foot=yes` or `foot=designated`. The resulting graph contained a connected component touching both walks without a road edge. This only establishes a candidate connection. The query included full intersecting ways, and the check did not resolve crossing permissions, physical barriers, directions or widths.

### Promote surveyed segments into the Jeep graph

- Keep roads and service drives out of routing, even as a fallback. Treat [crossings](https://wiki.openstreetmap.org/wiki/Key:crossing) as explicit links between verified sides with their own access rules. If no crossing is approved, return a disconnected result.
- Block stairs, indoor cut-throughs, impassable curbs, narrow gaps, closed gates and bicycle-only segments. Review ramps, shared paths, slope, surface, bollard spacing and construction or event restrictions. Preserve parallel paths and levels. Intersecting lines alone do not form a junction.
- Use the Point One receiver to survey reference points on each corridor, stops and turns, including gaps in OSM. Check clear widths on site. For a plaza, record specific traversable lines around planters, seating and entrances. Keep source, reviewer, validity window and stable IDs. Recheck any changed geometry after map updates.

| Record | Minimum information for a review |
| --- | --- |
| Place and stop | Name, aliases, pin, associated stops, signed-off arrival area, level, approach and departure directions |
| Directed segment | From/to IDs, ordered centerline, length, usable corridor, minimum clear width and height, grade, surface, access window, barriers and permitted vehicle profile |
| Turn | Incoming and outgoing segment IDs, direction, evidence that the Jeep’s entire swept footprint fits, any approach restriction |
| Vehicle and closures | Measured envelope, overhangs, turning limits and clearance margins. Keep a separate dated list of unavailable segments, stops and turns. |

### Search with the approach direction preserved

1. Take one snapshot of the graph, Jeep profile, closures and intended operating window. Require availability for the full planned window in the first version. Remove expired or unverified records, closed gates, inaccessible surfaces and insufficient clearances. Check the full corridor and turns against the pilot boundary and exclusions. Keep a segment only if its narrowest usable width covers the Jeep and both side margins. Evaluate the full turning footprint separately.
2. Project the matched start onto the approved path in metres. Split that edge temporarily at the measured offset in each feasible direction. Count only the length traversed. If the destination is on the same edge, order both offsets and enforce direction. Preserve turn restrictions and never connect parallel paths at the split.
3. Build a [directed line graph](https://networkx.org/documentation/stable/reference/generated/networkx.generators.line.line_graph.html) with one search state per **directed segment ID**. Connect two states only for an explicitly approved turn. A virtual start charges the length of each permitted first segment. Each turn charges the next segment’s length. Connect valid arrivals to a virtual goal at zero cost. For restrictions spanning several segments, retain the necessary approach history or exclude the unresolved movement.
4. Run Dijkstra with nonnegative lengths. For the pilot, minimize distance among permitted routes. Exclude prohibited movements even if they would be the only way through. Store ordered segment IDs and concatenate their directed geometry without bridging gaps. Return zero distance for the same valid stop and an explicit no-route result when disconnected. Invalidate the preview on expiry, loss of position quality, material movement from the planned start or a graph, profile or closure change. Refresh the catalog and replan against the new revision. Discard late responses for older inputs.

### Worked examples

**Live start simulation.** On a fictional 100 m segment with the Jeep at 25 m and a stop at 60 m, the preview distance was 35 m. On a one-way segment, a stop behind the Jeep was unreachable. Twelve in-memory checks covered these cases, the reverse direction, arrival, stale or degraded fixes, reference alignment, correction loss, an ambiguous pair of paths, an off-network start, missing heading and a closure. The inputs were synthetic, with quality flags supplied to the test.

For the turn test I ran eight assertions in memory with NetworkX 3.6.1 on a **fictional** one-way graph. S is the start, B is a different approach to junction J, and D is the stop. The links are S→J (40 m), S→B (55 m), B→J (35 m) and J→D (50 m). A shorter S→D link (65 m) has unknown access and stays excluded.

| Scenario | Expected and observed result |
| --- | --- |
| Both approaches open, or B→J alone closed | S→J→D, 90 m |
| S→J→D turn disallowed | S→B→J→D, 140 m |
| Same turn disallowed and B→J closed | No route |
| J→D closed, or D→S requested | No route |
| S→S, or S→J with the onward turn disallowed | 0 m and 40 m respectively |

The important case is the detour. A search that remembers only the cheapest arrival at J can discard the one approach that permits the final turn. These checks validate the search idea only. No field test or vehicle movement was performed.

## 5. Fit with DonkeyJeepCar

When this research began at revision `0e68863`, [the environment snapshot](../myjeepbot_v6_5/myjeepbot_v6_2/requirements_current.txt#L102) lists Donkeycar 5.3.0. [The Jeep entry point](../myjeepbot_v6_5/myjeepbot_v6_2/myconfig.py#L122) starts its own Python drive loop, which [constructs the Flask dashboard](../myjeepbot_v6_5/myjeepbot_v6_2/jeepbot_drive.py#L341). The following modules and endpoints are **proposed**.

- **UI.** Link from [the current controller](../myjeepbot_v6_5/myjeepbot_v6_2/templates/index.html#L160) to `/plan`. Use a separate template so planning remains independent of the mode buttons and video streams. Register a [Flask blueprint](https://flask.palletsprojects.com/en/stable/blueprints/) on [JeepBotWebServer](../myjeepbot_v6_5/myjeepbot_v6_2/web_server.py#L51) on [port 8887](../myjeepbot_v6_5/myjeepbot_v6_2/myconfig.py#L58).
- **Test without a vehicle.** Put `planner.py`, the versioned dataset loader and `api.py` in a small `navigation/` package. Mount the same blueprint in a minimal laptop Flask app first. The existing [web server imports cameras](../myjeepbot_v6_5/myjeepbot_v6_2/web_server.py#L23), [camera code imports DepthAI](../myjeepbot_v6_5/myjeepbot_v6_2/camera.py#L26) and [run_web.py](../myjeepbot_v6_5/myjeepbot_v6_2/run_web.py#L1) is retired. Keep those dependencies out of planning tests.
- **Runtime.** Load an immutable graph once and plan on request. Keep imports, network calls and graph search outside [the drive loop](../myjeepbot_v6_5/myjeepbot_v6_2/jeepbot_drive.py#L470), which has a [100 Hz target](../myjeepbot_v6_5/myjeepbot_v6_2/myconfig.py#L46). Test dashboard latency with video running. [NetworkX 3.6.1](../myjeepbot_v6_5/myjeepbot_v6_2/requirements_current.txt#L169) appears in the snapshot. [The Pi requirements](../myjeepbot_v6_5/myjeepbot_v6_2/requirements_pi.txt) now include it via the dashboard dependencies. Keep OSMnx and GIS processing on the workstation.
- **Coordinates.** Exchange display [GeoJSON](https://www.rfc-editor.org/rfc/rfc7946.html#section-3.1.1) in WGS84 `[longitude, latitude]`. Convert Leaflet’s `latlng` at the boundary. Measure distance and clearance in a common metric frame after datum alignment, for example [UTM zone 11N](https://epsg.io/32611) using [pyproj with `always_xy=True`](https://pyproj4.github.io/pyproj/stable/api/transformer.html). Record the frame and origin for any local coordinates.

| Proposed interface | Contract |
| --- | --- |
| `GET /api/nav/catalog` | Current revision, boundary, place names, stop IDs, approach labels, eligible stopping stretches and display layers. |
| `GET /api/nav/position` | Latest fix, sequence ID, age, quality, uncertainty, optional heading, matched edge, offset and reason if unusable. Keep correction-service credentials on the Jeep. |
| `POST /api/nav/preview` | Accept a stop ID or requested pin, revision, planned time window and optional facing direction. Use the server’s live fix. Reject a client-supplied start. Recheck the match before returning the result. |
| Preview result | Return status, graph revision, fix ID and timestamp, observed and matched start, resolved stop, ordered segment IDs, distance in metres, GeoJSON LineString and expiry. For `already_there`, use a point and zero length. For `position_unavailable`, `ambiguous_start`, `heading_required`, `no_verified_stop`, `no_route` or `stale_data`, return a reason and no route line. |

### Route following comes later

[The Jeep pilot](../myjeepbot_v6_5/myjeepbot_v6_2/jeep_model.py#L158) predicts steering and duty from an image. [Mode dispatch](../myjeepbot_v6_5/myjeepbot_v6_2/jeepbot_drive.py#L535) supplies no destination input. [Tub records](../myjeepbot_v6_5/myjeepbot_v6_2/tub_recorder.py#L117) contain image, steering, duty and time. The Point One reader would supply the missing pose feed. A map click must never invoke [`/set_mode`](../myjeepbot_v6_5/myjeepbot_v6_2/web_server.py#L96) or send motor commands.

Upstream [Donkeycar’s path-follow guide](https://docs.donkeycar.com/guide/path_follow/path_follow/) covers recording GPS paths and following local metric coordinates. The [5.3.0 template](https://github.com/autorope/donkeycar/blob/5.3.0/donkeycar/templates/path_follow.py#L170-L183) uses [`CsvThrottlePath`](https://github.com/autorope/donkeycar/blob/5.3.0/donkeycar/parts/path.py#L74-L110), which expects x, y and throttle. Its [waypoint lookahead wraps around](https://github.com/autorope/donkeycar/blob/5.3.0/donkeycar/parts/path.py#L325-L356). Reuse coordinate and tracking ideas with an explicit endpoint. Never treat an open campus route as a lap or invent throttle from map geometry.

A future follower needs a validated pose in the same frame, a separate local trajectory and obstacle handling, independent stop/override capability, and explicit arrival and invalidation behavior. Pass it a revalidated route with a terminal stop and no actuator values. If the team later adopts ROS 2, [Nav2 Route Server](https://github.com/ros-navigation/navigation2/blob/main/nav2_route/README.md) is worth evaluating for graph planning and progress tracking.

## 6. Build order and acceptance criteria

1. **Campus inventory and bench tests.** Load the interior paths, including both named walks and unnamed links. Check the shared paths, parallel lanes, missing connectors and crossings. Exercise route previews using a recorded receiver stream and synthetic graph on a laptop. Keep replay clearly labeled and separate from live operation.
2. **Field review.** Confirm the vehicle category and operating conditions. Take measurements and receiver logs at known checkpoints, including close parallel paths and building edges. Start with a few reviewed stops and two approaches to one of them. Compare each planned approach with the field review before expanding.
3. **First demo with live RTK.** With the Jeep stationary, select a destination. Verify that the displayed start comes from the receiver and that the route begins at the correct position along the path. Test a degraded fix, a blocked crossing, an expired review, a closure during preview and a destination reachable only by road. Confirm every invalid preview clears, the UI explains why, and drive mode and motor commands stay unchanged.
