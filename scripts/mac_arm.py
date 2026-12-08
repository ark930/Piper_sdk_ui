"""One PiPER V2 session. The UI and receiver share a lock around feedback and TX."""

import math
import threading
import time

import can
from piper_sdk.piper_msgs.msg_v2 import (
    ArmMsgGripperCtrl,
    ArmMsgJointConfig,
    ArmMsgJointCtrl,
    ArmMsgMasterSlaveModeConfig,
    ArmMsgMotionCtrl_1,
    ArmMsgMotionCtrl_2,
    ArmMsgMotorEnableDisableConfig,
    ArmMsgParamEnquiryAndConfig,
    ArmMsgSearchMotorMaxAngleSpdAccLimit,
    PiperMessage,
)
from piper_sdk.piper_msgs.msg_v2 import (
    ArmMsgType as T,
)
from piper_sdk.piper_msgs.msg_v2.feedback.arm_feedback_status import ArmMsgFeedbackStatusEnum as Status
from piper_sdk.piper_param import C_PiperParamManager
from piper_sdk.protocol.protocol_v2 import C_PiperParserV2

JOINTS = (0x2A5, 0x2A6, 0x2A7)
DRIVES = tuple(range(0x261, 0x267))
REQUIRED = (0x2A1, *JOINTS, *DRIVES)
END_POSE = (0x2A2, 0x2A3, 0x2A4)
TRACKED = frozenset((*REQUIRED, *END_POSE, 0x2A8, 0x473, 0x476, 0x47C, 0x4AF))
FRESH = 0.5
STANDBY_TIMEOUT = 2.0
ZERO_REPLY_TIMEOUT = 2.0
ZERO_POSE_TOLERANCE = 500  # millidegrees, between opening and accepting the dialog
PARAMS = C_PiperParamManager().GetPiperParamOrigin()
# Millidegrees, rounded inward so a displayed endpoint is a valid SDK target.
LIMITS = tuple(
    (math.ceil(math.degrees(lo) * 1000), math.floor(math.degrees(hi) * 1000))
    for lo, hi in (PARAMS["joint_limit"][f"j{i}"] for i in range(1, 7))
)


