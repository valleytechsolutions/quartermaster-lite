# Install Quartermaster Lite on a ClockworkPi uConsole

**Experimental desktop preview · Raspberry Pi CM4 · 64-bit Debian or Raspberry Pi OS**

Keep the [uConsole operating system](https://github.com/clockworkpi/uConsole) that already boots your handheld. **Never write the HackberryPi image to a uConsole.** The two boards use different display and boot configurations, even when both use Raspberry Pi modules.

The [CM4 uConsole](https://www.clockworkpi.com/product-page/uconsole-kit-rpi-cm4-lite) has a wide 720p panel and a trackball. Preview 1 draws a fixed 720 × 720 window. Expect desktop space on either side. This guide covers a working CM4 desktop with a keyboard and pointer. Other compute modules, a native widescreen layout and board-specific battery support remain unverified.

## Install the desktop app

Use a terminal **inside the handheld's desktop**. Close any running copy of Quartermaster first. These steps keep Lite's settings and data in their own folder. They leave startup, boot files, device groups and system services alone.

### 1. Check the system

```sh
dpkg --print-architecture
grep '^VERSION_CODENAME=' /etc/os-release
python3 --version
```

Continue on `arm64` with `bookworm` or `trixie` and Python 3.11 or newer. Keep your existing kernel and desktop. If the system differs, check the board's OS documentation before proceeding.

### 2. Install the desktop dependencies

```sh
sudo apt update
sudo apt install ca-certificates curl python3 python3-pil python3-numpy python3-serial python3-pygame python3-dbus
```

Review the package list before accepting. Stop if the package manager proposes removing your desktop or device drivers. Only package installation requires administrator access.

### 3. Download and check Preview 1

Use the **UI source ZIP** from [Preview 1](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.0-cm5-preview.1). It contains the matching Quartermaster runtime. GitHub's automatic source archives omit the contents of the submodule.

Run this block once. It stops if the destination already exists or the checksum fails.

```sh
(
  set -eu
  umask 077
  mkdir "$HOME/quartermaster-lite-p1"
  cd "$HOME/quartermaster-lite-p1"
  file=Quartermaster-Lite-CM5-UI-source.zip
  curl -fL --output "$file" "https://github.com/valleytechsolutions/quartermaster-lite/releases/download/v0.1.0-cm5-preview.1/$file"
  printf '%s  %s\n' 'fc5c872bae5075a0e9a806164d81e2153bd64a58a2099077aa500c60734a2980' "$file" | sha256sum -c -
  python3 -m zipfile -e "$file" .
  cd Quartermaster-Lite-CM5
  python3 -m qmlite --version
)
```

Look for `OK` followed by `Quartermaster Lite 0.1.0 (Quartermaster 1.5.2)`. If either is missing, stop and see [Troubleshooting](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Troubleshooting).

### 4. Create a launcher for this account

This command creates a small launcher in the new directory. It refuses to overwrite an existing launcher. Use this launcher each time to keep the preview separate from any existing Quartermaster profile.

```sh
(
  set -euC
  umask 077
  cd "$HOME/quartermaster-lite-p1"
  test -f Quartermaster-Lite-CM5/vendor/Quartermaster/quartermaster/__init__.py
  cat > start-lite <<'EOF'
#!/bin/sh
set -eu
base="$HOME/quartermaster-lite-p1"
export QUARTERMASTER_CONFIG="$base/profile/config.json"
export QUARTERMASTER_ACCOUNTS="$base/profile/accounts.json"
export QUARTERMASTER_LORA_IDENTITY="$base/profile/lora-identity.json"
export QUARTERMASTER_HOME="$base/data"
cd "$base/Quartermaster-Lite-CM5"
exec python3 -m qmlite --display sdl --window "$@"
EOF
  chmod 700 start-lite
)
```

### 5. Launch and check the controls

```sh
"$HOME/quartermaster-lite-p1/start-lite"
```

Look for eight Home tiles. Move the selection with the arrow keys, press **S** to open Settings and **Esc** to return. Press **Esc** on Home and confirm Quit. Run the same command to reopen Lite. Add `--no-splash` after the command to skip the opening animation.

### Fit the 720p desktop

Use the trackball as a pointer. If the title bar or taskbar hides the footer, enable panel auto-hide and hide the window decoration if the desktop allows it. A full 720 pixels of usable vertical space are needed. Use **Esc** to go back even if the footer is hidden. Changing boot overlays will not resize the app.

### Remove the preview

Quit Lite first. The folder `~/quartermaster-lite-p1` contains the application, launcher, downloaded archive, settings in `profile` and saved data in `data`. Back up anything you want to keep, then move only that preview folder to the Trash. Leave shared system packages in place. No startup entry needs to be removed.

[Controls](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Controls) · [Hardware checks](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Hardware-checks) · [Report a display problem](https://github.com/valleytechsolutions/quartermaster-lite/issues)
