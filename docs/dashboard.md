# JeepBot campus dashboard

Use the dashboard to inspect the Jeep’s GNSS position and preview possible paths around UC San Diego. The standalone app runs without the camera, motor controller or drive loop. The planner has no command to drive, change modes or configure the receiver.

**All routes are unverified.** The map cannot establish permission, width, grade, clearances, current closures or which side of a barrier the Jeep occupies. Use these previews for planning and field review only. See the [research and proposed verification process](ucsd-waypoint-planning.md).

## Try the map without hardware

From the repository root, use Python 3.10 or newer in a virtual environment.

```sh
cd myjeepbot_v6_5/myjeepbot_v6_2
python -m pip install -r requirements_navigation.txt
python -m navigation --demo
```

Open [the local dashboard](http://127.0.0.1:8890/). The map starts at a fixed point on Ridge Walk with a route to Geisel Library. **GPS offline** distinguishes this start from a live Jeep position. Select the GPS status in the header to view position details.

1. Select the destination name to search for another place, or choose a landmark on the map. Escape cancels a search. Tap a path to drop a pin, or focus the map, pan with the arrow keys and press Enter. The blue line follows the shortest connected candidate path. The yellow pin marks the endpoint. A separate dot marks a requested pin more than a metre away.
2. Select the road crossing count to inspect the yellow markers. Open **Options** and check **Avoid road crossings** to remove flagged segments. This can disconnect a destination. A failed search for a route removes the old line.
3. Choose **Use GPS** to return to the Jeep’s location. With no receiver configured, **Use Ridge Walk** switches to the fixed start. Changing the start preserves the selected destination and crossing preference. A configured live receiver always disables the fixed start, even on disconnect.

**Start autonomous drive** appears after selecting a destination. The button is disabled in every state and has no connection to the controller.

## Connect the Point One receiver

A WCH CH340 identifies the USB serial adapter. Confirm the port by listing devices before and after connecting it. Check the receiver’s configured baud rate and output format. The examples below assume 115200 baud and NMEA. Replace both as needed.

```sh
python -m navigation --list-ports
python -m navigation --gps-port COM7 --baud 115200 --protocol nmea
```

On Linux use the receiver’s dedicated device path, ideally a stable path under `/dev/serial/by-id/`. Leave the drive and steering ports alone. Only one process should read the receiver. The planner opens only the selected port, sends no payloads, and retries after a disconnect. Keep the computer clock synchronized to UTC. The receiver or a separate service must already supply RTK corrections.

- **NMEA** reads checksummed GGA sentences and uses matching GST uncertainty if present. GGA includes time of day, so the nearest UTC date is assumed.
- **FusionEngine** requires `python -m pip install fusion-engine-client` and `--protocol fusion`. The decoder reads Pose messages and matches GNSSInfo correction ages by P1 time.
- **Waiting for data** means no usable messages have been decoded yet. Check the port, baud, output messages and access permissions. **Stale GPS** can also indicate clock skew. A disconnected receiver never falls back to sample data.

With the Jeep stationary, compare the displayed coordinates and fix type with the receiver. The UI polls roughly every 750 ms. A fresh float or ordinary GPS position is visible for diagnosis. A live preview requires RTK fixed, a measurement no more than 3 seconds old or 1 second ahead, and receipt within 3 seconds. When reported, horizontal uncertainty must be at most 1 m and correction age at most 10 seconds. Missing optional quality fields do not block a fixed preview. These are provisional inspection thresholds. The planner assumes longitude and latitude align with the map and applies no datum or antenna offset correction.

After choosing a stop, unplug the receiver to confirm the position and preview clear. After recovery, select **Replan**. A move over 3 m from the preview origin also invalidates the line.

## Use the existing controller

The main and Pi requirements include the dashboard dependencies. Set `NAV_GPS_PORT`, `NAV_GPS_BAUD` and `NAV_GPS_PROTOCOL` in [myconfig.py](../myjeepbot_v6_5/myjeepbot_v6_2/myconfig.py) to enable a dedicated GPS. The default port is `None`. On the existing controller, select **Plan a campus route** or open `/plan` on port 8887. The controller’s separate drive controls still exist. Use the standalone app above for sessions that must have no drive endpoints. Keep any server with position data on a trusted network. The standalone default binds to loopback.

### Planner API

| Endpoint | Behavior |
| --- | --- |
| `GET /api/nav/position` | Reports source, fix status, readiness, and available telemetry. Coordinates use `[longitude, latitude]`. |
| `GET /api/nav/catalog` | Returns the campus revision, local drawing layers, path nodes and 21 named approaches. |
| `POST /api/nav/preview` | Accepts JSON with either `"stop_id": "159385495"` or `"pin": [-117.2375465, 32.8784]`. Optional fields are `revision` and `avoid_crossings`. The server always supplies the start. |

The API returns a GeoJSON line, distance, start and stop offsets, OSM way IDs and flagged crossings. A coincident endpoint produces a point. An invalid request returns HTTP 400. A stale revision or unavailable or changed fix returns 409. A valid search can return `off_network`, `ambiguous_start` or `no_route` without geometry. Append `?demo=1` to position and preview requests for the explicit sample when no receiver is configured.

## Data and routing

The bundled [campus dataset](../myjeepbot_v6_5/myjeepbot_v6_2/navigation/campus.json.gz) is derived from [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and distributed under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The snapshot has an OSM base time of `2026-12-14T21:21:21Z`. It covers the main La Jolla campus within OSM way 25822522 and the query bounds. Local Leaflet 1.9.4 and Manrope assets and their licenses are in `navigation/static/vendor/`. Map display, destination search and routing make no external requests.

- The builder keeps outdoor footways, pedestrian paths, and shared cycleways with explicit walking access. It filters out road travel, stairs, area shortcuts, mapped barriers and selected access and surface restrictions. Shared road nodes and tagged crossings are flagged. Incomplete or outdated tags can leave hazards unmarked.
- Named stops are approximate nearby path nodes. Tap a specific point for a different approach along a long walk. The planner matches the GPS point within 8 m and a pin within 15 m of a candidate segment. It rejects close competing starts on separated paths. NetworkX uses directed shortest paths with partial first and last segments. The planner never draws a straight connector through a building or lawn to reach a pin.
- To refresh the dataset on a workstation, install Shapely and the dashboard requirements. Run `python tools/build_campus.py --print-query` and copy the resulting query into [Overpass Turbo](https://overpass-turbo.eu/), run it once and export the raw JSON. Run `python tools/build_campus.py snapshot.json` from the application directory. Inspect changed OSM IDs, destination approaches, coverage and crossings before replacing the field copy. Restart the dashboard and rerun the tests against the new revision.

## Tests

Run from the application directory. The browser tests use an in-process Flask client and Chromium. All positions are generated test messages. No physical controller is required.

```sh
python -m pip install playwright fusion-engine-client
python -m playwright install chromium
python -m unittest discover -s tests -v
```

Without the optional packages, the corresponding browser and FusionEngine tests skip. The tests cover the serial input, position freshness, route and failure responses, desktop and mobile flows, and separation from drive commands.