class ArmSession:
    def __init__(self, bus):
        self.bus = bus
        self.lock = threading.RLock()
        self.codec = C_PiperParserV2()
        self.rx = PiperMessage()
        self.seen = {}
        self.motor_limits = {}
        self.max_speed = {}
        self.max_acc = {}
        self.firmware = bytearray()
        self.error = ""
        self.closed = False
        self.enable_request = None
        self.confirmed = False
        self.standby_request = None
        self.pending_zero = None  # (motor, send time); the 0x476 reply has no motor number
        self.zero_result = ""
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._receive, name="piper-mac-rx", daemon=True)
        self.thread.start()

    def _receive(self):
        try:
            while not self.done.is_set():
                frame = self.bus.recv(timeout=0.05)
                if frame is None or frame.arbitration_id not in TRACKED:
                    continue
                if (
                    not frame.is_rx
                    or frame.is_extended_id
                    or frame.is_remote_frame
                    or frame.is_error_frame
                    or frame.dlc != len(frame.data)
                    or (frame.dlc != 8 and frame.arbitration_id != 0x4AF)
                ):
                    continue
                now = time.monotonic()
                with self.lock:
                    if self.enable_request is not None and not self._fresh(REQUIRED, now):
                        self._disarm()
                    self.codec.DecodeMessage(frame, self.rx)
                    self.seen[frame.arbitration_id] = now
                    if (
                        frame.arbitration_id == 0x2A1
                        and self.standby_request is not None
                        and now >= self.standby_request
                        and self.rx.arm_status_msgs.ctrl_mode == Status.CtrlMode.STANDBY
                    ):
                        self.standby_request = None
                    elif frame.arbitration_id == 0x473:
                        reply = self.rx.arm_feedback_current_motor_angle_limit_max_spd
                        if 1 <= reply.motor_num <= 6:
                            self.motor_limits[reply.motor_num] = (
                                reply.min_angle_limit * 100,
                                reply.max_angle_limit * 100,
                            )
                            self.max_speed[reply.motor_num] = reply.max_joint_spd
                    elif frame.arbitration_id == 0x476 and self.pending_zero:
                        motor, sent = self.pending_zero
                        reply = self.rx.arm_feedback_resp_set_instruction
                        if now >= sent and reply.instruction_index == 0x75:
                            if reply.is_set_zero_successfully == 1:
                                self.zero_result = f"控制器已确认 J{motor} 零点写入，请核对该轴的实时角度。"
                            else:
                                self.zero_result = f"控制器未确认 J{motor} 零点写入成功（应答 0x{reply.is_set_zero_successfully:02X}）。"
                            self.seen.pop(JOINTS[(motor - 1) // 2], None)
                            self.pending_zero = None
                    elif frame.arbitration_id == 0x47C:
                        reply = self.rx.arm_feedback_current_motor_max_acc_limit
                        self.max_acc[reply.joint_motor_num] = reply.max_joint_acc
                    elif frame.arbitration_id == 0x4AF:
                        self.firmware.extend(frame.data)
                        del self.firmware[:-256]
                    if self.enable_request is not None:
                        self._update_permission(now)
        except Exception as exc:
            with self.lock:
                self.error = str(exc) or type(exc).__name__
                self._disarm()

    def _disarm(self):
        self.enable_request = None
        self.confirmed = False

    def _fresh(self, ids, now):
        return all(now - self.seen.get(cid, -math.inf) < FRESH for cid in ids)

    def _angles(self):
        return tuple(getattr(self.rx.arm_joint_feedback, f"joint_{i}") for i in range(1, 7))

    def _drives(self):
        return tuple(
            getattr(self.rx, f"arm_low_spd_feedback_{i}").foc_status_code for i in range(1, 7)
        )

    def _limit_error(self, angles):
        for i, (value, (lo, hi)) in enumerate(zip(angles, LIMITS), 1):
            if i in self.motor_limits:
                motor_lo, motor_hi = self.motor_limits[i]
                lo, hi = max(lo, motor_lo), min(hi, motor_hi)
            if not lo <= value <= hi:
                return f"J{i} {value / 1000:.3f}° 超出范围 [{lo / 1000:.3f}, {hi / 1000:.3f}]°"
        return ""

    def _blocker(self, now):
        if self.closed or self.error:
            return self.error or "连接已关闭"
        if self.pending_zero:
            return self._zero_reply_status(now)
        if self.standby_request is not None:
            return self._standby_wait(now)
        if not self._fresh(REQUIRED, now):
            return "等待完整的六轴角度、驱动器及机械臂状态反馈"
        status = self.rx.arm_status_msgs
        if not status.err_code and status.arm_status == Status.ArmStatus.NORMAL:
            teaching = self._teaching_blocker()
            if teaching:
                return teaching
            if status.ctrl_mode == Status.CtrlMode.TEACHING_MODE:
                return "TEACHING_MODE · 示教已结束，可点击「待机」"
        if status.arm_status or status.err_code or status.ctrl_mode not in (0, 1):
            return f"控制模式 {status.ctrl_mode.name}，状态 {status.arm_status.name}，错误 0x{status.err_code:04X}"
        if any(flags & ~0x40 for flags in self._drives()):
            return "驱动器报告保护或故障"
        return self._limit_error(self._angles()) or (
            "" if len(self.motor_limits) == 6 else "等待六轴电机限位回复，请点击读取限位重试"
        )

    def _update_permission(self, now):
        if self.enable_request is None:
            return
        if self._blocker(now):
            self._disarm()
        elif all(v & 0x40 for v in self._drives()) and all(
            self.seen[cid] >= self.enable_request for cid in DRIVES
        ):
            self.confirmed = True
        elif self.confirmed or now - self.enable_request >= 2:
            self._disarm()

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            self._update_permission(now)
            online = not (self.closed or self.error)
            gripper = self.rx.gripper_feedback
            status = self.rx.arm_status_msgs
            marker = self.firmware.find(b"S-V")
            firmware = (
                self.firmware[marker : marker + 8].rstrip(b"\0").decode("ascii", "replace")
                if marker >= 0 and len(self.firmware) >= marker + 8
                else None
            )
            pose = self.rx.arm_end_pose
            return dict(
                firmware=firmware,
                max_speed=dict(self.max_speed),
                max_acc=dict(self.max_acc),
                pose=tuple(
                    getattr(pose, axis + "_axis") / 1000
                    for axis in ("X", "Y", "Z", "RX", "RY", "RZ")
                )
                if online and self._fresh(END_POSE, now)
                else None,
                blocker=self._blocker(now),
                standby_blocker=self._standby_blocker(now),
                standby_pending=self.standby_request is not None,
                zero_blocker=self._zero_blocker(now),
                zero_result=self._zero_reply_status(now),
                ready=self.confirmed,
                error=self.error,
                pending=self.enable_request is not None and not self.confirmed,
                angles=self._angles() if online and self._fresh(JOINTS, now) else None,
                drives=self._drives() if online and self._fresh(DRIVES, now) else None,
                status=(status.ctrl_mode.name, status.arm_status.name, status.err_code)
                if online and self._fresh((0x2A1,), now)
                else None,
                gripper=(gripper.grippers_angle, gripper.status_code)
                if online and self._fresh((0x2A8,), now)
                else None,
                limits=dict(self.motor_limits),
            )

    def _emit(self, kind, *, protective=False, **fields):
        msg = PiperMessage(type_=kind, **fields)
        encoded = can.Message(is_extended_id=False)
        if not self.codec.EncodeMessage(msg, encoded):
            raise ValueError(f"SDK 无法编码 {kind}")
        frame = can.Message(
            arbitration_id=encoded.arbitration_id,
            is_extended_id=False,
            data=encoded.data,
            check=True,
        )
        self._send(frame, protective)

    def _send(self, frame, protective=False):
        if self.closed or (self.error and not protective):
            raise ConnectionError(self.error or "连接已关闭")
        try:
            self.bus.send(frame)
        except Exception as exc:
            self._disarm()
            self.error = f"发送失败，请重新连接：{exc}"
            raise ConnectionError(self.error) from exc

    def _query_motors(self, content):
        for motor in range(1, 7):
            query = ArmMsgSearchMotorMaxAngleSpdAccLimit(motor, content)
            self._emit(
                T.PiperMsgSearchMotorMaxAngleSpdAccLimit,
                arm_search_motor_max_angle_spd_acc_limit=query,
            )

    def query_limits(self):
        with self.lock:
            self._disarm()
            self.motor_limits.clear()
            self.max_speed.clear()
            self._query_motors(1)

    def query_diagnostics(self):
        with self.lock:
            self.max_acc.clear()
            self._query_motors(2)
            self.firmware.clear()
            self._send(
                can.Message(arbitration_id=0x4AF, is_extended_id=False, data=b"\1" + bytes(7))
            )

    def enable(self):
        with self.lock:
            now = time.monotonic()
            reason = self._blocker(now)
            if reason:
                raise ValueError(reason)
            self._disarm()
            self._emit(
                T.PiperMsgMotorEnableDisableConfig,
                arm_motor_enable=ArmMsgMotorEnableDisableConfig(7, 2),
            )
            self.enable_request = time.monotonic()

    def disable(self):
        with self.lock:
            self._disarm()
            self._emit(
                T.PiperMsgMotorEnableDisableConfig,
                protective=True,
                arm_motor_enable=ArmMsgMotorEnableDisableConfig(7, 1),
            )

    def stop(self):
        with self.lock:
            self._disarm()
            self._emit(
                T.PiperMsgMotionCtrl_1,
                protective=True,
                arm_motion_ctrl_1=ArmMsgMotionCtrl_1(1, 0, 0),
            )
            self.standby_request = None

    def reset(self):
        with self.lock:
            self._disarm()
            self._emit(T.PiperMsgMotionCtrl_1, arm_motion_ctrl_1=ArmMsgMotionCtrl_1(2, 0, 0))
            self.standby_request = None

    def _teaching_blocker(self):
        status = self.rx.arm_status_msgs
        teach = Status.TeachingState
        if status.teach_status == teach.START_RECORDING:
            return f"{status.ctrl_mode.name} · 示教录制中。将机械臂置于规定零位，短按腕部示教键结束录制。"
        if status.teach_status not in (teach.DISABLED, teach.STOP_RECORDING, teach.TERMINATE_EXECUTION):
            return f"示教状态 {status.teach_status.name}，请先结束示教或轨迹回放"
        return ""

    def _standby_wait(self, now):
        if now - self.standby_request >= STANDBY_TIMEOUT:
            return "尚未收到 STANDBY 反馈，请核对当前模式后重试「待机」"
        return "等待控制器反馈 STANDBY"

    def _standby_blocker(self, now):
        if self.closed or self.error:
            return self.error or "连接已关闭"
        if self.pending_zero:
            return self._zero_reply_status(now)
        if not self._fresh((0x2A1,), now):
            return "等待机械臂模式反馈"
        status = self.rx.arm_status_msgs
        if status.ctrl_mode == Status.CtrlMode.STANDBY:
            return "当前已是 STANDBY"
        if (
            status.err_code
            or status.arm_status != Status.ArmStatus.NORMAL
            or status.ctrl_mode == Status.CtrlMode.UNKNOWN
        ):
            return f"模式 {status.ctrl_mode.name}，状态 {status.arm_status.name}，错误 0x{status.err_code:04X}"
        if self.standby_request is not None and now - self.standby_request < STANDBY_TIMEOUT:
            return self._standby_wait(now)
        return self._teaching_blocker()

    def standby(self):
        with self.lock:
            now = time.monotonic()
            reason = self._standby_blocker(now)
            if reason:
                raise ValueError(reason)
            self._disarm()
            mode = ArmMsgMotionCtrl_2(ctrl_mode=0, move_mode=1, move_spd_rate_ctrl=0)
            self._emit(T.PiperMsgMotionCtrl_2, arm_motion_ctrl_2=mode)
            self.standby_request = now

    def _require_enabled(self):
        now = time.monotonic()
        self._update_permission(now)
        if not self.confirmed:
            raise ValueError(self._blocker(now) or "请先使能并等待六轴确认")

    def move(self, joint, target, speed):
        """Send one absolute joint target, or an explicit all-joint home (joint=None)."""
        with self.lock:
            self._require_enabled()
            angles = list(self._angles())
            if joint is None:
                angles = [0] * 6
            elif 0 <= joint < 6:
                angles[joint] = target
            else:
                raise ValueError("无效关节")
            reason = self._limit_error(angles)
            if reason or not 1 <= speed <= 100:
                raise ValueError(reason or "速度须在 1–100% 之间")
            self._emit(T.PiperMsgMotionCtrl_2, arm_motion_ctrl_2=ArmMsgMotionCtrl_2(1, 1, speed))
            goal = ArmMsgJointCtrl(*angles)
            for kind in (T.PiperMsgJointCtrl_12, T.PiperMsgJointCtrl_34, T.PiperMsgJointCtrl_56):
                self._emit(kind, arm_joint_ctrl=goal)

    def grip(self, width):
        with self.lock:
            self._require_enabled()
            if not self._fresh((0x2A8,), time.monotonic()):
                raise ValueError("等待夹爪反馈")
            if self.rx.gripper_feedback.status_code & 0x3F:
                raise ValueError("夹爪报告故障")
            if not 0 <= width <= 70000:
                raise ValueError("标准夹爪开度范围为 0–70 mm")
            self._emit(T.PiperMsgGripperCtrl, arm_gripper_ctrl=ArmMsgGripperCtrl(width, 1000, 1, 0))

    def release_gripper(self):
        with self.lock:
            self._emit(
                T.PiperMsgGripperCtrl,
                protective=True,
                arm_gripper_ctrl=ArmMsgGripperCtrl(0, 0, 2, 0),
            )

    def _require_disabled(self):
        if self.standby_request is not None:
            raise ValueError(self._standby_wait(time.monotonic()))
        if not self._fresh((*DRIVES, 0x2A1), time.monotonic()) or any(
            v & 0x40 for v in self._drives()
        ):
            raise ValueError("配置前请支撑机械臂，确认六个驱动器均已失能")
        self._disarm()

    def set_role(self, teaching_input):
        with self.lock:
            self._require_disabled()
            role = ArmMsgMasterSlaveModeConfig(0xFA if teaching_input else 0xFC)
            self._emit(T.PiperMsgMasterSlaveModeConfig, arm_ms_config=role)

    def set_mount(self, position):
        with self.lock:
            self._require_disabled()
            mode = ArmMsgMotionCtrl_2(1, 1, 0, installation_pos=position)
            self._emit(T.PiperMsgMotionCtrl_2, arm_motion_ctrl_2=mode)

    def restore_limits(self):
        with self.lock:
            self._require_disabled()
            self.motor_limits.clear()
            self.max_speed.clear()
            config = ArmMsgParamEnquiryAndConfig(param_setting=2)
            self._emit(T.PiperMsgParamEnquiryAndConfig, arm_param_enquiry_and_config=config)

    def _zero_reply_status(self, now):
        if self.pending_zero is None:
            return self.zero_result
        motor, sent = self.pending_zero
        if now - sent >= ZERO_REPLY_TIMEOUT:
            return f"J{motor} 零点写入未收到应答，结果未知。请核对实时角度，重新连接前请勿重试。"
        return f"已发送 J{motor} 零点写入，等待控制器应答。"

    def _zero_blocker(self, now):
        if self.closed or self.error:
            return self.error or "连接已关闭"
        if self.pending_zero:
            return self._zero_reply_status(now)
        if self.standby_request is not None:
            return self._standby_wait(now)
        if not self._fresh(REQUIRED, now):
            return "等待六轴角度、驱动及机械臂状态反馈"
        if self.enable_request is not None or any(self._drives()):
            return "请确认六个驱动器均已失能且无故障"
        status = self.rx.arm_status_msgs
        if status.ctrl_mode not in (0, 1) or status.arm_status not in (0, 1) or status.err_code:
            return f"请核对控制模式 {status.ctrl_mode.name}、状态 {status.arm_status.name} 和错误 0x{status.err_code:04X}"
        return ""

    def zero_joint(self, motor, reference_angle):
        """Write one motor's zero after rechecking the pose shown for confirmation."""
        with self.lock:
            if type(motor) is not int or not 1 <= motor <= 6:
                raise ValueError("只能选择 J1 至 J6 中的一个关节")
            now = time.monotonic()
            reason = self._zero_blocker(now)
            if reason:
                raise ValueError(reason)
            if type(reference_angle) is not int:
                raise ValueError("缺少确认时的关节角度")
            if abs(self._angles()[motor - 1] - reference_angle) > ZERO_POSE_TOLERANCE:
                raise ValueError(f"J{motor} 在确认期间的位置已变化，请重新核对标定姿态。")
            config = ArmMsgJointConfig(
                joint_motor_num=motor, set_motor_current_pos_as_zero=0xAE, max_joint_acc=0x7FFF
            )
            self._emit(T.PiperMsgJointConfig, arm_joint_config=config)
            self.pending_zero = (motor, now)
            self.seen.pop(JOINTS[(motor - 1) // 2], None)

    def zero_gripper(self):
        with self.lock:
            self._require_disabled()
            if (
                not self._fresh((0x2A8,), time.monotonic())
                or self.rx.gripper_feedback.status_code & 0x40
            ):
                raise ValueError("请先失能夹爪并等待反馈")
            self._emit(T.PiperMsgGripperCtrl, arm_gripper_ctrl=ArmMsgGripperCtrl(0, 0, 0, 0xAE))

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self._disarm()
            self.done.set()
        self.thread.join()
        self.bus.shutdown()
