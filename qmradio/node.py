"""The 6 GHz node modes (Biscuit and JCMK) with the Wi-Fi country held for as long as they run.

Quartermaster's helper runs the node and skips a channel that Linux refuses. Linux can go back to a country without
6 GHz at any moment, and then the node would say that it scans while it hears nothing.
"""

import threading

from quartermaster.system import hardware

from qmradio import country, nl80211
from qmradio.client import Client


class NodeCountry:
    """Put in front of the connection that a node link opens on its own thread before it looks for an adapter."""

    EVERY = 5.0              # seconds between two looks at the country while a node runs

    def __init__(self, cfg, connect=Client, netlink=nl80211.Netlink):
        self.cfg, self.connect, self.netlink = cfg, connect, netlink
        self.run = None

    def attach(self, link):
        original = link.connect

        def connect():
            keeper = country.Keeper(self.cfg)
            self.ask(keeper.start)
            self.run = run = threading.Event()
            threading.Thread(target=self.hold, args=(run, link, keeper), daemon=True, name="node-country").start()
            return original()
        link.connect = connect

    def ask(self, what):
        """keeper.start or keeper.hold over connections of its own. A node also starts without the scan service."""
        client = netlink = None
        try:
            client, netlink = self.connect(), self.netlink()
            changed = what(client, netlink)
        except (OSError, RuntimeError, ValueError):
            return None
        finally:
            for opened in (client, netlink):
                if opened is not None:
                    opened.close()
        if changed:
            hardware.forget_radios()
        return changed

    def hold(self, run, link, keeper):
        while not run.wait(self.EVERY) and run is self.run and link.running:
            self.ask(keeper.hold)
