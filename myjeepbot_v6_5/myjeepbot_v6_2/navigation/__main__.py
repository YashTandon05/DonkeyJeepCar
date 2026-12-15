"""Standalone planning server. Does not import the drive or camera stack."""

import argparse
import threading

from . import create_app
from .gps import Receiver, listen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8890)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Start with a labeled sample position.")
    mode.add_argument("--gps-port", help="Receiver serial device such as COM7 or /dev/ttyUSB0")
    mode.add_argument("--list-ports", action="store_true")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--protocol", choices=("nmea", "fusion"), default="nmea")
    args = parser.parse_args()
    if args.list_ports:
        from serial.tools.list_ports import comports

        for device in comports():
            print(device.device, device.description, device.hwid)
        return
    receiver = None
    stop = threading.Event()
    if args.gps_port:
        try:
            receiver = Receiver(protocol=args.protocol)
        except ImportError as exc:
            parser.error(f"{exc}. Install fusion-engine-client to use --protocol fusion.")
        listen(receiver, args.gps_port, args.baud, stop)
    app = create_app(receiver)
    app.config["DEMO"] = args.demo
    try:
        app.run(host=args.host, port=args.port, use_reloader=False, debug=False)
    finally:
        stop.set()


if __name__ == "__main__":
    main()
