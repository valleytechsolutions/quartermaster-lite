"""Which release of this app is out on GitHub, and its package. Standard library only: the service uses it as root."""

from dataclasses import dataclass
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

REPOSITORY = "valleytechsolutions/quartermaster-lite"
LISTING = "https://api.github.com/repos/%s/releases?per_page=40" % REPOSITORY
HOSTS = frozenset(("api.github.com", "github.com", "release-assets.githubusercontent.com",
                   "objects.githubusercontent.com"))
PACKAGES = ("quartermaster-typix", "quartermaster-lite-desktop")
MAX_LISTING, MAX_PACKAGE = 8 << 20, 128 << 20
TIMEOUT, LISTING_SECONDS, DOWNLOAD_SECONDS = 10, 30, 900
NOTES = 4000
_NUMBER = r"(?:0|[1-9][0-9]{0,4})"
# GitHub writes a package's "~preview1" as ".preview1", because its file names cannot hold a tilde.
_VERSION = re.compile(r"(%s)\.(%s)\.(%s)(?:[~.]preview([1-9][0-9]{0,3}))?" % (_NUMBER, _NUMBER, _NUMBER))
_DIGEST = re.compile(r"sha256:([0-9a-f]{64})")


class ReleaseError(Exception):
    """Words for the person: what stopped the update."""


class Offline(ReleaseError):
    pass


def version_key(text):
    """Sorts as the package manager does: a preview comes before the finished version. None for anything else."""
    match = _VERSION.fullmatch(text) if isinstance(text, str) and len(text) < 40 else None
    if match is None:
        return None
    major, minor, patch, preview = match.groups()
    return int(major), int(minor), int(patch), int(preview) if preview else 1 << 20


def shown(text):
    """A version as people read it: 0.1.7, without the preview number."""
    key = version_key(text)
    return "%d.%d.%d" % key[:3] if key else str(text)


@dataclass(frozen=True)
class Offer:
    package: str
    version: str          # as the package manager writes it, 0.1.7~preview1
    filename: str
    url: str
    size: int
    sha256: str
    published: str = ""
    notes: str = ""

    @property
    def shown(self):
        return shown(self.version)


def safe(url):
    try:
        parts = urllib.parse.urlsplit(url)
        good = (parts.scheme == "https" and parts.hostname in HOSTS and parts.port in (None, 443)
                and parts.username is None and parts.password is None and url.isascii() and url.isprintable())
    except (TypeError, ValueError, AttributeError):
        good = False
    if not good:
        raise ReleaseError("The download left GitHub, so it was stopped.")
    return url


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 4

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, safe(newurl))


def _open(url, accept):
    request = urllib.request.Request(safe(url), headers={"User-Agent": "Quartermaster-updater", "Accept": accept})
    return urllib.request.build_opener(_Redirects()).open(request, timeout=TIMEOUT)


def _read(url, accept, most, seconds, opener, each):
    """Hand the body of an answer to `each`, piece by piece, within a size and a time."""
    opener, until, total = opener or _open, time.monotonic() + seconds, 0
    try:
        with opener(url, accept) as answer:
            while True:
                piece = answer.read(1 << 16)
                if not piece:
                    return total
                total += len(piece)
                if total > most:
                    raise ReleaseError("GitHub sent more than the release said. Nothing was installed.")
                if time.monotonic() > until:
                    raise Offline("The connection is too slow. Try again on better Wi-Fi.")
                each(piece)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise ReleaseError("GitHub is limiting requests from this network. Try again in an hour.") from exc
        raise ReleaseError("GitHub answered with error %d. Try again later." % exc.code) from exc
    except (OSError, ValueError) as exc:
        raise Offline("Could not reach GitHub. Is Wi-Fi connected?") from exc
    except Exception as exc:
        if isinstance(exc, ReleaseError):
            raise
        raise Offline("The connection to GitHub broke off. Try again.") from exc


def offers(listing, package):
    """Every release in GitHub's answer with a whole, checkable package for this app."""
    found = []
    for release in listing if isinstance(listing, list) else ():
        if not isinstance(release, dict) or release.get("draft") is not False or not release.get("published_at"):
            continue
        tag, assets = release.get("tag_name"), release.get("assets")
        for asset in assets if isinstance(assets, list) else ():
            name = asset.get("name") if isinstance(asset, dict) else None
            if not isinstance(name, str) or not name.startswith(package + "_") or not name.endswith("_all.deb"):
                continue
            version = name[len(package) + 1:-len("_all.deb")]
            digest, size = _DIGEST.fullmatch(str(asset.get("digest"))), asset.get("size")
            url = "https://github.com/%s/releases/download/%s/%s" % (REPOSITORY, tag, name)
            if (version_key(version) is None or digest is None or type(size) is not int or not 0 < size <= MAX_PACKAGE
                    or asset.get("state", "uploaded") != "uploaded" or asset.get("browser_download_url") != url):
                continue
            notes = release.get("body")
            found.append(Offer(package, version.replace(".preview", "~preview"), name, url, size, digest.group(1),
                               str(release["published_at"])[:10], notes[:NOTES] if isinstance(notes, str) else ""))
    return sorted(found, key=lambda offer: version_key(offer.version), reverse=True)


def newest(package, installed, opener=None):
    """The newest release above the installed version, or None when this is the newest."""
    if package not in PACKAGES:
        raise ReleaseError("This copy was not installed from the package.")
    body = bytearray()
    _read(LISTING, "application/vnd.github+json", MAX_LISTING, LISTING_SECONDS, opener, body.extend)
    try:
        listing = json.loads(body)
    except ValueError as exc:
        raise ReleaseError("GitHub's answer could not be read. Try again later.") from exc
    if not isinstance(listing, list):
        raise ReleaseError("GitHub's answer could not be read. Try again later.")
    current = version_key(installed)
    found = offers(listing, package)
    return found[0] if found and (current is None or version_key(found[0].version) > current) else None


def download(offer, sink, progress=lambda done: None, opener=None):
    """Write the package to `sink`. Returns only when its size and SHA-256 are the release's own."""
    digest, done = hashlib.sha256(), 0

    def each(piece):
        nonlocal done
        sink.write(piece)
        digest.update(piece)
        done += len(piece)
        progress(done)
    _read(offer.url, "application/octet-stream", offer.size, DOWNLOAD_SECONDS, opener, each)
    if done != offer.size or digest.hexdigest() != offer.sha256:
        raise ReleaseError("The download is not the file that was released. Nothing was installed.")
