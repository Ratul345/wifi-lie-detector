#!/usr/bin/env python3
"""WiFi Lie Detector: a blind test that scores how well a WiFi signal detects motion.

Standard library only. Run it, then open http://127.0.0.1:8766
"""
import argparse
import json
import math
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).parent / "web" / "index.html"
WINDOW = 10      # samples per wobble measurement
MIN_FLOOR = 0.8  # RSSI is a whole number, so smaller limits only catch rounding


# ---------------------------------------------------------------- scoring

def wobbles(samples, window=WINDOW):
    """Standard deviation of each sliding window over the samples."""
    if len(samples) < 2:
        return []
    window = min(window, len(samples))
    return [statistics.pstdev(samples[i:i + window])
            for i in range(len(samples) - window + 1)]


def limit_from_calm(samples):
    """Motion threshold learned while the room is still."""
    ordered = sorted(wobbles(samples))
    if not ordered:
        raise ValueError("not enough samples to calibrate")
    return max(ordered[int(len(ordered) * 0.9)] * 1.3, MIN_FLOOR)


def judge(samples, limit):
    """Return (detector_says_moving, score) for one round."""
    values = wobbles(samples)
    score = statistics.median(values) if values else 0.0
    return score > limit, score


def coin_flip_chance(correct, total):
    """Probability that random guessing gets at least this many rounds right."""
    return sum(math.comb(total, k) for k in range(correct, total + 1)) / 2 ** total


def summarize(rounds):
    total = len(rounds)
    correct = sum(r["truth"] == r["guess"] for r in rounds)
    chance = coin_flip_chance(correct, total)
    if chance <= 0.05:
        verdict = "REAL SIGNAL"
    elif correct * 2 > total:
        verdict = "NOT PROVEN"
    else:
        verdict = "NO BETTER THAN A COIN"
    return {
        "total": total,
        "correct": correct,
        "missed": sum(r["truth"] and not r["guess"] for r in rounds),
        "false_alarms": sum(r["guess"] and not r["truth"] for r in rounds),
        "coin_chance": chance,
        "verdict": verdict,
    }


def make_plan(total):
    """Half WALK (True), half STILL (False), in an unpredictable order."""
    plan = [i % 2 == 0 for i in range(total)]
    random.SystemRandom().shuffle(plan)
    return plan


# ---------------------------------------------------------------- sources

