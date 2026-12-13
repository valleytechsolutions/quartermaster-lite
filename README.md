<h1 align="center">Quartermaster Lite</h1>

<p align="center">
  <strong>A 720 × 720 interface for the HackberryPi CM5</strong><br>
  <a href="docs/cm5.md">Install on HackberryPi</a> ·
  <a href="docs/uconsole.md">Try on uConsole</a> ·
  <a href="https://github.com/valleytechsolutions/quartermaster-lite/wiki">Wiki</a> ·
  <a href="https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.0-cm5-preview.1">Preview 1 downloads</a>
</p>

<p align="center">
  <a href="docs/screens/boot.png"><img src="docs/screens/boot.png" width="31%" alt="Quartermaster Lite opening animation"></a>
  <a href="docs/screens/home.png"><img src="docs/screens/home.png" width="31%" alt="Home with eight shortcuts and a status card"></a>
  <a href="docs/screens/wardrive.png"><img src="docs/screens/wardrive.png" width="31%" alt="Session totals with a sample activity list"></a>
</p>

<p align="center"><a href="docs/gallery.md">View the screen gallery</a> · Rendered with sample data</p>

Lite brings the [Quartermaster](https://github.com/valleytechsolutions/Quartermaster) interface to a square handheld screen. Home shows eight keyboard shortcuts, GPS status and battery level at a glance. A dedicated session view keeps totals visible above recent activity. Text and icons are drawn at the panel's resolution.

## Choose your installation

| Device | Recommended route | What changes |
| --- | --- | --- |
| **HackberryPi CM5** with a working 64-bit desktop | [Install the app](docs/cm5.md#install-the-desktop-app) | A separate preview folder and profile under your account |
| **HackberryPi CM5 Lite** without eMMC | [Write the microSD image](docs/cm5.md#write-the-preview-image) | A spare card boots Raspberry Pi OS Desktop and opens Lite at login |
| **ClockworkPi uConsole CM4** | [Try the desktop preview](docs/uconsole.md) | A square window on your existing 720p desktop |

> **Preview 1** has passed startup checks in ARM64 emulation. Both handhelds still need [physical checks](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Hardware-checks). The flashable image is specific to the HackberryPi CM5 Lite. Keep the original boot media. Writing an image erases the selected card.

[Release files](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.0-cm5-preview.1) · [SHA-256 checksums](https://github.com/valleytechsolutions/quartermaster-lite/releases/download/v0.1.0-cm5-preview.1/SHA256SUMS.txt) · [Troubleshooting](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Troubleshooting)

## Find your way around

Use the arrows to move and **Enter** to open a tile. **S** opens Settings. **Esc** takes you back, then opens the quit dialog from Home. The compass is decorative. It stays fixed when the handheld moves.

<p align="center">
  <a href="docs/screens/home-light.png"><img src="docs/screens/home-light.png" width="31%" alt="Home in the light theme"></a>
  <a href="docs/screens/settings.png"><img src="docs/screens/settings.png" width="31%" alt="Settings in the dark theme"></a>
  <a href="docs/screens/settings-light.png"><img src="docs/screens/settings-light.png" width="31%" alt="Settings in the light theme"></a>
</p>

In full screen, tap a tile or use the trackpad to move the selection and click to open. In a window, use the pointer and click directly. See [Controls](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Controls) for gestures and keyboard behavior.

## Inside Lite

Lite uses Pillow for rendering and SDL for the desktop display. It skips duplicate frames and caches the compass artwork by theme. The display and input changes live in this repository. The CardputerZero and Waveshare interfaces remain separate.

| Component | Source |
| --- | --- |
| Startup and cleanup | [Entry point](qmlite/__main__.py) |
| Home, status and screen layout | [Renderer](qmlite/render.py) · [Layout](qmlite/hidpi.py) · [Compass](qmlite/compass.py) |
| Display and keyboard | [SDL and framebuffer](qmlite/display.py) · [Input and gestures](qmlite/touch.py) |
| Power | [Battery fallback](qmlite/battery.py) |
| Pinned core | [Quartermaster 1.5.2 at 2a44f63](https://github.com/valleytechsolutions/Quartermaster/commit/2a44f632630e21610cec29007b995c222c95806d) |

Developers can use a [recursive checkout](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Development) for the tests and sample renderer. The application archive and the full development checkout contain different files.

## Feedback

[Report a problem](https://github.com/valleytechsolutions/quartermaster-lite/issues) with your handheld, OS, installation method and the steps to reproduce it. Crop screenshots to the issue and remove personal data, location details and device identifiers.

Quartermaster Lite is made by Valleytech Solutions and distributed under [GPL-3.0](LICENSE).
