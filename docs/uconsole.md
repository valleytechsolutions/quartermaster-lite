# Install on ClockworkPi uConsole

Use the [desktop installation guide](desktop.md) on an already working 64-bit uConsole desktop with Python 3.11 or newer. The application uses a square interface fitted inside a resizable window. It does not replace the uConsole kernel, panel configuration or keyboard layout.

After installing the .deb and granting radio access, log out/back in. Open the application menu entry, or create a windowed desktop icon:

```sh
python3 install-desktop.py uconsole
```

The window fits the desktop height and maintains its proportions when resized. Pointer and touch positions follow the fitted content. Use keyboard arrows and Enter, or click/tap controls directly. Back remains at the upper left.

Settings and drive data remain under `${XDG_STATE_HOME:-$HOME/.local/state}/quartermaster-lite`. Installing and removing the package retains that directory. See [INSTALL.txt](../INSTALL.txt) for updates, audio routing, supported USB devices and removal.

**Do not flash a HackberryPi CM5 image onto a uConsole.** Physical uConsole input, audio, power and radio acceptance still need separate testing.
