"""A made-up finished drive for screenshots and tests: a route, networks on three bands, alerts, aircraft and nodes."""

import json
import math
import random
import time

from quartermaster.aircraft import adsb
from quartermaster.logbook import wigle
from quartermaster.lora import mesh
from qmlite import live

NAMES = ("Harbor Guest", "Lighthouse", "NETGEAR42", "Cove Coffee", "Anchor", "Spyglass", "TP-Link_88", "Driftwood", "Galley", "")
KINDS = (("[ESS]", 7), ("[WEP][ESS]", 1), ("[WPA-PSK-TKIP][ESS]", 2), ("[WPA2-PSK-CCMP][ESS]", 46),
         ("[WPA2-PSK-CCMP][WPS][ESS]", 16), ("[WPA2-PSK-CCMP][SAE-CCMP][ESS]", 14), ("[WPA3-SAE-CCMP][ESS]", 11),
         ("[WPA2-EAP-CCMP][ESS]", 5), ("[OWE-CCMP][ESS]", 2))
ALERTS = (("flock", "Flock camera", "Flock-2F81", "70:C9:4E:10:20:30", -58, "Flock address prefix and network name"),
          ("axon", "Axon body camera", "", "00:25:DF:31:42:53", -66, "Axon public address 00:25:DF"),
          ("airtag", "AirTag", "", "C3:10:22:33:44:55", -71, "Find My advertisement, separated from its owner"),
          ("camera", "Camera", "IPC-GATE", "9C:8E:CD:01:02:03", -79, "Camera vendor address"))


def spot(second, seconds):
    """Where the made-up drive is."""
    part = 2 * math.pi * second / seconds
    bend = .16 * math.sin(5 * part) + .07 * math.sin(11 * part + 1)
    return {"valid": True, "latitude": round(40.02 + (.021 + .008 * bend) * math.sin(part), 6),
            "longitude": round(-75.1 + (.034 + .012 * bend) * math.cos(part) + .004 * math.sin(3 * part), 6),
            "altitude": 30.0, "hdop": .8, "age_seconds": 0, "satellites": 11}


PAST = (("BLE", "C0:11:22:33:44:01", "Sample AirPods Pro"), ("WIFI", "B8:27:EB:00:00:02", "Cove Coffee"),
        ("BLE", "C0:11:22:33:44:03", "Sample Pixel Buds"), ("BLE", "C0:11:22:33:44:04", ""), ("WIFI", "B8:27:EB:00:00:05", "Harbor Guest"),
        ("BT", "C0:11:22:33:44:06", "Sample Car Kit"), ("WIFI", "B8:27:EB:00:00:07", "Lighthouse 5G"), ("BLE", "C0:11:22:33:44:08", "Sample Tile"),
        ("WIFI", "B8:27:EB:00:00:09", ""), ("BLE", "C0:11:22:33:44:0A", "Sample Galaxy Watch"), ("WIFI", "B8:27:EB:00:00:0B", "Spyglass"),
        ("BLE", "C0:11:22:33:44:0C", "Sample Speaker"))


