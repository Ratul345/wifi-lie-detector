# 📡 WiFi Lie Detector

**"WiFi can see you move!" Can it, in *your* room? Take the blind test and find out.**

<p align="center">
  <a href="https://ratul345.github.io/wifi-lie-detector/"><b>Website</b></a> ·
  <a href="https://ratul345.github.io/wifi-lie-detector/demo.html"><b>Try the demo in your browser</b></a>
</p>

<p align="center">
  <img src="docs/demo.gif" width="600" alt="A blind test running: walk and stay-still prompts, then a score card">
</p>

<p align="center"><em>Recorded in demo mode with simulated data, sped up. Real rooms score differently, often much worse.</em></p>

The internet is full of WiFi sensing demos. Many of them run on simulated data. This tool does one thing: it measures how often a WiFi signal *actually* detects your movement, and gives you a score you can share.

## How it works

1. It learns what your signal looks like while the room is still.
2. It tells you to **WALK** or **STAY STILL**, in a random order (spoken aloud).
3. The detector sees only the signal, never the instruction.
4. At the end you get a score card, with the odds that a coin flip would have done just as well.

| Verdict | Meaning |
|---|---|
| **REAL SIGNAL** | A coin flip would score this well 5% of the time or less |
| **NOT PROVEN** | More than half right, but luck could explain it |
| **NO BETTER THAN A COIN** | Half right or worse |

With 10 rounds you need 9 correct to earn **REAL SIGNAL**.

## What you need

- Python 3.8 or newer (no packages to install)
- A WiFi router
- **One** of these:

| You have | What to do |
|---|---|
| **A laptop on WiFi** (Windows or Linux) | Nothing else. Just run it |
| **A computer without WiFi** (or a Mac) | Connect an Android phone by USB, with [USB debugging](https://developer.android.com/studio/debug/dev-options) on and [`adb`](https://developer.android.com/tools/releases/platform-tools) on your PATH |

The program picks automatically: laptop WiFi if connected, otherwise the phone.

No ESP32, no special WiFi card, no root.

> On recent Windows 11, reading WiFi details requires **Settings → Privacy & security → Location** to be on.

## Quick start

```bash
python lie_detector.py
```

Open <http://127.0.0.1:8766> and press **Start test**.

Just want a look? Try the interface with fake data (the score card is clearly marked as simulated):

```bash
python lie_detector.py --source demo
```

### Tips for a fair test

- Put the laptop or phone on a table, a few metres from the router, and don't touch it during the test.
- Walk **between** it and the router.
- When it says STAY STILL, really stay still. Other people and pets count as movement.
- Run it more than once. One lucky run proves nothing.

## Test your own sensor

Got an ESP32, a radar module, or something else? Start in HTTP mode:

```bash
python lie_detector.py --source http
```

Then send a number a few times per second:

```bash
curl -X POST http://127.0.0.1:8766/sample -H "Content-Type: application/json" -d '{"value": -57}'
```

The detector treats **variation** in that number as movement, so send a raw signal (strength, amplitude, distance), not a yes/no result.

## Options

| Option | Default | Description |
|---|---|---|
| `--source` | `auto` | `auto`, `laptop`, `adb` (phone), `demo` or `http` |
| `--serial` | | Pick a phone if several are connected |
| `--port` | `8766` | Web interface port |
| `--no-ping` | | By default the phone pings your router during a test, to encourage fresher signal readings. This turns it off |
| `--calibrate-seconds` | `20` | Length of the quiet-room measurement |
| `--ready-seconds` | `5` | Time to start or stop walking before each round |
| `--round-seconds` | `12` | Length of each round |
| `--interval` | `0.5` | Seconds between readings |

## Limitations

Please read these before drawing conclusions.

- A laptop or phone reports a single signal-strength number (RSSI). It can hint at **movement**. It cannot see shapes, count people, or find positions.
- Many phones refresh RSSI only every few seconds, so quick movements are missed.
- The score applies to your room, your phone and your router placement. It is not a general verdict on WiFi sensing, and it says nothing about CSI-based hardware unless you feed that in.
- The detector is deliberately simple: it compares signal variation with a threshold. A better one is a welcome contribution.

## Privacy

Everything runs on your computer. The server listens on `127.0.0.1` only, and nothing is uploaded.

Only sense spaces you own, or where everyone present has agreed.

## Contributing

Ideas that would help:

- Better detection methods, compared using the same blind test
- More signal sources (macOS WiFi, ESP32 CSI)
- Score cards from different rooms and phones: share yours in an issue

Run the tests with:

```bash
python -m unittest discover -s tests
```

## License

[MIT](LICENSE)
