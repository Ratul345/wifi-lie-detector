import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lie_detector as ld  # noqa: E402


class CoreTests(unittest.TestCase):
    def test_flat_signal_is_still(self):
        limit = ld.limit_from_calm([-50] * 30)
        self.assertEqual(limit, ld.MIN_FLOOR)
        self.assertFalse(ld.judge([-50] * 20, limit)[0])

    def test_noisy_signal_is_movement(self):
        self.assertTrue(ld.judge([-45, -55] * 10, ld.MIN_FLOOR)[0])

    def test_calibration_needs_samples(self):
        with self.assertRaises(ValueError):
            ld.limit_from_calm([-50])

    def test_coin_flip_chance(self):
        self.assertEqual(ld.coin_flip_chance(0, 10), 1.0)
        self.assertAlmostEqual(ld.coin_flip_chance(9, 10), 11 / 1024)
        self.assertAlmostEqual(ld.coin_flip_chance(8, 10), 56 / 1024)

    def test_verdicts(self):
        def run(correct):
            return ld.summarize([{"truth": True, "guess": i < correct} for i in range(10)])["verdict"]
        self.assertEqual(run(9), "REAL SIGNAL")
        self.assertEqual(run(8), "NOT PROVEN")
        self.assertEqual(run(5), "NO BETTER THAN A COIN")

    def test_plan_is_balanced(self):
        self.assertEqual(sum(ld.make_plan(10)), 5)

    def test_parse_rssi(self):
        line = 'WifiInfo: SSID: "home", BSSID: 00:00:00:00:00:00, RSSI: -52, Link speed: 72Mbps'
        self.assertEqual(ld.parse_rssi(line), -52)
        self.assertIsNone(ld.parse_rssi("Wifi is disabled"))
        self.assertIsNone(ld.parse_rssi('SSID: <unknown ssid>, RSSI: -127'))

    def test_parse_gateway(self):
        self.assertEqual(ld.parse_gateway("1.1.1.1 via 192.168.0.1 dev wlan0"), "192.168.0.1")
        self.assertIsNone(ld.parse_gateway("RTNETLINK answers: Network is unreachable"))

    def test_parse_windows_wifi(self):
        self.assertEqual(ld.parse_netsh("    Signal   : 80%\n    Rssi     : -57\n"), -57)
        self.assertEqual(ld.parse_netsh("    Signal   : 80%\n"), -60)
        self.assertIsNone(ld.parse_netsh("The Wireless AutoConfig Service is not running."))

    def test_parse_linux_wifi(self):
        text = ("Inter-| sta-|   Quality        |\n"
                " face | tus | link level noise |\n"
                " wlan0: 0000   54.  -56.  -256        0      0      0\n")
        self.assertEqual(ld.parse_proc_wireless(text), -56)
        self.assertIsNone(ld.parse_proc_wireless("Inter-| sta-|\n face | tus |\n"))

    def test_auto_prefers_laptop_then_phone(self):
        class Fake:
            def __init__(self, name, value):
                self.name, self.value = name, value

            def read(self):
                return self.value

        laptop, phone = Fake("laptop", -50), Fake("phone", -60)
        auto = ld.AutoSource(laptop, phone)
        self.assertIs(auto.choose(), laptop)
        laptop.value = None
        self.assertIs(auto.choose(), phone)
        self.assertEqual(auto.read(), -60)
        phone.value = None
        self.assertIsNone(auto.choose())
        self.assertIsNone(auto.read())

    def test_full_run_with_simulated_signal(self):
        test = ld.Test(ld.DemoSource(), 0.5, 0.05, 0.5, 0.01)
        test.start(4)
        deadline = time.time() + 20
        while test.snapshot()["phase"] not in ("done", "error") and time.time() < deadline:
            time.sleep(0.1)
        state = test.snapshot()
        self.assertEqual(state["phase"], "done", state["error"])
        self.assertEqual(state["result"]["total"], 4)
        self.assertTrue(state["simulated"])


if __name__ == "__main__":
    unittest.main()
