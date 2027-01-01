#!/usr/bin/env python3
"""Update the installed package the way the app does, in a disposable container.

GitHub is played by this file: it "releases" a copy of the installed package with a higher version. Everything else
is real: the installed service as root, the ordinary user's window, the socket's group, dpkg and apt.
"""
import argparse
import grp
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile

PRODUCTS = {"quartermaster-typix": ("qtypix", "quartermaster-typix"),
            "quartermaster-lite-desktop": ("qmlite", "quartermaster-lite")}
GITHUB = '''
import io, json, sys
sys.path.insert(0, "/usr/lib/%(package)s")
from qmupdate import releases, service
listing, package = (open(path, "rb").read() for path in %(files)r)
releases._open = lambda url, accept: io.BytesIO(listing if url == releases.LISTING else package)
service.CLOSE_SECONDS = 2
raise SystemExit(service.main(["%(package)s"]))
'''


def run(*command, **extra):
    return subprocess.run(command, check=True, text=True, stdout=subprocess.PIPE, **extra).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", choices=PRODUCTS)
    parser.add_argument("deb", type=Path)
    parser.add_argument("user")
    args = parser.parse_args()
    if os.getuid() or not (Path("/.dockerenv").exists() or Path("/run/quartermaster-disposable-test").exists()):
        raise SystemExit("Requires root in a disposable container.")
    module, name = PRODUCTS[args.package]
    version = lambda: run("dpkg-query", "-W", "-f", "${Version}", args.package)
    before = version()
    work = Path(tempfile.mkdtemp(prefix="qm-update-test-"))
    tree = work / "tree"
    run("dpkg-deb", "-R", str(args.deb), str(tree))
    after = re.sub(r"^\d+\.\d+\.\d+", "99.0.0", before)
    control = tree / "DEBIAN/control"
    control.write_text(control.read_text().replace("\nVersion: %s\n" % before, "\nVersion: %s\n" % after))
    source = tree / "usr/lib" / args.package / module / "__init__.py"
    source.write_text(re.sub(r'__version__ = "[0-9.]+"', '__version__ = "99.0.0"', source.read_text()))
    filename = "%s_%s_all.deb" % (args.package, after.replace("~", "."))
    deb = work / filename
    run("dpkg-deb", "--root-owner-group", "-Zgzip", "-b", str(tree), str(deb))
    body, tag = deb.read_bytes(), "v99.0.0-test.1"
    listing = [{"tag_name": tag, "draft": False, "prerelease": True, "published_at": "2099-01-01T00:00:00Z", "body": "",
                "assets": [{"name": filename, "size": len(body), "state": "uploaded",
                            "digest": "sha256:" + hashlib.sha256(body).hexdigest(),
                            "browser_download_url": "https://github.com/valleytechsolutions/quartermaster-lite/"
                                                    "releases/download/%s/%s" % (tag, filename)}]}]
    (work / "listing.json").write_text(json.dumps(listing))
    (work / "altered").write_bytes(body[:-1] + bytes([body[-1] ^ 1]))
    path = Path("/run") / name / "update.sock"
    path.parent.mkdir(exist_ok=True)

    def attempt(served, *arguments, user=args.user):
        """systemd's part: a listening socket as descriptor 3. Then the user's own window asks."""
        path.unlink(missing_ok=True)
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(str(path))
        os.chown(path, 0, grp.getgrnam("quartermaster-radio").gr_gid)
        path.chmod(0o660)
        listener.listen()
        child = os.fork()
        if child == 0:
            os.dup2(listener.fileno(), 3)
            os.set_inheritable(3, True)
            environment = {"LISTEN_FDS": "1", "LISTEN_PID": str(os.getpid())}
            code = GITHUB % {"package": args.package, "files": (str(work / "listing.json"), str(served))}
            os.execve("/usr/bin/python3", ["/usr/bin/python3", "-I", "-B", "-c", code], environment)
        listener.close()
        try:
            return subprocess.run(
                ["runuser", "-u", user, "--", "env", "SDL_VIDEODRIVER=dummy", "QM_UPDATE_SOCKET=%s" % path,
                 "/usr/bin/python3", "-B", "-m", "qmupdate.window", args.package, "0.0.1", after, "--", *arguments],
                cwd="/usr/lib/" + args.package, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=170).stdout
        finally:
            try:
                os.kill(child, signal.SIGTERM)
            except ProcessLookupError:
                pass
            os.waitpid(child, 0)
            path.unlink(missing_ok=True)

    said = attempt(work / "altered", "--version")
    assert version() == before and "99.0.0" not in said and "not the file that was released" in said, said
    print("A package that differs from the release was refused.")
    said = attempt(deb, "--version", user="nobody")
    assert version() == before and "99.0.0" not in said and "Log out and back in" in said, said
    print("A user outside the radio group could not start an update.")
    running = subprocess.Popen(["/usr/bin/python3", "-c", "import time; time.sleep(100)", "-m", module])
    try:
        said = attempt(deb, "--version")
    finally:
        running.kill()
        running.wait()
    assert version() == before and "99.0.0" not in said and "still open" in said, said
    print("An update did not start while the app was open.")
    said = attempt(deb, "--version")
    assert version() == after, said
    assert re.search(r"^Quartermaster \w+ 99\.0\.0 ", said, re.M), said
    print("The update installed %s over %s and opened the new app." % (after, before))


if __name__ == "__main__":
    sys.exit(main())
