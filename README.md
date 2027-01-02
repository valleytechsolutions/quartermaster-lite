# Quartermaster Lite

**[Quartermaster Typix 0.1.11 preview](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.11-typix-preview.1)**
is available for the standard TypixDeck with a 1024 × 768 interface, animated alert
cards, USB speaker playback and the Quartermaster 1.5.19 collection core. Version 0.1.11 has
a new [scanner for 2.4, 5 and 6 GHz](docs/wardriving.md) and a new interface, both tested with
simulated radios and displays so far. The 0.1.5 preview was checked on a TypixDeck CM4.
See the [installation guide and animated gallery](docs/typixdeck.md) for hardware
requirements and remaining preview limits. Its package, profile and core pin are
separate from the Hackberry and uConsole application below.

Quartermaster Lite adapts [Quartermaster](https://github.com/valleytechsolutions/Quartermaster) for handheld Raspberry Pi systems. The source checkout includes the [1.5.19 core update candidate](docs/upstream-parity.md); earlier packages and images retain their documented core versions. The HackberryPi CM5 has a dedicated 720 × 720 screen layout with direct touch navigation, Q20 keyboard and trackpad input, a session dashboard, animated Home icons, GPS and battery status, and the same bundled Quartermaster collection and alert code. An active drive starts after a valid GPS fix. With a valid battery reading, Lite saves and stops the drive at 5%; an unavailable gauge is hidden.

![Animated Home](docs/screens/home-motion.webp)

The Home screen has eight shortcuts. Tap one to open it; tap **Back** at the upper left to return. The Nodes shortcut carries both supported node marks. The compass artwork stays fixed while the selection and icons animate. Motion pauses during an active session and when the application loses focus.

## Download

| Hardware | Package | Installation |
| --- | --- | --- |
| Standard TypixDeck with working manufacturer OS | [Typix 0.1.11 preview](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.11-typix-preview.1) | [Typix installation and gallery](docs/typixdeck.md) |
| HackberryPi CM5 Lite with Q20 Classic and a spare microSD card | [Published releases](https://github.com/valleytechsolutions/quartermaster-lite/releases) | [Dedicated image instructions](docs/cm5.md) |
| HackberryPi CM5 with a working Debian, Raspberry Pi OS or Kali desktop | [0.1.11 preview](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.11-desktop-preview.1) | [Desktop .deb installation](docs/desktop.md) |
| ClockworkPi uConsole CM4 with a working 64-bit desktop | Same desktop package | [Install on uConsole](docs/uconsole.md) |

The Hackberry image is configured to boot into Quartermaster Lite and includes a local Terminal and Chromium in Settings. The desktop package adds an application menu entry and optional desktop shortcut without replacing the operating system. **The Hackberry image is specific to the CM5; do not flash it to a uConsole.**

[Preview 3](docs/preview3.md) corrected radio provisioning and USB LoRa; [Preview 4](docs/preview4.md) addressed direct controls and speaker setup. The 0.1.5 HackRF preview is a desktop-package candidate and supplies no new OS image. Use only files actually attached to a release, or the matching successful CI artifact for the candidate. An existing release page without attached files does not provide an installable update.

The image and desktop package include the full pinned Quartermaster core. GitHub's generated source archive contains a submodule pointer; use the release assets or clone with recursive submodules.

The source also offers experimental [HackRF / PortaPack HRF aircraft reception](docs/hackrf.md) through an explicit receiver choice in Settings. It uses optional Linux receiver tools and keeps RTL-SDR as the default. Physical reception and sustained USB performance on the handheld remain to be accepted. Use matching desktop release assets or CI artifacts; earlier OS images do not include this receiver.

![Wardrive with one color for each band](docs/screens/wardrive.png)

## Preview status

Version 0.1.11 shares every permitted channel between all Wi-Fi radios, keeps Bluetooth listening all the time, applies your country to Linux so that 6 GHz is scanned, and shows each band in its own color. [How scanning works](docs/wardriving.md) lists what was measured and what still needs a real drive.

Tap a log to open its [wardrive report](docs/reports.md): the security grade, every channel, the route, the alerts and every network. Aircraft and mesh logs have one too. [Search every log](docs/history.md) for one device, or for everything heard at one time and place.

Aircraft and LoRa mesh nodes are saved for WDGWars and Wardrift in a wardrive and on their own screens, and LoRa boards with Kismet's LoRaPipe firmware work too. [Recording aircraft and LoRa](docs/recording.md) explains the files and settings.

The preview packages retain the Preview 4 fixes and [Q20 controls](docs/q20-controls.md), cursor editing, keyboard focus, bounded pointer-event handling and desktop resizing, and add the optional HackRF receiver. Native layouts avoid drawing an unused shared frame first. The Debian package includes dependencies, a separate radio helper, profile-preserving upgrades/removal and duplicate-instance protection. Existing saved notification choices are retained; fresh Lite configurations enable all notification categories.

The image's installed files and application were exercised in ARM64 emulation. Packaging, application import, screen rendering, controls and desktop installation passed automated checks. A native boot on the HackberryPi, its display, Q20 keyboard and trackpad, speaker, battery, radios and sustained wardriving still need physical acceptance. Reception and throughput on a HackberryPi have not been measured. Keep your current boot media while testing this preview.

See the [screen gallery](docs/gallery.md), [Hackberry instructions](docs/cm5.md), [uConsole instructions](docs/uconsole.md), and [project issues](https://github.com/valleytechsolutions/quartermaster-lite/issues). Report a problem with the board, OS, connected hardware and steps to reproduce it; remove location and device identifiers from screenshots and logs.

Quartermaster Lite is maintained by Valleytech Solutions and distributed under [GPL-3.0](LICENSE). The bundled Quartermaster core retains its own license and attribution.
