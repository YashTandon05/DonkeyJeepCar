"""A read-only navigation page, mountable separately from the drive controller."""

from flask import (
    Blueprint,
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from .gps import MAX_AGE, Receiver
from .routing import METRES_PER_DEGREE, campus, distance

MAX_START_MOVEMENT_M = 3.0


def valid_pin(pin: object) -> bool:
    return (
        isinstance(pin, list)
        and len(pin) == 2
        and all(type(v) in (float, int) and -180 <= v <= 180 for v in pin)
        and -90 <= pin[1] <= 90
    )


def blueprint(receiver: Receiver | None = None) -> Blueprint:
    nav = Blueprint(
        "nav",
        __name__,
        static_folder="static",
        static_url_path="/plan/assets",
        template_folder="templates",
    )

    @nav.after_request
    def fresh_telemetry(response: Response) -> Response:
        if response.is_json:
            response.cache_control.no_store = True
        return response

    def current_fix():
        if receiver is not None:
            return {"source": "live", **receiver.position()}
        if request.args.get("demo") == "1":
            return {
                "source": "sample",
                "fix": "Sample",
                "coordinates": [-117.240735, 32.8787162],
                "ready": True,
                "time": None,
            }
        return {"source": "offline", "coordinates": None, "ready": False, "fix": "No receiver"}

    @nav.get("/plan")
    def dashboard():
        return render_template("plan.html", source=current_fix()["source"])

    @nav.get("/api/nav/position")
    def position() -> Response:
        return jsonify(current_fix())

    @nav.get("/api/nav/catalog")
    def catalog() -> Response:
        return jsonify(
            **campus().data,
            max_fix_age_s=MAX_AGE,
            max_start_movement_m=MAX_START_MOVEMENT_M,
            metres_per_degree=METRES_PER_DEGREE,
        )

    @nav.post("/api/nav/preview")
    def preview():
        body = request.get_json(silent=True)
        network = campus()
        if not isinstance(body, dict) or set(body) - {
            "stop_id",
            "pin",
            "revision",
            "avoid_crossings",
        }:
            return jsonify(status="invalid_destination"), 400
        stop = body.get("stop_id")
        pin = body.get("pin")
        avoid = body.get("avoid_crossings", False)
        if (
            not isinstance(avoid, bool)
            or ("pin" in body) == ("stop_id" in body)
            or ("pin" in body and not valid_pin(pin))
            or ("stop_id" in body and (not isinstance(stop, str) or stop not in network.stops))
        ):
            return jsonify(status="invalid_destination"), 400
        if body.get("revision", network.data["revision"]) != network.data["revision"]:
            return jsonify(status="stale_data"), 409
        fix = current_fix()
        if not fix["ready"]:
            return jsonify(status="position_unavailable"), 409
        route = network.preview(fix["coordinates"], stop, pin, avoid)
        latest = current_fix()
        if (
            not latest["ready"]
            or distance(fix["coordinates"], latest["coordinates"]) > MAX_START_MOVEMENT_M
        ):
            return jsonify(status="position_changed"), 409
        return jsonify(
            source=fix["source"],
            preview_only=True,
            start=fix["coordinates"],
            fix_time=fix["time"],
            revision=network.data["revision"],
            **route,
        )

    return nav


def create_app(receiver: Receiver | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.register_blueprint(blueprint(receiver))

    @app.get("/")
    def index():
        return redirect(url_for("nav.dashboard", demo="1" if app.config.get("DEMO") else None))

    return app
