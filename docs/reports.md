# Wardrive reports

Open **Logs** and tap a log. From 0.1.11 its report opens, on Lite and on Typix. After a drive, **Open the report** on the
*Wardrive saved* page goes to the same place.

The grade, the counts, the speeds and the first findings come from Quartermaster's own report, so they match the
CardputerZero and the Raspberry Pi builds. The other pages use the larger screen for what those have no room for.

| Overview | Drive |
| :---: | :---: |
| ![Security grade, totals, new devices over time and findings](screens/report-overview.png) | ![Route colored by how much was found, with the alerts on it](screens/report-drive.png) |
| **Security** | **Signal** |
| ![Networks by encryption, and the open and outdated ones](screens/report-security.png) | ![Networks on every channel of each band, and their signal](screens/report-signal.png) |
| **Alerts** | **Networks** |
| ![What the alert log flagged during this drive](screens/report-alerts.png) | ![Every network, with its band, encryption, channel, time and signal](screens/report-networks.png) |

The pictures show made-up data.

| Page | What it shows |
| --- | --- |
| Overview | Security grade, totals, distance and time, new devices over the drive, findings, and links to the alerts, the aircraft and the mesh nodes of the same drive |
| Security | Networks by encryption, WPS, TKIP and hidden names, and a list of the open and outdated networks |
| Signal | Networks on every channel of 2.4, 5 and 6 GHz, and how strong they were |
| Drive | The route, colored by how much was found, with the alerts on it, and the speeds and rates. It has no street map, so it works offline |
| Alerts | Each device the alert log flagged during the drive, with its evidence, best signal and time |
| Networks | Every Wi-Fi network, every Bluetooth device and the names used most. The order can be strongest, weakest security, name or newest |
| Log | The file, what each site has, **Upload**, **Performance** and **Delete** |

Aircraft and mesh logs have a report too: an overview, a map, the list and the log page.

| Aircraft | Mesh |
| :---: | :---: |
| ![The closest, highest and fastest aircraft](screens/report-aircraft.png) | ![Mesh nodes where they say they are or where they were heard](screens/report-mesh.png) |

Typix shows the same pages at 1024 × 768:

![The overview on Typix](screens/report-typix.png)

Tap a network, a Bluetooth device or an alert to see every other time and place it was heard, in any log. Tap the map on
**Drive** to list what was heard at that spot. Both open [History](history.md).

## Keys

**Left** and **Right** change the page, **Up** and **Down** scroll. On Networks, **V** shows the next list and **S**
changes the order. **U**, **P** and **D** upload, show the performance page and delete, as before.

## Good to know

- A report is read on the device. Nothing is sent anywhere.
- It is not read while a wardrive or Recon runs, so that scanning is never slowed. It opens when the scan stops.
- Alerts come from the alert log in `recon`. If that file was deleted, the Alerts page is empty.
