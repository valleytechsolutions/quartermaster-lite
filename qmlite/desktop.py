"""Desktop lifecycle: a private radio socket and one application per saved profile."""
import fcntl
import os
from pathlib import Path

SOCKET = "/run/quartermaster-lite/radio.sock"


def configure():
    if os.environ.get("QMLITE_DESKTOP") != "1":
        return
    # Spawned scan workers import the core directly, so the process-local
    # wrapper alone cannot select this package's helper for them.
    private_socket = os.environ.setdefault("QM_RADIO_SOCKET", SOCKET)
    from quartermaster.radio import helper_client
    original = helper_client.Client

    class DesktopClient(original):
        def __init__(self, path=private_socket, connect=None):
            super().__init__(path=path, connect=connect)

    helper_client.Client = DesktopClient
    # The node modes read WORDS, everything else PI_WORDS.
    for words in (helper_client.WORDS, helper_client.PI_WORDS):
        words.update(missing="Lite radio helper missing. Install the desktop .deb package.",
                     no_group="Run quartermaster-lite-setup-user, then log out and back in.")


class AlreadyRunning(Exception):
    pass


class Instance:
    """A lock lives beside the configuration and is released even after a crash."""
    def __init__(self, config):
        self.path = Path(config).parent / "lite.lock"
        self.fd = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.fd)
            self.fd = None
            raise AlreadyRunning("Quartermaster Lite is already running with this profile.") from None
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
