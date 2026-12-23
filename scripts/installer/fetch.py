"""Web requests for the downloads, with Python's standard library only (no curl, so it also
works on Windows): read a page, find a file's size, follow a redirect, and download with resume,
retries and stall detection.

Certificates: a fresh Windows fills its root store only when Windows itself asks, so Python's
own check fails there. truststore (Python 3.10+) lets the system check them, which also works
behind company HTTPS inspection; certifi is the fallback; without either, Python's default.
"""

import functools
import os
import ssl
import time
import urllib.error
import urllib.request

AGENT = "SolverBridge (github.com/saiftherehman/solverbridge)"
PAGE_TIMEOUT = 30                # seconds for pages and API answers
CONNECT_TIMEOUT = 30
STALL_SECONDS = 120              # slower than STALL_RATE for this long counts as stalled ...
STALL_RATE = 1024                # ... bytes per second
TRIES = 5
RETRY_PAUSE = 10                 # seconds between tries
PAGE_TRIES = 3                   # pages and size checks: short retries for passing DNS or network hiccups
PAGE_PAUSE = 3
CHUNK = 1 << 16


def _request(url, headers=None):
    # links partly come from API answers: web addresses only, never file: or other schemes
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("not a web address: %s" % url)
    return urllib.request.Request(url, headers=dict({"User-Agent": AGENT}, **(headers or {})))


@functools.lru_cache(maxsize=None)
def trust():
    """(name, SSL context) used for https; the context is None for Python's default."""
    try:
        import truststore
        return "truststore", truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        pass
    try:
        import certifi
        return "certifi", ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return "python default", None


def _open(url, headers, timeout):
    return urllib.request.urlopen(_request(url, headers), timeout=timeout, context=trust()[1])


def _ask(url, read, headers=None, timeout=PAGE_TIMEOUT, tries=PAGE_TRIES):
    """read(answer) for url, with up to tries attempts; None when every attempt fails. A clear
    answer from the server (404, 403 ...) is not retried."""
    for attempt in range(tries):
        try:
            with _open(url, headers, timeout) as answer:
                return read(answer)
        except urllib.error.HTTPError as err:
            err.close()
            return None
        except (OSError, ValueError):
            if attempt < tries - 1:
                time.sleep(PAGE_PAUSE)
    return None


def text(url):
    """The page as text, "" when it cannot be read."""
    return _ask(url, lambda a: a.read().decode("utf-8", "replace")) or ""


def final_url(url):
    """Where url redirects to ("" when it cannot be reached). Reads no body."""
    return _ask(url, lambda a: a.geturl(), {"Range": "bytes=0-0"}) or ""


def reachable(url):
    """One quick try: used to choose between sources, where the other source covers a failure."""
    return bool(_ask(url, lambda a: True, {"Range": "bytes=0-0"}, timeout=20, tries=1))


def _size(answer):
    total = answer.headers.get("Content-Range", "").rpartition("/")[2]
    if total.isdigit():
        return int(total)
    length = answer.headers.get("Content-Length", "")
    return int(length) if length.isdigit() and answer.status == 200 else 0


def remote_size(url):
    """Size of the file in bytes, 0 when the server does not say."""
    return _ask(url, _size, {"Range": "bytes=0-0"}) or 0


class Stalled(Exception):
    pass


def _download_once(url, path, log):
    """One attempt; resumes a partial file. True when the file is complete."""
    have = os.path.getsize(path) if os.path.isfile(path) else 0
    headers = {"Range": "bytes=%d-" % have} if have else {}
    try:
        answer = _open(url, headers, CONNECT_TIMEOUT)
    except urllib.error.HTTPError as err:
        err.close()
        if err.code == 416 and have:              # nothing left to send: the file is complete
            log.write("server answered 416: %s is already complete\n" % os.path.basename(path))
            return True
        raise
    with answer:
        resumed = answer.status == 206
        if have and not resumed:
            log.write("server does not resume, starting again\n")
        log.write("GET %s -> %s (%s, certificates: %s)\n"
                  % (answer.geturl(), answer.status, "resumed at %d" % have if resumed else "new", trust()[0]))
        log.flush()                               # visible while a long download runs
        window_start, window_bytes = time.monotonic(), 0
        with open(path, "ab" if resumed else "wb") as out:
            while True:
                block = answer.read(CHUNK)
                if not block:
                    break
                out.write(block)
                window_bytes += len(block)
                now = time.monotonic()
                if now - window_start >= STALL_SECONDS:
                    if window_bytes < STALL_RATE * STALL_SECONDS:
                        raise Stalled("less than %d bytes/s for %d s" % (STALL_RATE, STALL_SECONDS))
                    window_start, window_bytes = now, 0
    return True


def download(url, path, log_path, on_retry=None):
    """Download url to path with resume and up to TRIES attempts. True on success.
    on_retry(attempt) is called before each new attempt."""
    with open(log_path, "a") as log:
        for attempt in range(1, TRIES + 1):
            try:
                if _download_once(url, path, log):
                    return True
            except (OSError, ValueError, Stalled) as err:   # URLError and timeouts are OSError
                log.write("attempt %d failed: %s\n" % (attempt, err))
                log.flush()
                if attempt < TRIES:
                    if on_retry:
                        on_retry(attempt)
                    time.sleep(RETRY_PAUSE)
    return False
