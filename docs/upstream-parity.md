# Collection-core update candidate

The source checkout advances the separate Lite and Typix core pins to
Quartermaster 1.5.19, based on upstream commit
`875c97c966b85203e5fab0f672f6aa76ee706798`. This does not replace either
product's profile, launcher, package, display layout or hardware configuration.
Previously published 0.1.5 packages and preview images retain their original
core versions until a new package or image is released.

Two existing desktop integration changes are retained above upstream: the
`QM_RADIO_SOCKET` override must reach isolated scan workers, and Typix CSV
headers must recognize the `typix` display profile. The original authorship of
both changes is retained in the pinned core history.

| Area | Source candidate | Validation boundary |
| --- | --- | --- |
| Long-drive recording | Upstream bounded recent-device and summary caches, journal compaction, writes that no longer hold up scans on a slow card, and recovery after storage trouble | Synthetic logs and automated regressions; physical long drives remain separate |
| Collection scheduling | Current adaptive/shared-channel settings and managed-worker recovery | Built-in NetworkManager scanning remains independent; absolute absence of radio overlap is not promised |
| Bluetooth | Current quiet-session recovery, scanner lifetime and diagnostic changes | Simulated scanner tests do not prove USB or kernel-driver reliability |
| Desktop helper routing | Separate Lite and Typix sockets, including isolated workers | Both desktop packages retain independent services and non-login helper accounts |
| Radio navigation | Lite shows four rows at a time with a scrollbar and uses upstream descriptions for additional entries | The receive-only Spectrum and host-tool status entries remain reachable without overflowing the CM5 layout |
| Aircraft source selection | Lite preserves its receiver identity and supplies the device list expected by the newer core | Missing or different selected USB devices do not silently change the aircraft source |
| Handheld settings | Lite keeps one aircraft selector and hides the newer Cardputer GPIO and power controls | Generic USB receiver and node settings remain available |
| GNSS | Upstream checksum-checked NMEA and gpsd support, including 460800-baud probing | LG290P correction forwarding, NTRIP setup and detailed RTK status are not implemented by this update |
| Upload services | Current upstream service integrations are included | Credentials remain in each user's existing profile; no account import or service upload is performed by the update |
| Typix | Native 48 kHz stereo conversion, management-port exclusion and display metadata are retained | CM4/CM5 physical acceptance remains separate |
| Cardputer-specific hardware | Cardputer-only Scout and top-board paths remain gated by the platform profile | Generic USB/node support does not imply support for Cardputer GPIO attachments |

The standard desktop package now installs the runtime tools its interface
depends on, including audio conversion, TLS certificates, receiver tools and
cryptography support. This also applies when optional package recommendations
are disabled. The helper keeps the upstream systemd restrictions.

The update is tested in a disposable Linux guest with networking disabled and
synthetic data. Test results are reported separately from native performance
thresholds, physical adapters, audio hardware and overnight acceptance.
