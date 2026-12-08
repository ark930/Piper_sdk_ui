"""Classic CAN channel 0 on a candleLight adapter, via macOS libusb."""

import struct
import time
from pathlib import Path

import can
import usb.backend.libusb1
import usb.core
import usb.util
from gs_usb.gs_usb import GsUsb
from gs_usb.gs_usb_frame import GS_USB_NONE_ECHO_ID, GsUsbFrame


def devices():
    backend = usb.backend.libusb1.get_backend()
    for prefix in ("/opt/homebrew", "/usr/local"):
        if backend:
            break
        path = Path(prefix, "opt/libusb/lib/libusb-1.0.dylib")
        if path.exists():
            backend = usb.backend.libusb1.get_backend(find_library=lambda _, dylib=str(path): dylib)
    if not backend:
        raise RuntimeError("找不到 libusb，请先执行 brew install libusb。")
    return list(usb.core.find(find_all=True, idVendor=0x1D50, idProduct=0x606F, backend=backend))


class CandleLight:
    def __init__(self, device):
        self.device = device
        self.claimed = False
        self.started = False
        try:
            usb.util.claim_interface(device, 0)
            self.claimed = True
            # gs_usb host format, reset, bit timing, then normal mode without HW timestamps.
            device.ctrl_transfer(0x41, 0, 0, 0, struct.pack("<I", 0xBEEF))
            self._mode(0)
            if not GsUsb(device).set_bitrate(1_000_000):
                raise RuntimeError("适配器时钟不支持 1 Mbit/s。")
            self._mode(1)
            self.started = True
        except Exception:
            self.shutdown()
            raise

    def _mode(self, mode):
        self.device.ctrl_transfer(0x41, 2, 0, 0, struct.pack("<II", mode, 0), timeout=250)

    def recv(self, timeout):
        try:
            raw = bytes(self.device.read(0x81, 64, timeout=max(1, round(timeout * 1000))))
        except usb.core.USBTimeoutError:
            return None
        if len(raw) < 20:
            return None
        echo, can_id, size, channel, flags = struct.unpack_from("<IIBBB", raw)
        if echo != GS_USB_NONE_ECHO_ID or can_id > 0x7FF or size > 8 or channel or flags:
            return None
        return can.Message(
            timestamp=time.time(),
            arbitration_id=can_id,
            is_extended_id=False,
            data=raw[12 : 12 + size],
        )

    def send(self, message):
        if message.is_extended_id or message.arbitration_id > 0x7FF or len(message.data) > 8:
            raise ValueError("classic CAN standard frame required")
        raw = GsUsbFrame(message.arbitration_id, bytes(message.data)).pack(False)
        if self.device.write(0x02, raw, timeout=100) != len(raw):
            raise OSError("USB-CAN 写入不完整")

    def shutdown(self):
        try:
            if self.started:
                self._mode(0)
        except usb.core.USBError:
            pass  # The device may already be unplugged.
        finally:
            self.started = False
            try:
                if self.claimed:
                    usb.util.release_interface(self.device, 0)
            except usb.core.USBError:
                pass
            finally:
                self.claimed = False
                usb.util.dispose_resources(self.device)
