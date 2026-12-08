import os
import struct
import time
import unittest
import uuid
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import can
from PyQt5.QtWidgets import QApplication, QMessageBox, QTabWidget

from scripts.mac_arm import DRIVES, JOINTS, ArmSession
from scripts.mac_window import MacWindow

ANGLES = (11235, 20000, -31001, -42002, 19999, 6099)


def wait_until(condition):
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.002)
    raise AssertionError("timed out waiting for feedback")


class MacControlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        channel = str(uuid.uuid4())
        self.peer = can.Bus(interface="virtual", channel=channel)
        self.addCleanup(self.peer.shutdown)
        self.session = ArmSession(can.Bus(interface="virtual", channel=channel))
        self.addCleanup(self.session.close)

    def inject(self, cid, data):
        self.peer.send(can.Message(arbitration_id=cid, is_extended_id=False, data=data))

    def received(self):
        frame = self.peer.recv(0.1)
        self.assertIsNotNone(frame)
        return frame.arbitration_id, bytes(frame.data)

    def seed(self, angles=ANGLES, drives=0, mode=0):
        for cid, a, b in zip(JOINTS, angles[::2], angles[1::2]):
            self.inject(cid, struct.pack(">ii", a, b))
        self.inject(0x2A1, bytes([mode]) + bytes(7))
        self.inject(0x2A8, struct.pack(">ihBB", 35000, 100, 0, 0))
        for i, cid in enumerate(DRIVES, 1):
            self.inject(cid, bytes(5) + bytes([drives, 0, 0]))
            self.inject(0x473, struct.pack(">BhhHB", i, 1800, -1800, 2000, 0))
        wait_until(
            lambda: (
                self.session.snapshot()["angles"] == angles
                and self.session.snapshot()["drives"] == (drives,) * 6
                and len(self.session.snapshot()["limits"]) == 6
            )
        )

    def enable(self):
        self.seed()
        self.session.enable()
        self.assertEqual(self.received(), (0x471, bytes.fromhex("0702000000000000")))
        self.assertFalse(self.session.snapshot()["ready"])
        self.seed(drives=64)
        wait_until(lambda: self.session.snapshot()["ready"])

    def test_joint_targets_and_gripper(self):
        self.enable()
        self.session.move(2, -12345, 5)
        self.assertEqual(self.received(), (0x151, bytes.fromhex("0101050000000000")))
        for cid, a, b in (
            (0x155, ANGLES[0], ANGLES[1]),
            (0x156, -12345, ANGLES[3]),
            (0x157, ANGLES[4], ANGLES[5]),
        ):
            self.assertEqual(self.received(), (cid, struct.pack(">ii", a, b)))
        self.session.grip(25000)
        self.assertEqual(self.received(), (0x159, struct.pack(">ihBB", 25000, 1000, 1, 0)))
        self.assertIsNone(self.peer.recv(0))

    def test_move_is_explicit_and_bounds_are_checked(self):
        self.enable()
        for args in ((0, 200000, 5), (4, 0, 0), (6, 1, 10)):
            with self.assertRaises(ValueError):
                self.session.move(*args)
        self.assertIsNone(self.peer.recv(0))
        self.session.move(None, 0, 4)
        self.assertEqual(self.received()[0], 0x151)
        for cid in (0x155, 0x156, 0x157):
            self.assertEqual(self.received(), (cid, bytes(8)))

    def test_stale_or_faulted_feedback_revokes_control(self):
        self.enable()
        with patch("scripts.mac_arm.FRESH", 0):
            self.assertIsNone(self.session.snapshot()["angles"])
            with self.assertRaises(ValueError):
                self.session.move(0, 0, 1)
        self.seed(drives=64)
        self.assertFalse(self.session.snapshot()["ready"])
        self.assertIsNone(self.peer.recv(0))
        self.session.enable()
        self.received()
        self.seed(drives=64)
        wait_until(lambda: self.session.snapshot()["ready"])
        self.inject(0x2A1, bytes.fromhex("0107000000000000"))
        wait_until(lambda: "COLLISION_OCCURRED" in self.session.snapshot()["blocker"])
        self.assertFalse(self.session.snapshot()["ready"])

    def test_limits_and_teaching_mode(self):
        self.seed(mode=2)
        with self.assertRaisesRegex(ValueError, "TEACHING_MODE"):
            self.session.enable()
        self.seed(angles=(11235, -2038, *ANGLES[2:]))
        with self.assertRaisesRegex(ValueError, "J2"):
            self.session.enable()
        self.assertIsNone(self.peer.recv(0))
        self.seed()
        self.inject(0x473, struct.pack(">BhhHB", 1, 100, -100, 2000, 0))
        wait_until(lambda: "J1" in self.session.snapshot()["blocker"])
        with self.assertRaisesRegex(ValueError, "J1"):
            self.session.enable()

    def test_standby_after_teaching_from_control_tab(self):
        with patch("scripts.mac_window.devices", return_value=[]):
            window = MacWindow()
        self.addCleanup(window.close)
        button = window.buttons["standby"]
        self.assertFalse(button.isEnabled())
        window.session = self.session
        self.seed(mode=2, drives=0x40)
        # Actual 0x2A1 captured during the bench recording.
        self.inject(0x2A1, bytes.fromhex("0200010100000000"))
        wait_until(lambda: "录制中" in self.session.snapshot()["standby_blocker"])
        window.refresh()
        self.assertFalse(button.isEnabled())
        self.assertIn("结束录制", window.status.text())
        with self.assertRaisesRegex(ValueError, "录制"):
            self.session.standby()
        self.inject(0x2A1, bytes.fromhex("0200010200000000"))
        wait_until(lambda: not self.session.snapshot()["standby_blocker"])
        window.refresh()
        self.assertTrue(button.isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            button.click()
        self.assertIsNone(self.peer.recv(0))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            button.click()
        self.assertEqual(self.received(), (0x151, bytes.fromhex("0001000000000000")))
        self.assertFalse(button.isEnabled())
        self.assertIn("等待控制器", window.status.text())
        self.inject(0x2A1, bytes.fromhex("0000010200000000"))
        wait_until(lambda: not self.session.snapshot()["standby_pending"])
        window.refresh()
        self.assertIn("STANDBY", window.feedback.text())
        self.assertFalse(button.isEnabled())
        self.assertTrue(window.buttons["enable"].isEnabled())
        self.assertFalse(window.buttons["home"].isEnabled())
        self.assertIsNone(self.peer.recv(0))

    def test_standby_blocks_stale_feedback_faults_and_playback(self):
        self.seed(mode=2)
        with patch("scripts.mac_arm.FRESH", 0), self.assertRaisesRegex(ValueError, "反馈"):
            self.session.standby()
        for raw, reason in (
            ("0200010300000000", "回放"),
            ("0200010400000000", "回放"),
            ("0201010000000000", "EMERGENCY_STOP"),
            ("0200010000000100", "0x0100"),
        ):
            self.inject(0x2A1, bytes.fromhex(raw))
            wait_until(lambda: reason in self.session.snapshot()["standby_blocker"])
            with self.assertRaisesRegex(ValueError, reason):
                self.session.standby()
        self.assertIsNone(self.peer.recv(0))

    def test_standby_drops_motion_permission_and_allows_explicit_retry(self):
        self.enable()
        self.inject(0x2A1, bytes.fromhex("0100010000000000"))
        wait_until(lambda: self.session.snapshot()["status"][0] == "CAN_CTRL")
        self.session.standby()
        self.assertEqual(self.received()[0], 0x151)
        self.assertFalse(self.session.snapshot()["ready"])
        with self.assertRaisesRegex(ValueError, "等待"):
            self.session.standby()
        with patch("scripts.mac_arm.STANDBY_TIMEOUT", 0):
            with self.assertRaisesRegex(ValueError, "尚未收到"):
                self.session.enable()
            with self.assertRaisesRegex(ValueError, "尚未收到"):
                self.session.move(None, 0, 5)
            self.session.standby()
            self.assertEqual(self.received(), (0x151, bytes.fromhex("0001000000000000")))
        self.session.stop()
        self.assertEqual(self.received()[0], 0x150)
        self.assertFalse(self.session.snapshot()["standby_pending"])
        self.assertIsNone(self.peer.recv(0))

    def test_query_and_configuration(self):
        self.session.query_limits()
        for motor in range(1, 7):
            self.assertEqual(self.received(), (0x472, bytes([motor, 1]) + bytes(6)))
        self.session.query_diagnostics()
        for motor in range(1, 7):
            self.assertEqual(self.received(), (0x472, bytes([motor, 2]) + bytes(6)))
        self.assertEqual(self.received(), (0x4AF, bytes([1]) + bytes(7)))
        self.inject(0x4AF, b"xxxxxxS-")
        self.inject(0x4AF, b"V1.8-9")
        wait_until(lambda: self.session.snapshot()["firmware"] == "S-V1.8-9")
        self.seed()
        self.session.set_role(False)
        self.assertEqual(self.received(), (0x470, bytes([0xFC]) + bytes(7)))
        self.session.set_mount(2)
        self.assertEqual(self.received(), (0x151, bytes.fromhex("0101000000020000")))
        self.session.reset()
        self.assertEqual(self.received(), (0x150, bytes([2]) + bytes(7)))
        self.session.zero_gripper()
        self.assertEqual(self.received(), (0x159, bytes(7) + bytes([0xAE])))
        self.session.restore_limits()
        self.assertEqual(self.received()[0], 0x477)
        with self.assertRaisesRegex(ValueError, "限位"):
            self.session.enable()
        self.seed(drives=64)
        with self.assertRaises(ValueError):
            self.session.set_role(True)
        self.assertIsNone(self.peer.recv(0))

    def test_zero_joint_ids_and_device_response(self):
        self.seed()
        for motor in range(1, 7):
            with self.subTest(motor=motor):
                self.session.zero_joint(motor, ANGLES[motor - 1])
                self.assertEqual(self.received(), (0x475, bytes([motor, 0xAE, 0, 0x7F, 0xFF, 0, 0, 0])))
                self.inject(0x476, bytes([0x75, 1]) + bytes(6))
                wait_until(lambda: f"已确认 J{motor}" in self.session.snapshot()["zero_result"])
                self.assertIsNone(self.session.snapshot()["angles"])
                self.seed()
        for motor in (0, 7, -1, True, 4.0):
            with self.assertRaises(ValueError):
                self.session.zero_joint(motor, 0)
        self.assertIsNone(self.peer.recv(0))

    def test_zero_joint_timeout_failure_and_guards(self):
        self.seed()
        with patch("scripts.mac_arm.FRESH", 0), self.assertRaisesRegex(ValueError, "反馈"):
            self.session.zero_joint(4, ANGLES[3])
        self.session.enable()
        self.received()
        with self.assertRaisesRegex(ValueError, "失能"):
            self.session.zero_joint(4, ANGLES[3])
        self.session.disable()
        self.received()
        for flags in (0x40, 0x20):
            self.seed(drives=flags)
            with self.assertRaisesRegex(ValueError, "失能"):
                self.session.zero_joint(4, ANGLES[3])
        self.seed(mode=7)
        with self.assertRaisesRegex(ValueError, "模式"):
            self.session.zero_joint(4, ANGLES[3])
        self.seed()
        self.inject(0x2A1, bytes.fromhex("0007000000000000"))
        wait_until(lambda: "COLLISION" in self.session.snapshot()["zero_blocker"])
        with self.assertRaisesRegex(ValueError, "COLLISION"):
            self.session.zero_joint(4, ANGLES[3])
        self.assertIsNone(self.peer.recv(0))
        self.seed()
        wait_until(lambda: not self.session.snapshot()["zero_blocker"])
        self.session.zero_joint(4, ANGLES[3])
        self.received()
        self.inject(0x476, bytes.fromhex("7101000000000000"))
        wait_until(lambda: 0x476 in self.session.seen)
        with patch("scripts.mac_arm.ZERO_REPLY_TIMEOUT", 0):
            self.assertIn("结果未知", self.session.snapshot()["zero_result"])
            with self.assertRaisesRegex(ValueError, "结果未知"):
                self.session.zero_joint(5, ANGLES[4])
            with self.assertRaisesRegex(ValueError, "结果未知"):
                self.session.enable()
        self.inject(0x476, bytes.fromhex("7500000000000000"))
        wait_until(lambda: "未确认 J4" in self.session.snapshot()["zero_result"])
        self.assertIsNone(self.peer.recv(0))

    def test_ui_writes_only_confirmed_stationary_joint(self):
        with patch("scripts.mac_window.devices", return_value=[]):
            window = MacWindow()
        self.addCleanup(window.close)
        window.session = self.session
        tabs = window.findChild(QTabWidget)
        tabs.setCurrentIndex(tabs.count() - 1)
        self.assertEqual(tabs.tabText(tabs.currentIndex()), "配置")
        angles = (-7445, -2396, 2324, -106685, -66096, 6008)
        self.seed(angles=angles)
        self.inject(0x2A1, bytes.fromhex("0001000000000000"))
        wait_until(lambda: self.session.snapshot()["status"][1] == "EMERGENCY_STOP")
        window.refresh()
        button = window.buttons["zero_joint"]
        self.assertFalse(button.isEnabled())
        window.zero_motor.setCurrentIndex(window.zero_motor.findText("J4"))
        self.assertTrue(button.isEnabled())
        self.assertFalse(window.buttons["enable"].isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as confirm:
            button.click()
            self.assertIn("J4 当前反馈为 -106.685°", confirm.call_args.args[2])
            self.assertEqual(confirm.call_args.args[-1], QMessageBox.No)
        self.assertIsNone(self.peer.recv(0))

        def shift_joint(*args):
            self.seed(angles=(*angles[:3], -105000, *angles[4:]))
            return QMessageBox.Yes

        with patch.object(QMessageBox, "question", side_effect=shift_joint):
            button.click()
        self.assertIn("位置已变化", window.notice.text())
        self.assertIsNone(self.peer.recv(0))
        self.seed(angles=angles)
        self.inject(0x2A1, bytes.fromhex("0001000000000000"))
        wait_until(lambda: self.session.snapshot()["status"][1] == "EMERGENCY_STOP")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            button.click()
        self.assertEqual(self.received(), (0x475, bytes.fromhex("04ae007fff000000")))
        self.assertFalse(button.isEnabled())
        self.assertIn("等待控制器", window.zero_feedback.text())
        self.inject(0x476, bytes.fromhex("7501000000000000"))
        wait_until(lambda: "已确认 J4" in self.session.snapshot()["zero_result"])
        self.inject(0x2A6, struct.pack(">ii", angles[2], 12))
        wait_until(lambda: self.session.snapshot()["angles"] == (*angles[:3], 12, *angles[4:]))
        window.refresh()
        self.assertEqual(window.rows[3][0].text(), "0.012°")
        self.assertIn("已确认 J4", window.zero_feedback.text())
        self.assertIsNone(self.peer.recv(0))
        window.toggle_connection()
        self.assertIsNone(window.zero_motor.currentData())
        self.assertFalse(button.isEnabled())

    def test_stop_disable_reset_and_partial_write(self):
        self.enable()
        real_send = self.session.bus.send

        def failing_send(frame):
            if frame.arbitration_id == 0x156:
                raise OSError("unplugged")
            real_send(frame)

        with patch.object(self.session.bus, "send", side_effect=failing_send):
            with self.assertRaises(ConnectionError):
                self.session.move(0, 1, 5)
        self.assertFalse(self.session.snapshot()["ready"])
        self.assertEqual([self.received()[0] for _ in range(2)], [0x151, 0x155])
        self.session.stop()
        self.assertEqual(self.received(), (0x150, bytes([1]) + bytes(7)))
        self.session.disable()
        self.assertEqual(self.received(), (0x471, bytes([7, 1]) + bytes(6)))
        self.session.release_gripper()
        self.assertEqual(self.received(), (0x159, bytes(6) + bytes([2, 0])))
        with self.assertRaises(ConnectionError):
            self.session.reset()

    def test_ui_connection_edit_and_reconnection(self):
        with patch("scripts.mac_window.devices", return_value=[]):
            window = MacWindow()
        self.addCleanup(window.close)
        self.assertFalse(window.buttons["move"].isEnabled())
        self.assertIsNone(self.peer.recv(0))
        self.seed()
        window.session = self.session
        window.refresh()
        window.buttons["enable"].click()
        self.assertEqual(self.received()[0], 0x471)
        self.seed(drives=64)
        wait_until(lambda: self.session.snapshot()["ready"])
        window.refresh()
        window.joint.setCurrentIndex(3)
        self.assertEqual(window.target.value(), ANGLES[3] / 1000)
        window.target.setValue(-30.125)
        self.assertIsNone(self.peer.recv(0))
        window.buttons["move"].click()
        self.assertEqual([self.received()[0] for _ in range(4)], [0x151, 0x155, 0x156, 0x157])
        window.buttons["stop"].click()
        self.assertEqual(self.received()[0], 0x150)
        self.assertFalse(window.buttons["move"].isEnabled())
        window.toggle_connection()
        self.assertFalse(window.buttons["enable"].isEnabled())
        channel = str(uuid.uuid4())
        bus = can.Bus(interface="virtual", channel=channel)
        with can.Bus(interface="virtual", channel=channel) as new_peer:
            window.adapters.addItem("test", "fixture")
            with patch("scripts.mac_window.CandleLight", return_value=bus):
                window.toggle_connection()
            for motor in range(1, 7):
                frame = new_peer.recv(0.1)
                self.assertEqual((frame.arbitration_id, frame.data[:2]), (0x472, bytes([motor, 1])))
            self.assertFalse(window.buttons["move"].isEnabled())
            self.assertIsNone(new_peer.recv(0))


if __name__ == "__main__":
    unittest.main()
