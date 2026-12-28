# Preview 3 image contents

The dedicated image extends the public [Preview 2 CM5/Q20 image](https://github.com/valleytechsolutions/quartermaster-lite/releases/tag/v0.1.1-cm5-preview.2). It retains that image's Raspberry Pi kernel, display overlay, dedicated Labwc session, first-boot key setup, battery integration and audio configuration.

The application is Lite 0.1.2 with the Quartermaster 1.5.2 core pinned to `1245e55c593cf017afc3a23f67ae4c1e2826a79e`. The full runtime source and licenses are installed under `/opt/qm-panel`. `/opt/qm-panel/SHA256SUMS` records the installed files, and `/etc/quartermaster-lite/build.json` records the source and base-image identifiers. The release's `BUILD.json` additionally records the compressed and uncompressed image sizes and hashes.

The added OS packages are `rtl-sdr` and `librtlsdr0`, version `2.0.2-2+b1`, from Debian trixie arm64. Their downloads were checked against the Debian package index. The image also includes wireless-tools `30~pre9-18+b1`, iw 6.9, NetworkManager 1.52.1, BlueZ 5.82, MediaTek firmware `1:20260519-1~bpo13+1+rpt4` and wireless-regdb `2026.09.03-1~deb13u1`. Both bundled Raspberry Pi kernel module sets contain `mt7921u`.

[`install-radio-support.sh`](../packaging/appliance/install-radio-support.sh) installs the pinned core's radio helper, systemd service/socket and USB access rules, plus the dedicated image's NetworkManager policy and validated country helper. It adds the local application account to the required device groups. It is an image-assembly script for this dedicated `pi` account, not a general desktop installer.

The build checks application file hashes, imports, installed package consistency, enabled services, user groups, driver firmware, boot settings and filesystems. The distributed image has no saved Wi-Fi connections, account keys, device SSH host keys or drive logs. SSH host keys are generated on the device; remote sign-in uses a user-supplied public key.

Those checks do not establish physical reception, battery accuracy, speaker output or sustained throughput on a Hackberry. See [the acceptance checklist](preview3.md#acceptance).
