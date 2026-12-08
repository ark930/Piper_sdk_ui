import struct
import unittest
from unittest.mock import Mock, patch

import can
import usb.core

from scripts.candlelight import CandleLight


class UsbTransportTest(unittest.TestCase):
    def setUp(self):
        self.device = Mock()
        for target in ("claim_interface", "release_interface", "dispose_resources"):
            patcher = patch("scripts.candlelight.usb.util." + target)
            setattr(self, target, patcher.start())
            self.addCleanup(patcher.stop)
        self.bitrate = patch("scripts.candlelight.GsUsb")
        self.driver = self.bitrate.start().return_value
        self.addCleanup(self.bitrate.stop)
        self.driver.set_bitrate.return_value = True

    def test_open_write_read_release(self):
        bus = CandleLight(self.device)
        self.driver.set_bitrate.assert_called_once_with(1_000_000)
        self.assertEqual(
            self.device.ctrl_transfer.call_args_list[-1].args[4], struct.pack("<II", 1, 0)
        )
        self.device.write.return_value = 20
        frame = can.Message(
            arbitration_id=0x472, data=bytes([1, 1]) + bytes(6), is_extended_id=False
        )
        bus.send(frame)
        out = self.device.write.call_args.args
        self.assertEqual(
            out, (2, struct.pack("<IIBBBB8s", 0, 0x472, 8, 0, 0, 0, bytes(frame.data)))
        )
        for echo, cid, size, channel, flags in [
            (0, 0x472, 8, 0, 0),
            (0xFFFFFFFF, 0x800002A1, 8, 0, 0),
            (0xFFFFFFFF, 0x2A1, 9, 0, 0),
            (0xFFFFFFFF, 0x2A1, 8, 1, 0),
            (0xFFFFFFFF, 0x2A1, 8, 0, 2),
        ]:
            self.device.read.return_value = struct.pack(
                "<IIBBBB8s", echo, cid, size, channel, flags, 0, bytes(8)
            )
            self.assertIsNone(bus.recv(0.05))
        self.device.read.return_value = struct.pack(
            "<IIBBBB8s", 0xFFFFFFFF, 0x2A1, 8, 0, 0, 0, bytes(range(8))
        )
        rx = bus.recv(0.05)
        self.assertEqual(
            (rx.arbitration_id, bytes(rx.data), rx.is_rx), (0x2A1, bytes(range(8)), True)
        )
        self.device.read.side_effect = usb.core.USBTimeoutError("timeout")
        self.assertIsNone(bus.recv(0.05))
        self.device.write.return_value = 12
        with self.assertRaisesRegex(OSError, "不完整"):
            bus.send(frame)
        bus.shutdown()
        self.release_interface.assert_called_once_with(self.device, 0)
        self.dispose_resources.assert_called_once_with(self.device)

    def test_failed_open_releases_interface(self):
        self.driver.set_bitrate.return_value = False
        with self.assertRaises(RuntimeError):
            CandleLight(self.device)
        self.release_interface.assert_called_once_with(self.device, 0)
        self.dispose_resources.assert_called_once_with(self.device)