def past(root, epoch, drives=5):
    """Earlier drives on the same way, a day and some hours apart, that met the same devices again. Newest path first."""
    (root / "logs").mkdir(parents=True, exist_ok=True)
    paths = []
    for drive in range(1, drives + 1):
        start, seconds = epoch - drive * 93_600, 1500 + 120 * drive
        path = wigle.new_log_path(root / "logs", start)
        writer = wigle.WigleWriter(path, "13")
        for second in range(0, seconds, 5):
            here = spot(second, seconds)
            for i, (kind, mac, name) in enumerate(PAST):
                if (i + drive) % 5 == 0:
                    continue                        # not around that day
                there = spot(90 + i % 3 * 450 + i // 3 * 4, 1500)
                away = math.hypot((here["latitude"] - there["latitude"]) * 111_195, (here["longitude"] - there["longitude"]) * 85_200)
                if away < 160:
                    device = {"mac": mac, "name": name, "channel": 6 + 30 * (i % 4 == 1), "frequency": 5180 if i % 4 == 1 else 2437,
                              "capabilities": "[WPA2-PSK-CCMP][ESS]"} if kind == "WIFI" else {"mac": mac, "name": name}
                    writer.write(kind, device, round(-48 - away / 4), here, start + second)
        writer.close()
        paths.append(path)
    return paths


def settle(app, seconds=20):
    """Wait until History has read the logs and answered."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        app.compose()
        app.step(0)
        if app.history.idle() and not app._calls:
            app.compose()
            if app.history.idle() and not app._calls:
                return
        time.sleep(.01)
    raise AssertionError("History did not finish")


def history_tour(app, root, epoch, shot):
    """Both searches, one device and the map, from made-up drives."""
    past(root, epoch)
    app.stale()
    app.home()
    app.open("Logs")
    shot("history-from-logs")
    app.open_history()
    page = app.screen
    settle(app)
    shot("history-find")
    page.choose(text="sample", kind="bluetooth")
    settle(app)
    shot("history-search")
    page.choose(text="C0:11:22:33:44:01")
    settle(app)
    page.open_row(app)
    settle(app)
    shot("history-device")
    app.screen.choose(index=1)
    app.screen.others(app)
    settle(app)
    shot("history-time-and-place")
    page = app.screen
    page.choose(view="Times")
    settle(app)
    shot("history-times-here")
    page.choose(view="Devices", at=page.at - 7200)
    settle(app)
    shot("history-nothing-then")
    page.pick_time(app)
    shot("history-when")
    app.pop()
    page.pick_place(app)
    app.screen.index = 0
    from quartermaster.ui.keys import Key
    app.screen.handle(Key("ENTER"), app)
    settle(app)
    app.screen.zoom(8)
    shot("history-map")
    app.home()


def write(root, epoch, networks=640, bluetooth=210, seconds=1580, seed=7):
    """Write the drive into root/logs and root/recon. Returns the path of its WiGLE log."""
    r, logs, recon = random.Random(seed), root / "logs", root / "recon"
    logs.mkdir(parents=True, exist_ok=True)
    recon.mkdir(parents=True, exist_ok=True)
    path = wigle.new_log_path(logs, epoch)
    writer = wigle.WigleWriter(path, "13")

    def fix(second):
        return spot(second, seconds)
    heard = []
    for i in range(networks):
        band = r.choices(live.BANDS, (44, 44, 12))[0]
        channel = r.choice((1, 1, 6, 6, 6, 11, 11, 3, 9) if band == "2.4" else (36, 40, 44, 48, 149, 149, 153, 157, 100, 116)
                           if band == "5" else (5, 21, 37, 37, 53, 69, 85, 101, 133))
        name = r.choice(NAMES)
        heard.append((seconds * r.random(), "WIFI", {
            "mac": "B8:27:%02X:%02X:%02X:%02X" % (i >> 8, i & 255, r.randrange(256), r.randrange(256)),
            "name": name + (" %d" % r.randrange(1, 99) if name and i % 4 else ""),
            "capabilities": r.choices([k for k, _ in KINDS], [n for _, n in KINDS])[0], "channel": channel,
            "frequency": live.frequency(channel, band)}, round(max(-94, min(-38, r.gauss(-72, 11))))))
    for i in range(bluetooth):
        heard.append((seconds * r.random(), "BLE", {"mac": "D0:03:%02X:%02X:%02X:01" % (i >> 8, i & 255, r.randrange(256)),
                                                    "name": r.choice(("", "", "", "JBL Flip", "Tile", "Watch"))},
                      round(max(-97, min(-45, r.gauss(-78, 9))))))
    for second, kind, device, rssi in sorted(heard, key=lambda item: item[0]):
        writer.write(kind, device, rssi, fix(second), epoch + int(second))
    writer.close()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(epoch))
    with open(recon / ("drive_%s.jsonl" % stamp), "w", encoding="utf-8") as out:
        for i, (category, label, name, address, rssi, evidence) in enumerate(ALERTS):
            second = 180 + i * 370
            here = fix(second)
            out.write(json.dumps({"time": epoch + second, "category": category, "label": label, "name": name, "address": address,
                                  "rssi_dbm": rssi, "evidence": evidence, "confidence": "medium", "alert": i < 3,
                                  "receiver": {"latitude": here["latitude"], "longitude": here["longitude"]}}) + "\n")
    sky = adsb.Sky()
    for i, flight in enumerate(("UAL1432", "SWA88", "", "N172QM", "JBU6", "DAL209")):
        plane = sky.planes["a%05x" % (4096 + i * 77)] = adsb.Plane("a%05x" % (4096 + i * 77), epoch + 60 * i)
        plane.heard(epoch + 90 * i + 40, {"flight": flight, "rssi": -9.5 - i * 2, "alt_baro": 3200 + i * 5400, "category": "A3"})
        if i != 2:
            plane.place((4.2 + i * 9, 40.02 + .06 * math.sin(i), -75.1 + .09 * math.cos(i * 2), 3200 + i * 5400, 140.0 + i * 55, 40.0 * i,
                         epoch + 90 * i))
            plane.place((21.0 + i * 11, 40.2, -75.3, 9000, 200.0, 40.0, epoch + 90 * i + 30))
    adsb.write(adsb.file_for(path), sky, epoch + seconds)
    nodes = mesh.Mesh()
    for i, (network, name) in enumerate((("meshtastic", "Harbor Base"), ("meshtastic", "Ridge Relay"), ("meshcore", "Pier 9"),
                                         ("meshtastic", ""), ("meshcore", "Dock Room"))):
        number = "%08x" % (0xA1B2C300 + i) if network == "meshtastic" else "%016x" % (0x5EA0C0DE << 32 | i)
        seen, here = epoch + 200 * i, fix(200 * i)
        point = [-84 - i * 7, 6.5 - i * 2, i % 3, here["latitude"], here["longitude"], 5, seen]
        nodes.nodes[network, number] = mesh.Node.restore(
            [network, number, number * 4 if network == "meshcore" else "", name, "", "ROUTER" if i == 1 else "CLIENT", seen, seen + 90,
             3 + i * 4, point, point, point, [here["latitude"] + .01, here["longitude"] - .008, seen] if i % 2 == 0 else None])
    mesh.write(mesh.file_for(path), nodes, epoch + seconds)
    return path


def match_tour():
    """Quartermaster's sample tour opens its report as a page of its own, above the log. Give it one of ours to open."""
    from qmreport.screens import LogReport
    handle = LogReport.handle

    def open_or_handle(self, key, app):
        if key == "R":
            app.push(LogReport(self.entry))
            read(app)
            return True
        return handle(self, key, app)
    LogReport.handle = open_or_handle


def read(app):
    """Wait for the report on screen."""
    app.compose()
    while app.screen.reader is not None:
        app.screen.reader.join(30)
        app.step(0)


def tour(app, root, epoch, shot):
    """Every page of the three kinds of report, from a made-up drive."""
    from qmreport.screens import LogReport
    path = write(root, epoch)
    app.stale()
    app.home()
    app.open("Logs")
    for kind, wanted in (("drive", path), ("aircraft", adsb.file_for(path)), ("mesh", mesh.file_for(path))):
        app.push(LogReport(next(entry for entry in app.log_files(refresh=True) if str(entry["path"]) == str(wanted))))
        read(app)
        for tab in app.screen.tabs:
            app.screen.choose(tab=tab)
            shot("%s-report-%s" % (kind, tab.lower()))
        if kind == "drive":
            app.screen.choose(tab="Networks")
            app.screen.look("Names")
            shot("drive-report-names")
        app.pop()
    app.home()
