"""What a report shows beyond Quartermaster's own numbers: the route, every channel, every network and the alerts.

Quartermaster's report gives the grade, the counts, the speeds and the findings, and stays the authority on them. This
reads the same rows once more and keeps what a larger screen has room for. Nothing here talks to a radio or a site.
"""

import csv
import json
from pathlib import Path
import time

from quartermaster.aircraft import adsb
from quartermaster.logbook import wigle
from quartermaster.logbook.tracker import WIFI, distance_m
from quartermaster.lora import mesh
from quartermaster.modes import report

MARGIN = 120                    # seconds an alert may come before the first row of a drive or after its last
MAX_ALERT_LINES = 200_000
WEAK = ("OPEN", "WEP", "WPA")
# A network as the lists show it.
MAC, NAME, SECURITY, CHANNEL, BAND, RSSI, FIRST, LAT, LON = range(9)


def drive(paths, recon=None, cancelled=lambda: False):
    """The report on one drive: Quartermaster's dictionary, with "more" added to it."""
    found = report.analyze(paths, cancelled=cancelled)
    found["more"] = more = _rows(paths, cancelled)
    more["alerts"] = alerts(recon, found["started"], found["ended"], cancelled) if recon is not None else []
    more["companions"] = companions(paths)
    return found


def _rows(paths, cancelled):
    wifi, blue, minutes, channels = {}, {}, {}, {band: {} for band in report.BANDS}
    known, days = {}, {}
    route, line, last, count = [], [], None, 0
    for path in paths:
        for row in wigle.rows(path):
            count += 1
            if not count % report.CHECK_ROWS and cancelled():
                raise report.Cancelled()
            if row is None:
                continue
            is_wifi, when = row[13] == WIFI, report._epoch(row[3], days)
            rssi = max(-127, min(0, int(row[6])))
            try:
                lat, lon = float(row[7]), float(row[8])
                if not (-90 <= lat <= 90 and -180 <= lon <= 180) or abs(lat) < 1e-6 and abs(lon) < 1e-6:
                    lat = lon = None
            except ValueError:
                lat = lon = None
            group, key = (wifi, row[0]) if is_wifi else (blue, row[13] + row[0])
            device = group.get(key)
            new = device is None
            if new:
                if len(wifi) + len(blue) >= report.MAX_DEVICES:
                    continue
                label = channel = band = ""
                if is_wifi:
                    label = report._security(row[2], known)[0]
                    channel = int(row[4]) if row[4].isdigit() else 0
                    band = report._band(row[5], channel)
                    if band and channel:
                        channels[band][channel] = channels[band].get(channel, 0) + 1
                group[key] = [row[0], row[1], label, channel, band, rssi, when, lat, lon]
                if when is not None:
                    pair = minutes.setdefault(when // 60, [0, 0])
                    pair[not is_wifi] += 1
            else:
                if row[1] and not device[NAME]:
                    device[NAME] = row[1]
                if rssi > device[RSSI]:
                    device[RSSI] = rssi
                    if lat is not None:
                        device[LAT], device[LON] = lat, lon
            # The route takes the same steps as the distance in Quartermaster's report.
            if when is not None and lat is not None and (last is None or when > last[0]):
                gap, step = (when - last[0], distance_m(last[1:], (lat, lon))) if last else (0, 0)
                if last is None or gap > report.GAP_SECONDS or step / gap > report.JUMP_MPS:
                    line = [[lat, lon, 0]]
                    route.append(line)
                    last = (when, lat, lon)
                elif step >= report.ROUTE_STEP_M:
                    line.append([lat, lon, 0])
                    last = (when, lat, lon)
                elif gap >= 60:
                    last = (when, lat, lon)
            if new and line:
                line[-1][2] += 1
    names = {}
    for device in wifi.values():
        if device[NAME]:
            names[device[NAME]] = names.get(device[NAME], 0) + 1
    return {"wifi": list(wifi.values()), "bluetooth": list(blue.values()), "minutes": minutes, "channels": channels,
            "route": route, "names": sorted(names.items(), key=lambda item: (-item[1], item[0].lower()))}


def stamp_of(path):
    """Seconds since 1970 from the name of an alert log, or None."""
    try:
        return report._epoch(time.strftime("%Y-%m-%d %H:%M:%S", time.strptime(Path(path).name[6:21], "%Y%m%d-%H%M%S")), {})
    except ValueError:
        return None


def alerts(folder, started, ended, cancelled=lambda: False):
    """The devices the alert log of this drive flagged, newest first, one entry for each device and kind."""
    found, lines = {}, 0
    if started is None:
        return []
    for path in sorted(Path(folder).glob("drive_*.jsonl")):
        stamp = stamp_of(path)
        if stamp is None or stamp > ended + MARGIN:
            continue
        try:
            # A log is written to until its drive ends, so one that was finished before this drive has nothing on it.
            if path.stat().st_mtime < started - MARGIN:
                continue
            source = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with source:
            for text in source:
                lines += 1
                if lines > MAX_ALERT_LINES:
                    break
                if not lines % report.CHECK_ROWS and cancelled():
                    raise report.Cancelled()
                try:
                    record = json.loads(text)
                    when = float(record["time"])
                    category = str(record["category"])
                except (ValueError, KeyError, TypeError):
                    continue
                if not started - MARGIN <= when <= ended + MARGIN or record.get("ignored") or record.get("skipped"):
                    continue
                key = category, record.get("address") or record.get("name")
                rssi = record.get("rssi_dbm", record.get("rssi"))
                rssi = rssi if isinstance(rssi, (int, float)) else None
                item = found.get(key)
                if item is None:
                    item = found[key] = {"time": when, "category": category, "label": str(record.get("label") or category),
                                         "name": "", "address": str(record.get("address") or ""), "rssi": None,
                                         "evidence": "", "alert": False, "place": None, "confidence": ""}
                item["alert"] = item["alert"] or bool(record.get("alert"))
                for field in ("name", "evidence", "confidence"):
                    item[field] = str(record.get(field) or "") or item[field]
                here = record.get("receiver")
                if item["place"] is None or rssi is not None and (item["rssi"] is None or rssi > item["rssi"]):
                    if isinstance(here, dict) and isinstance(here.get("latitude"), (int, float)) and \
                            isinstance(here.get("longitude"), (int, float)):
                        item["place"] = here["latitude"], here["longitude"]
                if rssi is not None and (item["rssi"] is None or rssi > item["rssi"]):
                    item["rssi"] = rssi
    return sorted(found.values(), key=lambda item: (not item["alert"], -item["time"]))


def companions(paths):
    """{"aircraft": (path, how many), "mesh": …} for the other files the same drive saved."""
    out = {}
    for kind, module, field in (("aircraft", adsb, "aircraft"), ("mesh", mesh, "nodes")):
        for path in paths:
            other = Path(module.file_for(path))
            try:
                if other.is_file():
                    out[kind] = other, len(module.load(other)[field])
                    break
            except (OSError, ValueError, EOFError):
                continue
    return out


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def sky(path):
    """The aircraft of one file, closest first, with how far away each was."""
    data, far = adsb.load(path), {}
    try:
        with open(adsb.summary_path(path), encoding="utf-8", newline="") as source:
            for row in csv.reader(source):
                if len(row) > 15:
                    far[row[0]] = [float(row[i]) if row[i].replace(".", "", 1).isdigit() else None for i in (8, 15)]
    except OSError:
        pass
    items = []
    for plane in data["aircraft"]:
        if not isinstance(plane, dict) or not plane.get("hex"):
            continue
        lat, lon = _number(plane.get("lat")), _number(plane.get("lon"))
        near, furthest = far.get(plane["hex"], (None, None))
        items.append({"id": str(plane["hex"]).upper(), "name": str(plane.get("flight") or "").strip(),
                      "place": (lat, lon) if None not in (lat, lon) else None, "rssi": _number(plane.get("rssi")),
                      "altitude": 0 if plane.get("alt_baro") == "ground" else _number(plane.get("alt_baro")),
                      "ground": plane.get("alt_baro") == "ground", "speed": _number(plane.get("gs")),
                      "squawk": str(plane.get("squawk") or ""), "near": near, "far": furthest,
                      "last": data["now"] - (_number(plane.get("seen")) or 0)})
    items.sort(key=lambda item: (item["near"] is None, item["near"] or 0, item["id"]))
    return {"kind": "aircraft", "items": items}


def nodes(path):
    """The mesh nodes of one file, strongest first."""
    items = []
    for node in mesh.load(path)["nodes"]:
        if not isinstance(node, dict) or not node.get("node_id"):
            continue
        own, near = node.get("reported"), node.get("closest")
        spot = next((place for place in (own, near) if isinstance(place, dict) and _number(place.get("lat")) is not None
                     and _number(place.get("lon")) is not None), None)
        items.append({"id": str(node["node_id"]), "name": str(node.get("name") or ""), "network": str(node.get("network") or ""),
                      "role": str(node.get("role") or ""), "rssi": _number(node.get("rssi")), "snr": _number(node.get("snr")),
                      "hops": node.get("hops") if isinstance(node.get("hops"), int) else None,
                      "heard": _number(node.get("heard")) or 0, "own": spot is not None and spot is own,
                      "place": (spot["lat"], spot["lon"]) if spot else None, "last": _number(node.get("last_seen"))})
    items.sort(key=lambda item: (item["rssi"] is None, -(item["rssi"] or 0), item["id"]))
    return {"kind": "mesh", "items": items}


def extra_findings(found):
    """More sentences for the overview, after Quartermaster's own."""
    more, out = found["more"], []
    raised = [item for item in more["alerts"] if item["alert"]]
    if raised:
        kinds = {}
        for item in raised:
            kinds[item["label"]] = kinds.get(item["label"], 0) + 1
        most = sorted(kinds.items(), key=lambda item: (-item[1], item[0]))[:3]
        out.append((report.WARN, "%s: %s." % ("1 alert" if len(raised) == 1 else "%d alerts" % len(raised),
                                              ", ".join("%s (%d)" % item for item in most))))
    for band in report.BANDS:
        seen = more["channels"][band]
        total = sum(seen.values())
        if total >= 20:
            channel, count = max(seen.items(), key=lambda item: (item[1], -item[0]))
            out.append((report.INFO, "%s GHz is busiest on channel %d: %d%% of its networks." % (
                band, channel, round(100 * count / total))))
    if more["names"] and more["names"][0][1] > 2:
        name, count = more["names"][0]
        out.append((report.INFO, "Most used name: %s, on %s access points." % (name, "{:,}".format(count))))
    return out
