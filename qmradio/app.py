"""What both apps add to Quartermaster's own: the scan service, the country Linux applies, and the live survey."""

import threading

from qmradio import country, drive, node

# Settings of the older scanner. They change nothing while the scan service works, so they are not offered then.
OLDER = frozenset(("wifi_channel_priority", "direct_scan", "radio_tuning", "deep_scan_all"))
SPARE = "A spare USB adapter listens for cameras and attacks. Your only USB adapter always scans. Off finds the most networks."


class ScanApp:
    """Mixed into an app in front of Quartermaster's."""

    scan_country = ""            # what Linux applies now
    scan_guess = False           # it came from the time zone: nobody has chosen yet
    scan_problem = None          # None until asked, "" when the service works, else why it does not
    _country_busy = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.node_country = node.NodeCountry(self.cfg)
        for link in (self.biscuit, self.jcmk):
            self.node_country.attach(link)

    def apply_country(self, say=False):
        """Ask Linux for the country on a thread of its own. Without it every 6 GHz channel stays switched off."""
        if self._country_busy:
            return
        self._country_busy = True
        cfg = {key: self.cfg.get(key) for key in ("country", "country_set")}

        def work():
            try:
                now, guess, why = drive.set_country(cfg)
            except Exception as exc:     # a wireless stack nobody has met must not stop the app
                now, guess, why = "", False, str(exc) or type(exc).__name__

            def finished():
                self._country_busy = False
                self.scan_country, self.scan_guess, self.scan_problem = now, guess, why
                self.dirty = True
                wanted = country.wanted(self.cfg)[0]
                if (cfg["country"], cfg["country_set"]) != (self.cfg.get("country"), self.cfg.get("country_set")):
                    self.apply_country(say)      # changed again meanwhile
                elif say and not why:
                    self.toast("Wi-Fi country set to %s." % now if now == wanted else
                               "Linux kept the Wi-Fi country %s." % (now or "unset"))
            self.on_screen_thread(finished)
        threading.Thread(target=work, daemon=True, name="wifi-country").start()

    def suggested_country(self):
        """The country the picker starts on: the one chosen, else where the time zone is."""
        return self.cfg.get("country") if self.cfg.get("country_set") else country.from_zone() or self.cfg.get("country")

    def change(self, key, value):
        super().change(key, value)
        if key == "country":
            self.apply_country(say=True)

    def survey(self):
        """The live channel picture of whatever is collecting, or None."""
        source = self.drive if self.wardriving else self.recon if self.recon_running else None
        found = getattr(source, "survey", None)
        return found() if callable(found) else None

    def scan_cards(self, cards):
        """Hardware's cards, with one true line about channels instead of the older scanner's."""
        from quartermaster.system.language import message
        from quartermaster.ui.gfx import AMBER, GREEN, MUTED
        older = message("Channel priority")
        if self.scan_problem is None:
            return cards
        if self.scan_problem:
            card = {"tag": "SCAN", "color": AMBER, "title": "Scanning the slower way", "right": "",
                    "detail": self.scan_problem, "detail_color": AMBER}
        else:
            where = self.scan_country if self.scan_country not in ("", "00") else ""
            wanted = country.wanted(self.cfg)[0]
            refused = not where and bool(wanted)
            detail = "Every radio shares one list of channels." if where else \
                "Linux has no Wi-Fi rules for it, so 6 GHz stays off. Install wireless-regdb." if refused else \
                "Choose your country in Settings. Linux keeps 6 GHz off without one."
            card = {"tag": "SCAN", "color": GREEN if where else AMBER, "right": "", "detail": detail,
                    "detail_color": MUTED if where else AMBER,
                    "title": "Channels for country %s" % where if where else
                    "Linux did not take country %s" % wanted if refused else "Wi-Fi country not set"}
        at = next((i for i, c in enumerate(cards) if str(c.get("title", "")).startswith(older)), None)
        if at is None:
            at = sum(1 for c in cards if c.get("tag") in ("!", "USB", "INT"))
            return cards[:at] + [card] + cards[at:]
        return cards[:at] + [card] + cards[at + 1:] if not self.scan_problem else cards[:at] + [card] + cards[at:]

    def scan_items(self, items):
        """Settings without the ones that do nothing now."""
        if self.scan_problem != "":
            return items
        return [(*item[:3], SPARE) if item[0] == "deep_scan" else item for item in items if item[0] not in OLDER]
