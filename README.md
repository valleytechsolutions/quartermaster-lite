<h1 align="center">Quartermaster Lite</h1>

<p align="center">
  <b>Quartermaster for the HackberryPi CM5.</b><br>
  A dedicated 720×720 interface for the HackberryPi CM5.
</p>

<p align="center">
  <img src="docs/screens/boot.png" width="240" alt="Boot animation: a radar sweep that has locked on to three marks, over the name Quartermaster">
  <img src="docs/screens/home.png" width="240" alt="Home: eight large tiles, Wardrive to Node, each with its key letter">
  <img src="docs/screens/wardrive.png" width="240" alt="Wardrive: 412 Wi-Fi networks, 187 Bluetooth devices and 1,677 logged rows, with the latest devices below">
</p>

Quartermaster Lite runs the official [Quartermaster](https://github.com/valleytechsolutions/Quartermaster) unchanged:
the same wardrive, Recon, Drive Alerts, fox hunt, WiGLE logs, wardrive reports, uploads to WiGLE, WDGWars and
Wardrift, alert tones, aircraft, LoRa mesh, Listen, Stats and nodes. Lite adds only a screen layer made for the
HackberryPi CM5: larger tiles and counters, touch, and the radar boot animation of Quartermaster Desktop.

It is light because it draws the way the CardputerZero does. Every frame is a Pillow picture, drawn only when
something changed and shown through SDL2. There is no Qt, no browser and no map engine, and it needs no desktop: it
runs on the bare console, or full screen on the Pi desktop.

> **CM5 preview.** The display was tested in emulation. A physical HackberryPi boot is still pending.
>
> The CM5 desktop image opens Lite at login. The first boot uses Raspberry Pi OS setup. See the
> [display and image notes](docs/cm5.md) before choosing a card. The source installer below is a separate route.

Home and Wardrive have large layouts of their own, made for a thumb. Every other screen is Quartermaster's own
screen, laid out on a taller canvas so lists fill the square, and drawn at full resolution: every letter, line and
icon is drawn at the HackberryPi's size, not enlarged from a small picture. A frame takes about 4 ms to draw on a
desktop processor.

<p align="center">
  <img src="docs/screens/recon.png" width="240" alt="Recon: four flagged devices, a Flock camera first">
  <img src="docs/screens/settings.png" width="240" alt="Settings: the Scanning section, with every setting and its value">
  <img src="docs/screens/stats-wigle.png" width="240" alt="Stats: the WiGLE page with 48,211 Wi-Fi networks">
</p>

## What you need

- A HackberryPi CM5 with Raspberry Pi OS Bookworm or Trixie, 64-bit
- A USB GPS, and any radios Quartermaster supports: USB Wi-Fi adapters, an RTL-SDR stick, a USB LoRa stick such as
  the Elecrow MeshStick, ESP32 nodes

## Install

```sh
git clone --recurse-submodules https://github.com/valleytechsolutions/quartermaster-lite
cd quartermaster-lite
sudo ./install.sh
```

Log out and back in once, so your user is in the new groups, then run `quartermaster-lite`.

To have it start by itself, run the installer again with `--autostart`:

| Command | Starts |
| --- | --- |
| `sudo ./install.sh --autostart console` | At power on, on the HackberryPi screen, in place of the console login (boot to the console: `sudo raspi-config nonint do_boot_behaviour B1`) |
| `sudo ./install.sh --autostart desktop` | When the Pi desktop opens |
| `sudo ./install.sh --autostart off` | Only when you run it |

Running the installer again over a running Lite restarts it on the new copy once nothing is recording.

## Controls

The keyboard works exactly as on the CardputerZero: **W** Wardrive, **R** Recon, **L** Logs, **A** Radio,
**H** Hardware, **S** Settings, **T** Stats, **N** Node, **Space** starts and stops a wardrive, **Esc** goes back.

On the touch screen:

| Touch | Does |
| --- | --- |
| Tap a tile or a key at the bottom | Presses that key |
| Drag up or down | Scrolls, one row at a time |
| Swipe to the right | Back (Esc) |
| Hold for a moment | The screen's actions (Tab) |
| Tap an alert | Hides it (Del) |

The trackpad of the Q20 and 9900 keyboards moves the selection: slide it up, down, left or right for the arrow
keys, click it for Enter. In a window on the desktop, the mouse points and clicks like a finger instead.

## Made for the CM5

Home uses four columns so the trackpad, arrow keys and touch targets agree on which tile is above or below.
The summary shows the current GPS and recording state. The fixed compass rose is decorative. It does not
indicate the direction of travel. The artwork is cached per theme.

The drive screen keeps three totals in view with a band distribution and a recent activity list. The waiting
screen explains why recording has not started. Both use the same GPS state and counters as Quartermaster.

On the desktop, SDL handles the focused window's keys and pointer. The framebuffer fallback uses Linux input
devices. The display skips sending duplicate frames.

## How it is built

`vendor/Quartermaster` is pinned to [Quartermaster 1.5.2 at 2a44f63](https://github.com/valleytechsolutions/Quartermaster/commit/2a44f632630e21610cec29007b995c222c95806d). Lite keeps its own display code in this repository.

| Part | File |
| --- | --- |
| Starts Quartermaster with Lite's screen, input and battery | `qmlite/__main__.py` |
| Builds each frame from Quartermaster's own screen state | `qmlite/app.py`, `qmlite/render.py` |
| SDL2 screen, with `/dev/fb0` as the fallback | `qmlite/display.py` |
| Touch turned into Quartermaster's keys | `qmlite/touch.py` |
| The MAX17048 battery gauge on I2C bus 11 | `qmlite/battery.py` |
| The radar boot animation | `qmlite/boot.py` |
| Quartermaster's screens drawn sharp on a taller canvas | `qmlite/hidpi.py` |

Run the tests with `python3 -m pytest -q`. `python3 tools/render_lite.py --out screenshots` draws every screen of
Quartermaster's sample tour as Lite shows it.

## License

GPL-3.0, as Quartermaster. Quartermaster and Quartermaster Lite are made by Valleytech Solutions.
