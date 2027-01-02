"""Raw LoRa packets, kept as Kismet's LoRaPipe source keeps them: a PCAP with LoRaTAP headers that Wireshark reads.

Beside it goes a .lora.jsonl with what a LoRaTAP header has no room for: where you were, the exact bandwidth, and the
node. It is the packet log of Quartermaster Desktop, which opens both. Message text is never written to it.

Both stay in quartermaster/lora on this device. No site takes raw packets, so nothing here is uploaded.
"""

import json
import os
from pathlib import Path
import shutil
import time

from quartermaster.logbook import wigle
from quartermaster.system import faults

from qmrecord import loratap

FORMAT = "quartermaster-lora-1"
# The packet log's own words for what quartermaster.lora.session calls a packet.
KINDS = {"Message": "text", "Channel message": "group_text", "Direct message": "direct_text", "Node info": "nodeinfo",
         "Position": "position", "Advert": "advert", "Ack": "ack", "Request": "request", "Response": "response",
         "Path": "path", "Trace": "trace"}
PCAP, LOG = ".lora.pcap", ".lora.jsonl"
SYNC_SECONDS = 30.0
MAX_BYTES = 64 * 1024 * 1024
MIN_FREE = 64 * 1024 * 1024
PART = ".part"


def _hidden(folder, stem, end):
    return folder / (".%s%s%s" % (stem, end, PART))


def recover(folder):
    """Give the files of a capture that a crash ended their names."""
    done = []
    for part in sorted(Path(folder).glob(".quartermaster_*.lora.*" + PART)):
        target = part.with_name(part.name[1:-len(PART)])
        if not target.exists():
            os.replace(part, target)
            done.append(target)
    return done


class Capture:
    """One capture, on the radio's thread. Nothing is made on disk before the first packet."""

    def __init__(self, folder, app, free=lambda path: shutil.disk_usage(path).free):
        self.folder, self.app, self.free = Path(folder), app, free
        self.stem = None
        self.packets = self.size = 0
        self.full = False
        self._pcap = self._log = None
        self._synced = 0.0

    def _open(self, epoch):
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        serial = 0
        while True:
            stem = wigle.log_filename(epoch, serial)[:-len(".wigle.csv")]
            if not any(path.exists() for end in (PCAP, LOG)
                       for path in (self.folder / (stem + end), _hidden(self.folder, stem, end))):
                break
            serial += 1
        self._pcap = loratap.PCAPWriter(_hidden(self.folder, stem, PCAP))
        self.stem = stem
        self._log = open(_hidden(self.folder, stem, LOG), "x", encoding="utf-8")
        self._line({"rec": "header", "format": FORMAT, "app": self.app, "started": round(epoch, 3), "radios": []})
        self._synced = time.monotonic()

    def _line(self, record):
        text = json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n"
        self._log.write(text)
        self.size += len(text)

    def take(self, profile, raw, rssi, snr, packet, epoch, place, kind, radio):
        """One packet. Without the time it cannot be placed in a PCAP, so it is left out."""
        if self.full or epoch < wigle.MIN_EPOCH:
            return
        try:
            if self.size >= MAX_BYTES:
                self._close()           # this packet is the first of the next file
            if self._pcap is None:
                self._open(epoch)
            settings = {"frequency_hz": profile.frequency_hz, "bandwidth_hz": profile.bandwidth_hz,
                        "spreading_factor": profile.spreading_factor, "coding_rate": profile.coding_rate,
                        "sync_word": profile.sync_word}
            self._pcap.append({"raw_hex": bytes(raw).hex(), "profile": settings, "snr_db": snr, "rssi_dbm": rssi,
                               "crc_ok": True, "timestamp": epoch})
            self.size += 16 + loratap.HEADER_SIZE + len(raw)
            packet = packet or {}
            record = {"rec": "packet", "t": round(epoch, 3), "network": profile.protocol,
                      "node": packet.get("node") or "", "name": packet.get("name") or "",
                      "short": packet.get("short_name") or "", "role": packet.get("role") or "", "kind": KINDS.get(kind, "other"),
                      "to": "", "channel": None, "rssi": rssi, "snr": snr, "hops": packet.get("hops"),
                      "lat": round(place[0], 7) if place else None, "lon": round(place[1], 7) if place else None,
                      "acc": place[2] if place else None, "radio": radio, "ch": profile.label,
                      "freq": profile.frequency_hz, "bw": profile.bandwidth_hz, "sf": profile.spreading_factor,
                      "dec": "decoded" if packet else "raw", "bytes": len(raw)}
            if packet.get("position"):
                record["node_lat"], record["node_lon"] = packet["position"][:2]
            self._line(record)
            self.packets += 1
            self.sync()
        except ValueError:
            # Not a packet a PCAP can hold. The next one may be.
            faults.note("Saving raw LoRa packets")
        except OSError:
            # The mesh log goes on without it.
            faults.note("Saving raw LoRa packets")
            self.full = True
            self._close()

    def sync(self, force=False):
        if self._pcap is None or not force and time.monotonic() - self._synced < SYNC_SECONDS:
            return
        self._synced = time.monotonic()
        if self.free(self.folder) < MIN_FREE:
            self.full = True
            self._close()
            return
        self._pcap.flush()
        self._log.flush()
        os.fsync(self._log.fileno())

    def _close(self):
        """Give the files their names. The next packet begins new ones, unless the card is full."""
        pcap, log, stem = self._pcap, self._log, self.stem
        self._pcap = self._log = self.stem = None
        self.size = 0
        for stream in (pcap, log):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    faults.note("Saving raw LoRa packets")
        if stem is None:
            return
        for end in (PCAP, LOG):
            part = _hidden(self.folder, stem, end)
            try:
                if part.exists():
                    os.replace(part, self.folder / (stem + end))
            except OSError:
                faults.note("Saving raw LoRa packets")

    def finish(self):
        self._close()

    def discard(self):
        """Throw away what this capture holds open."""
        stem = self.stem
        self._close()
        if stem is not None:
            for end in (PCAP, LOG):
                (self.folder / (stem + end)).unlink(missing_ok=True)
