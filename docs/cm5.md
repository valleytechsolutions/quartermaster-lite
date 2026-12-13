# Install Quartermaster Lite on a HackberryPi CM5

**Preview 1 · 720 × 720 · Raspberry Pi OS Desktop**

| If you have | Start here |
| --- | --- |
| A working desktop you want to keep, including a working eMMC system | [Install just the app](#install-the-desktop-app) |
| A CM5 Lite without eMMC and a spare microSD card | [Write the preview image](#write-the-preview-image) |
| A ClockworkPi uConsole | [Follow the uConsole guide](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Install-on-uConsole) |

Choose **one** method. The image already contains Lite. Do not run the system installer over it. Physical panel, input, speaker and battery checks are still pending.

## Write the preview image

### 1. Confirm the storage

Check the [Compute Module 5 variant](https://pip.raspberrypi.com/categories/944-raspberry-pi-compute-module-5/documents/RP-008180-DS/cm5-datasheet.pdf). Use this card procedure only with a CM5 Lite without onboard eMMC and a working microSD boot slot. Keep your original media intact. A spare card of 32 GB or larger leaves room for the desktop and your files.

### 2. Download and verify the compressed image

Download [Quartermaster-Lite-CM5-720-preview1.img.xz](https://github.com/valleytechsolutions/quartermaster-lite/releases/download/v0.1.0-cm5-preview.1/Quartermaster-Lite-CM5-720-preview1.img.xz) and [SHA256SUMS.txt](https://github.com/valleytechsolutions/quartermaster-lite/releases/download/v0.1.0-cm5-preview.1/SHA256SUMS.txt) from [Preview 1](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.0-cm5-preview.1). Open a terminal in the download folder. Use the command for your computer.

**Windows PowerShell**

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\Quartermaster-Lite-CM5-720-preview1.img.xz | Format-List Hash
```

**Linux**

```sh
sha256sum Quartermaster-Lite-CM5-720-preview1.img.xz
```

**macOS**

```sh
shasum -a 256 Quartermaster-Lite-CM5-720-preview1.img.xz
```

The compressed file is **1,406,224,728 bytes**. Its SHA-256 should match the following value, ignoring letter case.

```text
607200b2ab4d182d8b79c6633d05b002929d745759489bf7c1f73fbf8be82628
```

Stop if the result differs. The extracted `.img` has a separate entry in the checksum file.

### 3. Write the card and start the desktop

1. Open [Raspberry Pi Imager](https://www.raspberrypi.com/documentation/computers/imager.html). Choose **Use custom** under the operating system and select the verified `.img.xz`.
2. Choose the spare card under Storage. **Writing erases everything on the selected drive.** Check the drive name and capacity, then write and allow verification to finish.
3. Eject the card safely and insert it with the HackberryPi powered off. Start the handheld and allow time for first boot and any restarts.
4. Complete Raspberry Pi OS setup with your own account. The image has no preset password, Wi-Fi credentials or SSH keys.
5. Sign in to the desktop. Lite should open automatically. Press **S** for Settings, **Esc** to return and **Esc** again to open the quit dialog. Confirm that you return to the desktop.

### 4. Reopen or change startup

Use the application menu or run this command from a desktop terminal.

```sh
quartermaster-lite --display sdl
```

To skip automatic launch for your account on the image, create the empty marker file below. Remove only that marker to restore startup on your next login.

```sh
mkdir -p "$HOME/.config"
touch "$HOME/.config/quartermaster-lite-no-autostart"
```

The image uses the [manufacturer's square panel configuration](https://github.com/ZitaoTech/HackberryPiCM5/tree/main/Operating%20System/RaspberryPi_OS). It omits a custom battery kernel module, the optional privileged radio service and RTL-SDR utilities. Features requiring these components may be unavailable. Lite opens at Home and leaves recording idle.

**To roll back**, save your work, shut down, remove the preview card and restore the original boot media. If the panel stays blank, verify the original system boots before changing display settings.

---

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
exec python3 -m qmlite --display sdl "$@"
EOF
  chmod 700 start-lite
)
```

### 5. Launch and check the controls

```sh
"$HOME/quartermaster-lite-p1/start-lite"
```

Look for eight Home tiles. Move the selection with the arrow keys, press **S** to open Settings and **Esc** to return. Press **Esc** on Home and confirm Quit. Run the same command to reopen Lite. Add `--no-splash` after the command to skip the opening animation.

The HackberryPi launcher uses full screen. On the desktop, append `--window` if you need a movable window for testing. For a square panel check, use full screen and inspect the edges and all four corner tiles.

### Remove the preview

Quit Lite first. The folder `~/quartermaster-lite-p1` contains the application, launcher, downloaded archive, settings in `profile` and saved data in `data`. Back up anything you want to keep, then move only that preview folder to the Trash. Leave shared system packages in place. No startup entry needs to be removed.

[Controls](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Controls) · [Hardware checks](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Hardware-checks) · [Troubleshooting](https://github.com/valleytechsolutions/quartermaster-lite/wiki/Troubleshooting)
