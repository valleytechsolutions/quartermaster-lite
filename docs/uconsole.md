# Install on ClockworkPi uConsole

The Preview 2 desktop ZIP installs Quartermaster Lite 0.1.1 with the full Quartermaster 1.5.2 core on a **working 64-bit uConsole CM4 desktop**. It opens a 720 × 720 window on the uConsole's wider display. Physical uConsole input, power and radio acceptance remain to be done.

**Do not flash the HackberryPi CM5 image to a uConsole.** The board, panel and boot configuration differ.

1. Download `Quartermaster-Lite-0.1.1-desktop.zip` and `SHA256SUMS.txt` from [Preview 2](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.1-cm5-preview.2), then verify the ZIP's SHA-256.
2. Extract the entire ZIP. Open a terminal inside `Quartermaster-Lite` and close any existing Quartermaster window.
3. On a 64-bit Bookworm or Trixie desktop with Python 3.11 or newer, run:

   ```sh
   sudo apt update
   sudo apt install python3 python3-pil python3-pygame python3-numpy python3-serial python3-dbus xdg-user-dirs
   python3 install-desktop.py uconsole
   ```

4. Open Quartermaster Lite from the desktop icon or application menu. If the desktop requests permission to launch the shortcut, review it and allow launching. Tap a Home tile or use the keyboard arrows and Enter. **Back** is at the top left of secondary screens; Esc also returns.

If the desktop panel covers the 720 pixel window's bottom edge, enable panel auto-hide. The installer adds no autostart or system services. It keeps Lite's settings and drive data under `~/.local/state/quartermaster-lite` and leaves an existing Quartermaster installation alone.

To remove the app, quit it, then remove the Lite desktop and application menu shortcuts and its program directory in `~/.local/share/quartermaster-lite`. Back up the state directory before removing it. See [the Hackberry guide](cm5.md) for the separate dedicated image and [project issues](https://github.com/valleytechsolutions/quartermaster-lite/issues) for test reports.
