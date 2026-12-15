import unittest
from datetime import datetime, timezone

from navigation.gps import Receiver


def sentence(payload):
    checksum = 0
    for byte in payload.encode("ascii"):
        checksum ^= byte
    return f"${payload}*{checksum:02X}\r\n".encode("ascii")


NOW = datetime(2026, 12, 14, 19, 15, 21, tzinfo=timezone.utc).timestamp()


def gga(quality=4, time="191521.00", *, lat="3252.8280", lon="11714.2500", correction_age=1.1):
    return sentence(f"GNGGA,{time},{lat},N,{lon},W,{quality},14,0.8,12,M,0,M,{correction_age},0001")


RIDGE_WALK = gga(lat="3252.722972", lon="11714.44410")


class ReceiverTests(unittest.TestCase):
    def test_delayed_packets_cannot_replace_a_newer_position(self):
        gps = Receiver(clock=lambda: NOW)
        gps.feed(RIDGE_WALK)
        start = gps.position()["coordinates"]
        gps.feed(gga(time="191520"))
        self.assertEqual(gps.position()["coordinates"], start)
        gps.feed(gga(0))
        self.assertIsNone(gps.position()["coordinates"])

    def test_fragmented_gga_supplies_latest_position(self):
        receiver = Receiver(clock=lambda: NOW)
        receiver.feed(b"noise" + gga()[:12])
        self.assertIsNone(receiver.position()["coordinates"])
        receiver.feed(gga()[12:])
        fix = receiver.position()
        self.assertAlmostEqual(fix["coordinates"][0], -117.2375)
        self.assertAlmostEqual(fix["coordinates"][1], 32.880467, places=6)
        self.assertEqual(fix["fix"], "RTK fixed")
        self.assertEqual(fix["satellites"], 14)
        self.assertTrue(fix["ready"])

    def test_checksums_do_not_make_malformed_coordinates_valid(self):
        for lat, lon in (
            ("3252.722972", "11674.44410"),
            ("3272", "11714.4"),
            ("3252.7", "1714.4"),
            ("352.7", "11714.4"),
        ):
            with self.subTest(lat=lat, lon=lon):
                gps = Receiver(clock=lambda: NOW)
                gps.feed(gga())
                gps.feed(gga(lat=lat, lon=lon))
                self.assertFalse(gps.position()["ready"])
                self.assertIsNone(gps.position()["coordinates"])

    def test_only_a_current_fixed_solution_is_usable(self):
        now = [NOW]
        gps = Receiver(clock=lambda: now[0])
        gps.feed(gga(time="191201.00"))
        self.assertFalse(gps.position()["ready"])
        gps.feed(gga().replace(b"3252", b"3272"))
        self.assertFalse(gps.position()["ready"])
        gps.feed(gga())
        self.assertTrue(gps.position()["ready"])
        gps.feed(gga(5))
        self.assertFalse(gps.position()["ready"])
        self.assertIsNotNone(gps.position()["coordinates"])
        gps.feed(gga(0))
        self.assertIsNone(gps.position()["coordinates"])
        gps.feed(gga())
        now[0] += 10
        self.assertFalse(gps.position()["ready"])
        self.assertIsNone(gps.position()["coordinates"])

    def test_loss_of_input_expires_the_fix_even_when_host_clock_adjusts(self):
        received = [100.0]
        gps = Receiver(clock=lambda: NOW, monotonic=lambda: received[0])
        gps.feed(gga())
        self.assertTrue(gps.position()["ready"])
        received[0] += 4
        self.assertEqual(gps.position()["fix"], "Stale GPS")
        self.assertIsNone(gps.position()["coordinates"])

    def fusion_sample(self):
        try:
            from fusion_engine_client.messages import (
                PoseMessage,
                SolutionType,
                Timestamp,
            )
            from fusion_engine_client.parsers import FusionEngineEncoder
        except ImportError:
            self.skipTest("Optional fusion-engine-client not installed")
        gps = Receiver(clock=lambda: NOW, protocol="fusion")
        msg = PoseMessage()
        msg.gps_time = Timestamp.from_datetime(datetime.fromtimestamp(NOW, timezone.utc))
        msg.p1_time = Timestamp(10.0)
        msg.solution_type = SolutionType.RTKFixed
        msg.lla_deg[:] = [32.88, -117.24, 12]
        msg.position_std_enu_m[:] = [0.03, 0.04, 0.08]
        return gps, msg, FusionEngineEncoder()

    def test_point_one_binary_positions_use_gps_time_and_reported_uncertainty(self):
        gps, msg, encoder = self.fusion_sample()
        gps.feed(encoder.encode_message(msg))
        self.assertTrue(gps.position()["ready"])
        self.assertEqual(gps.position()["coordinates"], [-117.24, 32.88])
        msg.position_std_enu_m[0] = 5
        gps.feed(encoder.encode_message(msg))
        self.assertFalse(gps.position()["ready"])

    def test_fusion_correction_age_applies_to_matching_pose_only(self):
        gps, msg, encoder = self.fusion_sample()
        from fusion_engine_client.messages import GNSSInfoMessage, Timestamp

        info = GNSSInfoMessage()
        info.corrections_age_sec = 20.0
        gps.feed(encoder.encode_message(msg))
        info.p1_time = Timestamp(9.0)
        gps.feed(encoder.encode_message(info))
        self.assertTrue(gps.position()["ready"])
        info.p1_time = msg.p1_time
        gps.feed(encoder.encode_message(info))
        self.assertFalse(gps.position()["ready"])
        self.assertEqual(gps.position()["issue"], "Corrections expired")

    def test_gga_corrections_and_matching_gst_can_withhold_a_bad_fix(self):
        gps = Receiver(clock=lambda: NOW)
        gps.feed(gga())
        gps.feed(sentence("GNGST,191521.00,1,0,0,0,2.0,1.5,3"))
        self.assertEqual(gps.position()["error_m"], 2.5)
        self.assertFalse(gps.position()["ready"])
        gps.feed(gga(time="191521.50", correction_age=58))
        self.assertFalse(gps.position()["ready"])

    def test_serial_reader_only_reads_the_explicit_port_and_stops(self):
        from threading import Event
        from unittest.mock import patch

        from navigation.gps import listen

        gps = Receiver(clock=lambda: NOW)
        received = Event()
        finish = Event()

        def stream(size):
            if not received.is_set():
                received.set()
                return gga()
            finish.wait(2)
            return b""

        with patch("serial.Serial") as serial:
            device = serial.return_value.__enter__.return_value
            device.in_waiting = 128
            device.read.side_effect = stream
            worker = listen(gps, "COM17", 115200, finish)
            try:
                self.assertTrue(received.wait(2))
            finally:
                finish.set()
                worker.join(3)
            self.assertFalse(worker.is_alive())
            self.assertTrue(gps.position()["ready"])
            serial.assert_called_once_with("COM17", 115200, timeout=0.5)
            device.write.assert_not_called()