class AdbSource:
    """WiFi signal strength of an Android phone, read over adb."""
    name = "Android phone (adb)"

    def __init__(self, serial=None, ping=True):
        self.base = ["adb"] + (["-s", serial] if serial else []) + ["shell"]
        self.ping = ping
        self.traffic = None

    def start_traffic(self):
        """Ping the router from the phone: idle phones refresh RSSI less often."""
        if not self.ping:
            return
        try:
            route = subprocess.run(self.base + ["ip", "route", "get", "1.1.1.1"],
                                   capture_output=True, text=True, errors="replace",
                                   timeout=10).stdout
            gateway = parse_gateway(route)
            if gateway:
                # -w makes the ping end by itself even if the cable is pulled.
                self.traffic = subprocess.Popen(
                    self.base + ["ping", "-i", "0.2", "-w", "900", gateway],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            pass  # the test still works without it

    def stop_traffic(self):
        if self.traffic:
            self.traffic.terminate()
            self.traffic = None

    def read(self):
        for command in (["cmd", "wifi", "status"], ["dumpsys", "wifi"]):
            try:
                output = subprocess.run(self.base + command, capture_output=True,
                                        text=True, errors="replace", timeout=10).stdout
            except (OSError, subprocess.TimeoutExpired):
                return None
            value = parse_rssi(output)
            if value is not None:
                return value
        return None


def parse_gateway(output):
    """Router address from `ip route get` output."""
    match = re.search(r"\bvia (\d{1,3}(?:\.\d{1,3}){3})\b", output)
    return match.group(1) if match else None


def parse_rssi(output):
    for line in output.splitlines():
        if "RSSI:" in line and ("SSID" in line or "mWifiInfo" in line):
            match = re.search(r"\bRSSI:\s*(-\d+)", line)
            if match and int(match.group(1)) > -127:
                return int(match.group(1))
    return None


class LaptopSource:
    """Signal strength of this computer's own WiFi connection (Windows or Linux)."""
    name = "Laptop WiFi"

    def __init__(self, system=sys.platform):
        self.system = system

    def read(self):
        try:
            if self.system.startswith("win"):
                output = subprocess.run(["netsh", "wlan", "show", "interfaces"],
                                        capture_output=True, text=True,
                                        errors="replace", timeout=10).stdout
                return parse_netsh(output)
            if self.system.startswith("linux"):
                return parse_proc_wireless(Path("/proc/net/wireless").read_text())
        except (OSError, subprocess.TimeoutExpired):
            pass
        return None


def parse_netsh(output):
    """dBm from `netsh wlan show interfaces`. Older Windows reports only a percentage."""
    match = re.search(r"^\s*Rssi\s*:\s*(-\d+)", output, re.MULTILINE | re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.search(r"^\s*Signal\s*:\s*(\d{1,3})\s*%", output, re.MULTILINE)
    return int(match.group(1)) / 2 - 100 if match else None


def parse_proc_wireless(text):
    """Signal level from Linux /proc/net/wireless (columns: name, status, link, level)."""
    for line in text.splitlines():
        match = re.match(r"\s*[\w.-]+:\s+\S+\s+\S+\s+(-\d+)", line)
        if match and int(match.group(1)) > -127:
            return int(match.group(1))
    return None


class AutoSource:
    """Use the laptop's WiFi if it is connected, otherwise an Android phone."""

    def __init__(self, laptop, phone):
        self.laptop, self.phone = laptop, phone
        self.active = None

    @property
    def name(self):
        return self.active.name if self.active else "Laptop WiFi or Android phone"

    def choose(self):
        """Checked again before every test, so a phone can be plugged in later."""
        self.active = next((s for s in (self.laptop, self.phone)
                            if s.read() is not None), None)
        return self.active

    def start_traffic(self):
        if self.choose() is self.phone:
            self.phone.start_traffic()

    def stop_traffic(self):
        self.phone.stop_traffic()

    def read(self):
        return self.active.read() if self.active else None


class DemoSource:
    """Made-up signal for trying the interface. Results are labelled SIMULATED."""
    name = "SIMULATED"

    def __init__(self):
        self.moving = False  # set by the test so the fake signal can react

    def read(self):
        return round(random.gauss(-55, 3.0 if self.moving else 0.4))


class HttpSource:
    """Test any other sensor: POST {"value": <number>} to /sample."""
    name = "External sensor (HTTP)"

    def __init__(self):
        self.value, self.stamp = None, 0.0

    def push(self, value):
        self.value, self.stamp = value, time.time()

    def read(self):
        return self.value if time.time() - self.stamp < 3 else None


# ---------------------------------------------------------------- test run

class Test:
    def __init__(self, source, calibrate_seconds, ready_seconds, round_seconds, interval):
        self.source = source
        self.calibrate_seconds = calibrate_seconds
        self.ready_seconds = ready_seconds
        self.round_seconds = round_seconds
        self.interval = interval
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.thread = None
        self.history = deque(maxlen=120)
        self.state = self._blank("idle")

    def _blank(self, phase):
        return {"phase": phase, "left": 0, "round": 0, "total": 0, "prompt": None,
                "limit": None, "rounds": [], "result": None, "error": None}

    def snapshot(self):
        with self.lock:
            return dict(self.state, rounds=list(self.state["rounds"]),
                        history=list(self.history), source=self.source.name,
                        simulated=isinstance(self.source, DemoSource))

    def _set(self, **values):
        with self.lock:
            self.state.update(values)

    def start(self, total):
        self.stop()
        self.cancel = threading.Event()
        with self.lock:
            self.state = self._blank("starting")
            self.state["total"] = total
        self.thread = threading.Thread(target=self._run, args=(total, self.cancel), daemon=True)
        self.thread.start()

    def stop(self):
        self.cancel.set()
        if self.thread:
            self.thread.join(timeout=15)
        with self.lock:
            self.state = self._blank("idle")

    def _collect(self, seconds, phase, cancel):
        """Sample for `seconds`, updating the countdown. Returns the samples."""
        samples, missed = [], 0
        end = time.time() + seconds
        while time.time() < end and not cancel.is_set():
            self._set(phase=phase, left=math.ceil(end - time.time()))
            value = self.source.read()
            if value is None:
                missed += 1
                if missed >= 6:
                    raise RuntimeError(
                        "No signal. Connect this laptop to WiFi, or plug in an Android "
                        "phone (WiFi on, USB debugging on).")
            else:
                missed = 0
                samples.append(value)
                with self.lock:
                    self.history.append(value)
            cancel.wait(self.interval)
        return samples

    def _run(self, total, cancel):
        try:
            if hasattr(self.source, "start_traffic"):
                self.source.start_traffic()
            if isinstance(self.source, DemoSource):
                self.source.moving = False
            # Time to put the device down and settle before measuring.
            self._collect(self.ready_seconds, "settle", cancel)
            calm = self._collect(self.calibrate_seconds, "calibrating", cancel)
            if cancel.is_set():
                return
            limit = limit_from_calm(calm)
            self._set(limit=limit)
            rounds = []
            for number, walking in enumerate(make_plan(total), start=1):
                self._set(round=number, prompt="WALK" if walking else "STILL")
                if isinstance(self.source, DemoSource):
                    self.source.moving = walking
                self._collect(self.ready_seconds, "ready", cancel)
                samples = self._collect(self.round_seconds, "measuring", cancel)
                if cancel.is_set():
                    return
                if len(samples) < 3:
                    raise RuntimeError("Too few readings in a round.")
                guess, score = judge(samples, limit)
                rounds.append({"truth": walking, "guess": guess, "score": round(score, 2)})
                self._set(rounds=list(rounds))
            self._set(phase="done", prompt=None, result=summarize(rounds))
        except (RuntimeError, ValueError) as error:
            if not cancel.is_set():
                self._set(phase="error", error=str(error))
        finally:
            if hasattr(self.source, "stop_traffic"):
                self.source.stop_traffic()


# ---------------------------------------------------------------- web server

def make_handler(test):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body=b"{}", kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def local_host(self):
            # Rejects DNS-rebinding requests from other websites.
            return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self.local_host():
                self.reply(403)
            elif self.path == "/":
                self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/state":
                self.reply(200, json.dumps(test.snapshot()).encode())
            else:
                self.reply(404)

        def do_POST(self):
            # A JSON content type cannot be sent cross-site without permission.
            if not self.local_host() or self.headers.get("Content-Type") != "application/json":
                return self.reply(403)
            try:
                length = min(int(self.headers.get("Content-Length", 0)), 1000)
                data = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/start":
                    total = int(data.get("rounds", 10))
                    if not 4 <= total <= 40:
                        raise ValueError
                    test.start(total)
                elif self.path == "/stop":
                    test.stop()
                elif self.path == "/sample" and isinstance(test.source, HttpSource):
                    value = float(data["value"])
                    if not math.isfinite(value):
                        raise ValueError
                    test.source.push(value)
                else:
                    return self.reply(404)
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.reply(400)
            self.reply(200)

        def log_message(self, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=["auto", "laptop", "adb", "demo", "http"],
                        default="auto")
    parser.add_argument("--serial", help="adb device serial, if more than one phone")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--no-ping", action="store_true",
                        help="do not ping the router from the phone during a test")
    parser.add_argument("--calibrate-seconds", type=float, default=20)
    parser.add_argument("--ready-seconds", type=float, default=5)
    parser.add_argument("--round-seconds", type=float, default=12)
    parser.add_argument("--interval", type=float, default=0.5, help="seconds between readings")
    args = parser.parse_args()

    def phone():
        return AdbSource(args.serial, ping=not args.no_ping)

    source = {"auto": lambda: AutoSource(LaptopSource(), phone()),
              "laptop": LaptopSource, "adb": phone,
              "demo": DemoSource, "http": HttpSource}[args.source]()
    if isinstance(source, AutoSource):
        source.choose()
    test = Test(source, args.calibrate_seconds, args.ready_seconds,
                args.round_seconds, args.interval)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(test))
    print(f"WiFi Lie Detector ({source.name})")
    print(f"Open http://127.0.0.1:{args.port}   (Ctrl+C to quit)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye.")


if __name__ == "__main__":
    main()
