"""Quartermaster update service: installs the newest released package of this app, and nothing else.

systemd starts it as root when a member of the quartermaster-radio group asks. The request names a version and no
address, file or command: the service looks the release up on GitHub itself, checks the package against the release's
size and SHA-256, and hands it to apt after the app has closed. An older or equal version is refused.
"""

import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from qmupdate import releases  # noqa: E402

PRODUCTS = {"quartermaster-typix": ("qtypix", "quartermaster-typix"),
            "quartermaster-lite-desktop": ("qmlite", "quartermaster-lite")}
IDLE_EXIT, CLOSE_SECONDS, LOCK_SECONDS = 30.0, 45.0, 300
STEP = 0.1                                   # s between two progress reports
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
       "DEBIAN_FRONTEND": "noninteractive", "NEEDRESTART_SUSPEND": "1", "APT_LISTCHANGES_FRONTEND": "none"}


class Gone(Exception):
    """The one who asked left before anything was installed."""


def run(*command, **extra):
    return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ENV,
                          text=True, errors="replace", check=False, **extra)


def installed(package, run=run):
    """The installed version, or None unless the package is wholly installed."""
    found = run("dpkg-query", "-W", "-f", "${db:Status-Status} ${Version}", package)
    state, _, version = found.stdout.strip().partition(" ")
    return version if found.returncode == 0 and state == "installed" else None


def trouble(output):
    """The last thing apt complained about, short enough for the screen."""
    lines = [line.strip() for line in output.splitlines()]
    said = [line for line in lines if re.match(r"(E|dpkg(-deb)?|dpkg: error.*):", line)] or [line for line in lines if line]
    return "".join(c for c in (said[-1] if said else "") if c.isprintable())[:200]


class Job:
    def __init__(self, package, tell, run=run, opener=None, clock=time.monotonic, sleep=time.sleep,
                 folder=None, etc=Path("/etc")):
        self.package, self.tell, self.run, self.opener = package, tell, run, opener
        self.clock, self.sleep, self.folder, self.etc = clock, sleep, folder, etc
        self.module, self.name = PRODUCTS[package]

    def running(self):
        return self.run("pgrep", "-f", "python3.*-m " + self.module).returncode == 0

    def install(self, wanted):
        """Returns the version now installed. Raises ReleaseError with words for the person."""
        refuse = releases.ReleaseError
        if (self.etc / self.name / "appliance").exists():
            raise refuse("This image updates as a whole. Use its image update.")
        before = installed(self.package, self.run)
        if before is None:
            raise refuse("This copy was not installed from the package.")
        self.tell(step="check")
        offer = releases.newest(self.package, before, self.opener)
        if offer is None:
            raise refuse("You already have the newest version.")
        if offer.version != wanted:
            raise refuse("Version %s came out meanwhile. Check for updates again." % offer.shown)
        with tempfile.TemporaryDirectory(prefix="qm-update-", dir=self.folder) as folder:
            path = Path(folder) / ("%s_%s_all.deb" % (self.package, offer.version))
            self.fetch(offer, path)
            self.tell(step="verify")
            self.inspect(offer, path)
            self.tell(step="close")
            until = self.clock() + CLOSE_SECONDS
            while self.running():
                if self.clock() >= until:
                    raise refuse("Quartermaster is still open somewhere. Close it, then update again.")
                self.sleep(0.25)
            self.tell(step="install")
            self.apt(path)
        after = installed(self.package, self.run)
        if after != offer.version:
            raise refuse("The package did not finish installing. Run: sudo apt --fix-broken install")
        return after

    def fetch(self, offer, path):
        told = 0.0

        def progress(done):
            nonlocal told
            now = self.clock()
            if now - told >= STEP or done == offer.size:
                told = now
                self.tell(step="download", done=done, size=offer.size)
        self.tell(step="download", done=0, size=offer.size)
        with open(path, "xb") as sink:
            try:
                releases.download(offer, sink, progress, self.opener)
                sink.flush()
                os.fsync(sink.fileno())
            except OSError as exc:
                raise releases.ReleaseError("The update could not be saved: %s." % (exc.strerror or exc)) from exc

    def inspect(self, offer, path):
        """The package must call itself what the release does."""
        for field, expected in (("Package", self.package), ("Version", offer.version), ("Architecture", "all")):
            found = self.run("dpkg-deb", "-f", str(path), field)
            if found.returncode or found.stdout.strip() != expected:
                raise releases.ReleaseError("The release holds the wrong package. Nothing was installed.")

    def apt(self, path):
        """apt and not dpkg: a new version may need another package, and another update may hold the lock."""
        done = self.run("apt-get", "install", "-y", "--no-install-recommends", "-o",
                        "DPkg::Lock::Timeout=%d" % LOCK_SECONDS, "-o", "Dpkg::Options::=--force-confold",
                        "-o", "APT::Sandbox::User=root", str(path))
        if done.returncode:
            print(done.stdout[-4000:], file=sys.stderr)
            raise releases.ReleaseError("Linux did not install it. %s" % trouble(done.stdout))


installing = False                           # from here on nothing may interrupt apt


def serve(connection, package, job=Job, **options):
    """Answer one request. Nothing the caller sends reaches a command line."""
    global installing
    installing = False

    def tell(**words):
        global installing
        installing = installing or words.get("step") == "install"
        try:
            connection.sendall(json.dumps(words).encode() + b"\n")
        except OSError:
            if not installing:
                raise Gone from None
    connection.settimeout(10)
    try:
        with connection.makefile("rb") as lines:
            request = json.loads(lines.readline(4096) or b"null")
        command, wanted = (request.get("cmd"), request.get("version")) if isinstance(request, dict) else (None, None)
        if command == "hello":
            tell(ok=True)
        elif command == "install" and releases.version_key(wanted) is not None:
            tell(ok=True, version=job(package, tell, **options).install(wanted))
        else:
            tell(ok=False, text="The update service did not understand the app.")
    except releases.ReleaseError as exc:
        tell(ok=False, text=str(exc))
    except (Gone, ValueError):
        pass
    except OSError as exc:
        tell(ok=False, text="The update stopped: %s." % (exc.strerror or exc))
    finally:
        installing = False


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if (len(arguments) != 1 or arguments[0] not in PRODUCTS or os.environ.get("LISTEN_FDS") != "1"
            or os.environ.get("LISTEN_PID") != str(os.getpid())):
        print("This service is started by systemd.", file=sys.stderr)
        return 2
    listener = socket.socket(fileno=3)

    def finish(*_):
        if not installing:
            raise SystemExit(0)
    signal.signal(signal.SIGTERM, finish)
    os.umask(0o022)
    while select.select([listener], [], [], IDLE_EXIT)[0]:
        connection, _ = listener.accept()
        with connection:
            try:
                serve(connection, arguments[0])
            except Gone:
                pass
        # An install replaces this very file: the next request starts the new copy.
        if installed_changed():
            break
    return 0


_STARTED = os.stat(__file__).st_ino


def installed_changed():
    try:
        return os.stat(__file__).st_ino != _STARTED
    except OSError:
        return True


if __name__ == "__main__":
    raise SystemExit(main())
