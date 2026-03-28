"""
Automagical Fan Control — Python daemon for ai1.

Reads V100 GPU temperature via nvidia-smi, calculates target fan speed
from a configurable temp curve, and sends PWM commands to an Arduino Nano
over USB serial.

Safety: If serial connection drops, Arduino failsafe kicks fans to 100%.

Usage:
    python fan_control.py                    # auto-detect Arduino
    python fan_control.py --port /dev/ttyUSB0
    python fan_control.py --config curve.json
"""

import argparse
import json
import logging
import signal
import subprocess
import sys
import time
from pathlib import Path

import serial
import serial.tools.list_ports

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
log = logging.getLogger("fan-control")

# Default temp curve: (temp_c, fan_percent)
# Linear interpolation between points
DEFAULT_CURVE = [
    (30, 25),   # 30°C → 25% (quiet idle)
    (45, 35),   # 45°C → 35%
    (60, 55),   # 60°C → 55%
    (70, 75),   # 70°C → 75%
    (80, 100),  # 80°C+ → 100% (full blast)
]

POLL_INTERVAL = 3       # seconds between temp reads
SERIAL_BAUD = 115200
SERIAL_TIMEOUT = 2
RPM_LOG_INTERVAL = 30   # seconds between RPM log entries


def get_gpu_temp(gpu_index: int = 0) -> int | None:
    """Read GPU temperature from nvidia-smi."""
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=temperature.gpu",
                "--format=csv,noheader,nounits",
                f"--id={gpu_index}",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            return int(result.stdout.strip())
    except (subprocess.TimeoutExpired, ValueError, FileNotFoundError) as e:
        log.error(f"Failed to read GPU temp: {e}")
    return None


def calc_fan_speed(temp: int, curve: list[tuple[int, int]]) -> int:
    """Interpolate fan speed from temp curve."""
    if temp <= curve[0][0]:
        return curve[0][1]
    if temp >= curve[-1][0]:
        return curve[-1][1]

    for i in range(len(curve) - 1):
        t1, s1 = curve[i]
        t2, s2 = curve[i + 1]
        if t1 <= temp <= t2:
            ratio = (temp - t1) / (t2 - t1)
            return int(s1 + ratio * (s2 - s1))

    return 100


def find_arduino() -> str | None:
    """Auto-detect Arduino Nano serial port."""
    for port in serial.tools.list_ports.comports():
        desc = (port.description or "").lower()
        mfg = (port.manufacturer or "").lower()
        if any(k in desc for k in ["ch340", "arduino", "usb-serial", "usb serial"]):
            log.info(f"Found Arduino on {port.device} ({port.description})")
            return port.device
        if any(k in mfg for k in ["ch340", "arduino", "wch"]):
            log.info(f"Found Arduino on {port.device} (mfg: {port.manufacturer})")
            return port.device
    return None


def connect_arduino(port: str) -> serial.Serial | None:
    """Open serial connection to Arduino."""
    try:
        ser = serial.Serial(port, SERIAL_BAUD, timeout=SERIAL_TIMEOUT)
        time.sleep(2)  # Arduino resets on serial connect
        ser.reset_input_buffer()

        # Wait for ready signal
        deadline = time.time() + 5
        while time.time() < deadline:
            if ser.in_waiting:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if "AUTOMAGICAL-FAN-READY" in line:
                    log.info("Arduino connected and ready")
                    return ser
        log.warning("Arduino did not send ready signal, proceeding anyway")
        return ser
    except serial.SerialException as e:
        log.error(f"Serial connection failed: {e}")
        return None


def send_command(ser: serial.Serial, cmd: str) -> str | None:
    """Send command to Arduino and read response."""
    try:
        ser.write(f"{cmd}\n".encode())
        ser.flush()
        line = ser.readline().decode("utf-8", errors="ignore").strip()
        return line if line else None
    except serial.SerialException as e:
        log.error(f"Serial write failed: {e}")
        return None


def load_curve(path: str | None) -> list[tuple[int, int]]:
    """Load temp curve from JSON file, or use default."""
    if path and Path(path).exists():
        try:
            with open(path) as f:
                data = json.load(f)
            curve = [(p["temp"], p["speed"]) for p in data["curve"]]
            curve.sort(key=lambda x: x[0])
            log.info(f"Loaded curve from {path}: {curve}")
            return curve
        except (json.JSONDecodeError, KeyError) as e:
            log.error(f"Bad curve file {path}: {e}, using default")
    return DEFAULT_CURVE


def main():
    parser = argparse.ArgumentParser(description="GPU fan speed controller")
    parser.add_argument("--port", help="Arduino serial port (auto-detect if omitted)")
    parser.add_argument("--gpu", type=int, default=0, help="GPU index for nvidia-smi")
    parser.add_argument("--config", help="Path to temp curve JSON file")
    parser.add_argument("--interval", type=int, default=POLL_INTERVAL, help="Poll interval in seconds")
    parser.add_argument("--dry-run", action="store_true", help="Print actions without sending to Arduino")
    args = parser.parse_args()

    curve = load_curve(args.config)
    log.info(f"Temp curve: {curve}")

    # Graceful shutdown
    running = True

    def handle_signal(sig, frame):
        nonlocal running
        log.info(f"Received signal {sig}, shutting down (fans will failsafe to 100%)")
        running = False

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    # Connect to Arduino
    ser = None
    if not args.dry_run:
        port = args.port or find_arduino()
        if not port:
            log.error("No Arduino found. Use --port or check USB connection.")
            sys.exit(1)
        ser = connect_arduino(port)
        if not ser:
            sys.exit(1)

    last_rpm_log = 0
    last_pwm_sent = -1

    try:
        while running:
            temp = get_gpu_temp(args.gpu)
            if temp is None:
                target = 100
                log.warning("Can't read GPU temp, setting fan to 100%")
            else:
                target = calc_fan_speed(temp, curve)

            if args.dry_run:
                log.info(f"GPU: {temp}°C → Fan: {target}%")
            else:
                # Only send if changed (avoid serial spam)
                if target != last_pwm_sent:
                    resp = send_command(ser, f"PWM:{target}")
                    if resp:
                        log.info(f"GPU: {temp}°C → Fan: {target}% (Arduino: {resp})")
                        last_pwm_sent = target
                    else:
                        log.warning("No response from Arduino, reconnecting...")
                        ser.close()
                        time.sleep(2)
                        port = args.port or find_arduino()
                        ser = connect_arduino(port)
                        if not ser:
                            log.error("Reconnect failed, exiting (failsafe active)")
                            break
                        last_pwm_sent = -1
                        continue
                else:
                    # Send a ping to keep the watchdog alive
                    send_command(ser, "PING")

                # Log RPM periodically
                now = time.time()
                if now - last_rpm_log >= RPM_LOG_INTERVAL:
                    rpm_resp = send_command(ser, "RPM?")
                    if rpm_resp:
                        log.info(f"Fan RPM: {rpm_resp} | GPU: {temp}°C | PWM: {target}%")
                    last_rpm_log = now

            time.sleep(args.interval)
    finally:
        if ser and ser.is_open:
            log.info("Closing serial (Arduino will failsafe to 100%)")
            ser.close()


if __name__ == "__main__":
    main()
