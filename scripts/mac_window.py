"""Native macOS controls for the PiPER bench and its standard 70 mm gripper."""

from math import radians

from piper_sdk import C_PiperForwardKinematics
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from scripts.candlelight import CandleLight, devices
from scripts.mac_arm import LIMITS, ArmSession


class MacWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.session = None
        self.was_ready = False
        self.fk = C_PiperForwardKinematics()
        self.setWindowTitle("PiPER SDK UI · macOS")
        root = QVBoxLayout(self)
        connection = QHBoxLayout()
        self.adapters = QComboBox()
        self.scan = QPushButton("查找适配器")
        self.scan.clicked.connect(self.discover)
        self.connect_button = QPushButton("连接")
        self.connect_button.clicked.connect(self.toggle_connection)
        for widget in (self.adapters, self.scan, self.connect_button):
            connection.addWidget(widget)
        root.addLayout(connection)

        feedback = QGroupBox("实时反馈")
        grid = QGridLayout(feedback)
        for column, title in enumerate(("关节", "角度", "驱动", "可用角度范围")):
            grid.addWidget(QLabel(title), 0, column)
        self.rows = []
        for i in range(6):
            labels = [QLabel("—") for _ in range(3)]
            grid.addWidget(QLabel(f"J{i + 1}"), i + 1, 0)
            for column, label in enumerate(labels, 1):
                grid.addWidget(label, i + 1, column)
            self.rows.append(labels)
        self.feedback = QLabel()
        grid.addWidget(self.feedback, 7, 0, 1, 4)
        root.addWidget(feedback)

        control = QGroupBox("手动控制")
        panel = QGridLayout(control)
        self.buttons = {}
        controls = QHBoxLayout()
        for key, label, prompt in (
            ("standby", "待机", "请支撑好机械臂。从示教切换时，请确认已置于规定零位且示教灯已熄灭。切换到待机？"),
            ("enable", "使能六轴", None),
            ("disable", "失能六轴", "失能后机械臂可能下落。已支撑机械臂并继续？"),
            ("stop", "停止", None),
            ("reset", "复位", "复位可能释放电机。已支撑机械臂并继续？"),
        ):
            controls.addWidget(self.action(key, label, prompt))
        panel.addLayout(controls, 0, 0, 1, 4)
        self.joint = QComboBox()
        self.joint.addItems([f"J{i}" for i in range(1, 7)])
        self.joint.currentIndexChanged.connect(self.seed_joint)
        self.target = QDoubleSpinBox()
        self.target.setRange(-360, 360)
        self.target.setDecimals(3)
        self.target.setSuffix(" °")
        self.speed = QSpinBox()
        self.speed.setRange(1, 100)
        self.speed.setValue(5)
        self.speed.setSuffix(" %")
        for col, label in enumerate(("关节", "目标角度", "速度")):
            panel.addWidget(QLabel(label), 1, col)
        panel.addWidget(self.joint, 2, 0)
        panel.addWidget(self.target, 2, 1)
        panel.addWidget(self.speed, 2, 2)
        panel.addWidget(self.action("move", "发送关节目标"), 2, 3)
        panel.addWidget(
            self.action("home", "六轴回零", "将以所选速度移动全部六轴至 0°。继续？"), 3, 3
        )
        self.width = QDoubleSpinBox()
        self.width.setRange(0, 70)
        self.width.setDecimals(2)
        self.width.setSuffix(" mm")
        panel.addWidget(QLabel("夹爪目标开度"), 4, 0)
        panel.addWidget(self.width, 4, 1)
        panel.addWidget(self.action("grip", "发送夹爪目标"), 4, 2)
        panel.addWidget(
            self.action("release_gripper", "夹爪失能 / 清错", "夹持物可能掉落，继续？"), 4, 3
        )
        panel.addWidget(self.action("query_limits", "读取六轴电机限位"), 5, 0, 1, 2)
        tabs = QTabWidget()
        tabs.addTab(control, "控制")
        diagnostics = QWidget()
        detail = QVBoxLayout(diagnostics)
        self.diagnostics = QLabel()
        self.diagnostics.setTextInteractionFlags(Qt.TextSelectableByMouse)
        detail.addWidget(self.diagnostics)
        detail.addWidget(self.action("query_diagnostics", "查询固件和六轴加速度"))
        tabs.addTab(diagnostics, "诊断")
        setup = QWidget()
        settings = QGridLayout(setup)
        self.role = QComboBox()
        self.role.addItems(["运动输出臂（从臂）", "示教输入臂（主臂）"])
        settings.addWidget(self.role, 0, 0)
        settings.addWidget(
            self.action("set_role", "写入主从配置", "将写入所选主从角色，继续？"), 0, 1
        )
        settings.addWidget(
            self.action(
                "restore_limits", "恢复电机默认限位", "将覆盖六轴的角度、速度和加速度限制，继续？"
            ),
            1,
            0,
        )
        settings.addWidget(
            self.action(
                "zero_gripper", "设置夹爪零点", "确认夹爪位于正确的机械零位并将其设为零点？"
            ),
            1,
            1,
        )
        self.mount = QComboBox()
        self.mount.addItems(["水平正装", "左侧装", "右侧装"])
        settings.addWidget(self.mount, 2, 0)
        settings.addWidget(
            self.action("set_mount", "写入安装方向", "将写入安装方向并切换到 CAN 位置控制模式。确认安装方向正确？"), 2, 1
        )
        self.zero_motor = QComboBox()
        self.zero_motor.addItem("选择要标定的关节")
        for motor in range(1, 7):
            self.zero_motor.addItem(f"J{motor}", motor)
        settings.addWidget(self.zero_motor, 3, 0)
        settings.addWidget(self.action("zero_joint", "写入关节零点"), 3, 1)
        self.zero_feedback = QLabel()
        self.zero_feedback.setWordWrap(True)
        settings.addWidget(self.zero_feedback, 4, 0, 1, 2)
        self.zero_motor.currentIndexChanged.connect(self.refresh)
        self.config_note = QLabel("写入配置前，请支撑机械臂并失能六轴。设置夹爪零点还需失能夹爪。")
        self.config_note.setWordWrap(True)
        settings.addWidget(self.config_note, 5, 0, 1, 2)
        tabs.addTab(setup, "配置")
        root.addWidget(tabs)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.PlainText)
        root.addWidget(self.status)
        root.addWidget(self.notice)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(100)
        self.refresh()
        self.discover()

    def action(self, key, label, prompt=None):
        button = QPushButton(label)
        button.clicked.connect(lambda: self.perform(key, prompt))
        self.buttons[key] = button
        return button

    def discover(self):
        self.adapters.clear()
        try:
            for dev in devices():
                self.adapters.addItem(f"candleLight · USB {dev.bus}/{dev.address}", dev)
            self.notice.setText(
                "" if self.adapters.count() else "未发现 candleLight（1d50:606f）。"
            )
        except Exception as exc:
            self.notice.setText(str(exc))
        self.refresh()

    def toggle_connection(self):
        if self.session:
            self.disconnect()
            self.notice.clear()
        else:
            dev = self.adapters.currentData()
            if dev is None:
                return
            try:
                self.session = ArmSession(CandleLight(dev))
                self.session.query_limits()
                self.notice.clear()
            except Exception as exc:
                self.notice.setText(f"连接失败：{exc}")
        self.refresh()

    def disconnect(self):
        if self.session:
            self.session.close()
            self.session = None
        self.was_ready = False
        self.zero_motor.setCurrentIndex(0)

    def seed_joint(self):
        if self.session:
            angles = self.session.snapshot()["angles"]
            if angles is not None:
                self.target.setValue(angles[self.joint.currentIndex()] / 1000)

    def confirm_joint_zero(self):
        session = self.session
        motor = self.zero_motor.currentData()
        if motor is None:
            return
        data = session.snapshot()
        if data["zero_blocker"]:
            raise ValueError(data["zero_blocker"])
        angle = data["angles"][motor - 1]
        prompt = (
            f"J{motor} 当前反馈为 {angle / 1000:.3f}°。写入将更改这个关节的零点，影响后续运动。\n\n"
            f"请确认机械臂已支撑，J{motor} 已按本型号的单关节标定要求摆到参考位置并保持静止。"
            f"确认写入 J{motor} 零点？"
        )
        answer = QMessageBox.question(
            self, f"写入 J{motor} 零点", prompt, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer == QMessageBox.Yes and self.session is session:
            session.zero_joint(motor, angle)
            self.notice.clear()

    def perform(self, key, prompt):
        if not self.session:
            return
        if (
            prompt
            and QMessageBox.question(
                self,
                self.buttons[key].text(),
                prompt,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        try:
            if key == "zero_joint":
                self.confirm_joint_zero()
                self.refresh()
                return
            if key == "move":
                self.session.move(
                    self.joint.currentIndex(), round(self.target.value() * 1000), self.speed.value()
                )
            elif key == "home":
                self.session.move(None, 0, self.speed.value())
            elif key == "set_mount":
                self.session.set_mount(self.mount.currentIndex() + 1)
            elif key == "set_role":
                self.session.set_role(self.role.currentIndex() == 1)
            elif key == "grip":
                self.session.grip(round(self.width.value() * 1000))
            else:
                getattr(self.session, key)()
            self.notice.setText(f"已发送「{self.buttons[key].text()}」")
        except Exception as exc:
            self.notice.setText(str(exc))
        self.refresh()

    def refresh(self):
        data = self.session.snapshot() if self.session else {}
        connected = self.session is not None
        online = connected and not data.get("error")
        ready = data.get("ready", False)
        self.adapters.setEnabled(not connected)
        self.scan.setEnabled(not connected)
        self.connect_button.setEnabled(connected or self.adapters.count() > 0)
        self.connect_button.setText("断开" if connected else "连接")
        gripper = data.get("gripper")
        angles = data.get("angles")
        drives = data.get("drives")
        hw_limits = data.get("limits", {})
        for i, (angle, drive, limits) in enumerate(self.rows):
            angle.setText("—" if angles is None else f"{angles[i] / 1000:.3f}°")
            drive.setText(
                "—"
                if drives is None
                else ("已使能" if drives[i] & 0x40 else "失能") + f" (0x{drives[i]:02X})"
            )
            lo, hi = LIMITS[i]
            origin = "SDK"
            if i + 1 in hw_limits:
                hw_lo, hw_hi = hw_limits[i + 1]
                lo, hi = max(lo, hw_lo), min(hi, hw_hi)
                origin = "SDK ∩ 电机"
            outside = angles is not None and not lo <= angles[i] <= hi
            limits.setText(
                f"{lo / 1000:g} … {hi / 1000:g}°  ({origin})" + ("  越限" if outside else "")
            )
        system = data.get("status")
        status_text = f"{system[0]} · {system[1]} · 0x{system[2]:04X}" if system else "—"
        width_text = f"{gripper[0] / 1000:.3f} mm (0x{gripper[1]:02X})" if gripper else "—"
        self.feedback.setText(f"模式 / 状态 / 错误　{status_text}　　 夹爪反馈　{width_text}")
        standby_blocker = data.get("standby_blocker", "请先连接机械臂")
        self.buttons["standby"].setEnabled(not standby_blocker)
        self.buttons["standby"].setToolTip(standby_blocker or "切换控制模式至 STANDBY")
        self.buttons["enable"].setEnabled(
            online and not data.get("blocker") and not ready and not data.get("pending")
        )
        for key in ("disable", "stop", "release_gripper"):
            self.buttons[key].setEnabled(connected)
        for key in ("reset", "query_limits", "query_diagnostics"):
            self.buttons[key].setEnabled(online)
        configurable = (
            online and bool(system) and not data.get("standby_pending")
            and drives is not None and not any(v & 0x40 for v in drives)
        )
        for key in ("set_role", "restore_limits", "set_mount"):
            self.buttons[key].setEnabled(configurable)
        self.buttons["zero_gripper"].setEnabled(
            configurable and gripper is not None and not (gripper[1] & 0x40)
        )
        zero_blocker = data.get("zero_blocker", "请先连接机械臂")
        self.buttons["zero_joint"].setEnabled(
            not zero_blocker and self.zero_motor.currentData() is not None
        )
        self.buttons["zero_joint"].setToolTip(zero_blocker)
        self.zero_feedback.setText(data.get("zero_result") or zero_blocker)
        pose = data.get("pose")
        pose_text = "—" if pose is None else " / ".join(f"{value:.2f}" for value in pose)
        lines = [
            f"固件　{data.get('firmware') or '—'}",
            "末端 X/Y/Z (mm) · RX/RY/RZ (°)　" + pose_text,
            "六轴正解与电机限值",
        ]
        fk = self.fk.CalFK([radians(v / 1000) for v in angles]) if angles else None
        for i in range(1, 7):
            speed = data.get("max_speed", {}).get(i)
            acc = data.get("max_acc", {}).get(i)
            speed_text = "—" if speed is None else f"{speed * 0.001:g}"
            acc_text = "—" if acc is None else f"{acc * 0.001:g}"
            xyzrpy = "—" if fk is None else " / ".join(f"{v:.1f}" for v in fk[i - 1])
            lines.append(f"J{i}　{xyzrpy}　　 {speed_text} rad/s · {acc_text} rad/s²")
        self.diagnostics.setText("\n".join(lines))
        for key in ("move", "home"):
            self.buttons[key].setEnabled(ready)
        grip_ready = ready and gripper is not None and not (gripper[1] & 0x3F)
        self.buttons["grip"].setEnabled(grip_ready)
        for widget in (self.joint, self.target, self.speed):
            widget.setEnabled(ready)
        # Require an explicit width after feedback loss, including a late gripper attachment.
        if grip_ready and not self.width.isEnabled():
            self.width.setValue(abs(gripper[0]) / 1000)
        self.width.setEnabled(grip_ready)
        if ready and not self.was_ready:
            self.seed_joint()
        self.was_ready = ready
        state = "已断开"
        if connected:
            state = data["blocker"] or (
                "手动控制已就绪"
                if ready
                else ("等待六轴使能反馈" if data["pending"] else "反馈正常，可使能")
            )
        self.status.setText(state)

    def closeEvent(self, event):
        self.timer.stop()
        self.disconnect()
        event.accept()
