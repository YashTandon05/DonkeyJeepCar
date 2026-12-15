"""Read-only GNSS telemetry. The dashboard never writes to a serial port."""

import logging
import math
import re
import threading
import time
from collections.abc import Callable
from typing import Any

import pynmea2  # type: ignore[import-untyped]
import serial

MAX_AGE = 3.0
FIXES = {1: "GPS", 2: "Differential", 4: "RTK fixed", 5: "RTK float"}


class Receiver:
    """One writer replaces the complete reading. Web threads read snapshots."""

    def __init__(
        self,
        clock: Callable[[], float] = time.time,
        protocol: str = "nmea",
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self.decoder: Any = None
        if protocol == "fusion":
            from fusion_engine_client.parsers import (  # type: ignore[import-untyped]
                FusionEngineDecoder,
            )

            self.decoder = FusionEngineDecoder(max_payload_len_bytes=65536, warn_on_error=False)
        elif protocol != "nmea":
            raise ValueError("GPS protocol must be nmea or fusion")
        self.clock = clock
        self.monotonic = monotonic
        self.buffer = b""
        self.auxiliary: tuple[Any, dict[str, float]] | None = None
        self.unavailable("Waiting for GPS")

    def unavailable(self, reason: str) -> None:
        self.latest: dict[str, Any] = {"coordinates": None, "ready": False, "fix": reason}

    def feed(self, data: bytes) -> None:
        if self.decoder is not None:
            self._fusion(data)
            return
        *lines, tail = (self.buffer + data).split(b"\n")
        self.buffer = tail[-512:]
        for line in lines:
            if b"$" not in line:
                continue
            try:
                msg = pynmea2.parse("$" + line.rsplit(b"$", 1)[1].decode().strip(), check=True)
                if isinstance(msg, pynmea2.GGA):
                    self._gga(msg)
                elif isinstance(msg, pynmea2.GST):
                    error = math.hypot(msg.std_dev_latitude, msg.std_dev_longitude)
                    if math.isfinite(error):
                        self._quality_update(msg.timestamp, error_m=error)
            except (ValueError, pynmea2.ParseError, AttributeError, TypeError):
                continue

    def _fusion(self, data: bytes) -> None:
        from fusion_engine_client.messages import (  # type: ignore[import-untyped]
            GNSSInfoMessage,
            PoseMessage,
        )

        for _, pose in self.decoder.on_data(data):
            if isinstance(pose, GNSSInfoMessage):
                age = pose.corrections_age_sec
                if math.isfinite(age):
                    self._quality_update(float(pose.p1_time), correction_age=age)
                continue
            if not isinstance(pose, PoseMessage):
                continue
            utc = pose.gps_time.as_utc()
            quality = int(pose.solution_type)
            if utc is None or quality not in FIXES:
                self.unavailable("No fix")
                continue
            lat, lon, _ = pose.lla_deg
            sigma = math.hypot(*pose.position_std_enu_m[:2])
            self._publish(
                float(lon),
                float(lat),
                quality,
                utc.timestamp(),
                error_m=sigma if math.isfinite(sigma) else None,
                protocol="FusionEngine",
                epoch=float(pose.p1_time),
            )

    def _gga(self, msg: Any) -> None:
        if (
            msg.gps_qual not in FIXES
            or msg.lat_dir not in ("N", "S")
            or msg.lon_dir not in ("E", "W")
            # Check raw ddmm / dddmm fields before the decoder normalizes minutes.
            or not re.fullmatch(r"\d{2}[0-5]\d(?:\.\d+)?", msg.lat or "")
            or not re.fullmatch(r"\d{3}[0-5]\d(?:\.\d+)?", msg.lon or "")
        ):
            self.unavailable("No fix")
            return
        now = self.clock()
        utc = msg.timestamp
        seconds = utc.hour * 3600 + utc.minute * 60 + utc.second + utc.microsecond / 1e6
        # GGA carries UTC time-of-day only. Use the nearest day across midnight.
        age = (now - seconds + 43200) % 86400 - 43200
        self._publish(
            msg.longitude,
            msg.latitude,
            msg.gps_qual,
            now - age,
            satellites=int(msg.num_sats or 0),
            protocol="NMEA",
            epoch=utc,
            correction_age=float(msg.age_gps_data) if msg.age_gps_data else None,
        )

    def _quality_update(self, epoch: Any, **values: float) -> None:
        # The quality message can precede or follow its position message.
        if epoch == self.latest.get("epoch"):
            self.latest = {**self.latest, **values}
        else:
            self.auxiliary = (epoch, values)

    def _publish(
        self, lon: float, lat: float, quality: int, timestamp: float, **extra: Any
    ) -> None:
        if not (-180 <= lon <= 180 and -90 <= lat <= 90 and math.isfinite(timestamp)):
            self.unavailable("Invalid position")
            return
        if (
            timestamp < self.latest.get("time", timestamp)
            and self.position()["coordinates"] is not None
        ):
            return
        if self.auxiliary and self.auxiliary[0] == extra["epoch"]:
            extra.update(self.auxiliary[1])
            self.auxiliary = None
        self.latest = {
            "coordinates": [lon, lat],
            "received": self.monotonic(),
            "fix": FIXES[quality],
            "time": timestamp,
            "ready": quality == 4,
            **extra,
        }

    def position(self) -> dict[str, Any]:
        current = self.latest.copy()
        if "time" in current:
            current.pop("epoch")
            corrections = current.get("correction_age")
            if corrections is not None and not 0 <= corrections <= 10:
                current.update(ready=False, correction_age=None, issue="Corrections expired")
            if (current.get("error_m") or 0) > 1:
                current.update(ready=False, issue="Position uncertainty is too high")
            age = self.clock() - current["time"]
            elapsed = self.monotonic() - current.pop("received")
            current["age"] = round(max(elapsed, age), 1)
            if age < -1 or max(elapsed, age) > MAX_AGE:
                current.update(coordinates=None, ready=False, fix="Stale GPS")
        return current


def listen(receiver: Receiver, port: str, baud: int, stop: threading.Event) -> threading.Thread:
    """Open one operator-selected serial connection and retry on disconnect."""

    def run() -> None:
        while not stop.is_set():
            try:
                with serial.Serial(port, baud, timeout=0.5) as device:
                    receiver.unavailable("Waiting for data")
                    while not stop.is_set():
                        data = device.read(min(4096, device.in_waiting or 1))
                        if data:
                            receiver.feed(data)
            except (OSError, ValueError) as error:
                receiver.unavailable("GPS disconnected")
                logging.getLogger(__name__).warning("GPS on %s: %s", port, error)
                stop.wait(3)

    worker = threading.Thread(target=run, name="campus-gps", daemon=True)
    worker.start()
    return worker
