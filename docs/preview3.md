# HackberryPi CM5 Preview 3

Lite 0.1.2 corrects hardware provisioning and navigation problems in Preview 2.

## Interface

Settings, Radio, Hardware, Wi-Fi connection and choice lists use native 720 × 720 layouts. Tap a row to open it. Drag a list vertically to move its viewport, or drag the wider scrollbar to reach another part of the list. Scrolling stops at the ends and does not activate a row when the finger lifts. Back remains at the upper left. The dedicated session uses a flat pointer acceleration profile.

Home Wi-Fi is near the top of Settings. Tap a network, type its password with the physical keyboard and press Enter. Its status line shows the connected address. No Tab key is required for this flow.

## Radio support in the image

The image installs Quartermaster's radio helper and socket, its USB access rules, the login user's required groups, and RTL-SDR tools. Preview 2 contained the application sources but omitted these operating system components.

On first launch, select the actual country where the device is operating. The dedicated image applies that choice to Linux Wi-Fi as well as Quartermaster's node and LoRa configuration. Country changes wait until collection is stopped. Driver and regulatory restrictions still apply; the setting cannot turn an unsupported or disabled channel into a usable one.

Radio → LoRa uses supported CH341/SX1262 USB radios, including MeshStick and MeshToad. It shares Quartermaster's listener, logging, ownership and recovery code. USB discovery is explicitly enabled for Lite; Cardputer cap GPIO and SPI are disabled on the Hackberry. Settings omit the Cardputer's cap power, Grove UART and top-port wiring options.

Wi-Fi and Bluetooth scanning, classification, alert timing, GPS fix gating and ordinary drive logging retain the bundled Quartermaster implementation. A USB label alone does not establish compatibility: the receiver still needs a supported Linux driver or protocol. Normal Bluetooth collection is BLE discovery, not full Bluetooth Classic capture.

## Acceptance

Automated tests exercise list gestures, pointer events, direct row actions, radio selection and simulated USB removal/reconnection. Image verification checks the installed files, packages, permissions, services, driver firmware and filesystem integrity. Emulator timing is not a handheld throughput measurement.

Physical checks still required for this replacement image: boot on the Hackberry, Q20 and touchscreen operation, actual 6 GHz reception on the ALFA adapter, a supported USB LoRa radio, GPS fix, speaker alerts, and a sustained drive saved successfully. Keep the working card while testing. Do not describe the 6 GHz report as physically resolved until reception has been checked.
