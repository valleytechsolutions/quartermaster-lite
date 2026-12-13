# Quartermaster Lite

Quartermaster Lite adapts the [Quartermaster 1.5.2](https://github.com/valleytechsolutions/Quartermaster/releases/tag/v1.5.2) application for handheld Raspberry Pi systems. The HackberryPi CM5 has a dedicated 720 × 720 screen layout with direct touch navigation, Q20 keyboard and trackpad input, a session dashboard, animated Home icons, GPS and battery status, and the same bundled Quartermaster collection and alert code. An active drive starts after a valid GPS fix. With a valid battery reading, Lite saves and stops the drive at 5%; an unavailable gauge is hidden.

![Animated Home](docs/screens/home-motion.webp)

The Home screen has eight shortcuts. Tap one to open it; tap **Back** at the upper left to return. The Nodes shortcut carries both supported node marks. The compass artwork stays fixed while the selection and icons animate. Motion pauses during an active session and when the application loses focus.

## Download

| Hardware | Package | Installation |
| --- | --- | --- |
| HackberryPi CM5 Lite with Q20 Classic and a spare microSD card | [Preview 3 image](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.2-cm5-preview.3) | [Flash the dedicated image](docs/cm5.md) |
| HackberryPi CM5 with a working 64-bit desktop | [Preview 2 desktop ZIP](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.1-cm5-preview.2) | [Install on the desktop](docs/cm5.md#desktop-installation) |
| ClockworkPi uConsole CM4 with a working 64-bit desktop | [Preview 2 desktop ZIP](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.1-cm5-preview.2) | [Install on uConsole](docs/uconsole.md) |

The Hackberry image is configured to boot into Quartermaster Lite and includes a local Terminal and Chromium in Settings. The desktop ZIP adds a menu and desktop shortcut without replacing the existing operating system. **The Hackberry image is specific to the CM5; do not flash it to a uConsole.**

[Preview 3](docs/preview3.md) corrects the image's radio provisioning, enables supported USB LoRa radios, and adds direct list scrolling and native Settings, Radio, Hardware and Wi-Fi screens. Set your real radio country on screen, then join Wi-Fi from Settings. The desktop ZIP above remains Preview 2; it does not contain Preview 3's image provisioning.

The image and desktop package include the full pinned Quartermaster core. GitHub's generated source archive contains a submodule pointer; use the release assets or clone with recursive submodules.

## Preview status

[Preview 4 candidate](docs/preview4.md) adds direct alert switches, dialogs, touch tabs, separate pointer gestures, a compact Actions menu and internal Bluetooth speaker setup. It also repairs the dedicated image's ALSA-to-PipeWire routing. Existing saved notification choices are retained; fresh Lite configurations enable all notification categories. This work remains a candidate until its source and image checks complete; use only assets actually attached to a release.

The image's installed files and application were exercised in ARM64 emulation. Packaging, application import, screen rendering, controls and desktop installation passed automated checks. A native boot on the HackberryPi, its display, Q20 keyboard and trackpad, speaker, battery, radios and sustained wardriving still need physical acceptance. Reception and throughput on a HackberryPi have not been measured. Keep your current boot media while testing this preview.

See the [screen gallery](docs/gallery.md), [Hackberry instructions](docs/cm5.md), [uConsole instructions](docs/uconsole.md), and [project issues](https://github.com/valleytechsolutions/quartermaster-lite/issues). Report a problem with the board, OS, connected hardware and steps to reproduce it; remove location and device identifiers from screenshots and logs.

Quartermaster Lite is maintained by Valleytech Solutions and distributed under [GPL-3.0](LICENSE). The bundled Quartermaster core retains its own license and attribution.
