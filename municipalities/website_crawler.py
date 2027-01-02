"""Polite crawler for one municipal website: robots.txt, delays, size limits, official domains only."""
from __future__ import annotations

import hashlib
import heapq
import ipaddress
import json
import re
import socket
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from lxml import etree

from .config import Config
from .normalizer import norm


class CrawlError(Exception):
    """A page that could not or must not be fetched; the text says why."""


class Interrupted(Exception):
    pass


# ---------------------------------------------------------------- robots.txt

class Robots:
    """Longest-match rules with * and $ (RFC 9309); the standard library parser ignores wildcards."""

    def __init__(self, text: str = "", agent: str = "*", deny_all: bool = False):
        self.rules: list[tuple[str, bool]] = [("/", False)] if deny_all else []
        self.delay = 0.0
        self.sitemaps: list[str] = []
        token = re.split(r"[/\s]", agent.lower())[0]
        groups: dict[str, dict] = {}
        current: list[str] = []
        in_rules = False
        for raw in text.lstrip("\ufeff").splitlines():
            key, _, val = raw.split("#")[0].partition(":")
            key, val = key.strip().lower(), val.strip()
            if key == "sitemap" and val:
                self.sitemaps.append(val)
            elif key == "user-agent":
                current = [] if in_rules else current
                in_rules = False
                current.append(val.lower())
                groups.setdefault(val.lower(), {"rules": [], "delay": 0.0})
            elif key in ("allow", "disallow", "crawl-delay"):
                in_rules = True
                for a in current:
                    if key == "crawl-delay":
                        groups[a]["delay"] = float(val) if re.fullmatch(r"\d+(\.\d+)?", val) else 0.0
                    elif val:
                        groups[a]["rules"].append((val, key == "allow"))
        g = next((groups[a] for a in groups if a and a != "*" and a in token), groups.get("*"))
        if g and not deny_all:
            self.rules, self.delay = g["rules"], g["delay"]

    def allowed(self, url: str) -> bool:
        p = urlsplit(url)
        path = unquote(p.path or "/") + ("?" + unquote(p.query) if p.query else "")
        best = (-1, True)
        for pattern, allow in self.rules:
            pat = unquote(pattern)
            rx = re.escape(pat.rstrip("$")).replace(r"\*", ".*") + ("$" if pat.endswith("$") else "")
            if re.match(rx, path):
                best = max(best, (len(pat), allow))
        return best[1]


# ---------------------------------------------------------------- fetching

@dataclass
class Page:
    url: str
    content: bytes
    content_type: str
    published: datetime | None = None
    from_cache: bool = False


def canonical(url: str) -> str:
    """Same page, same string: no fragment, tracking parameters or trailing slash."""
    p = urlsplit(url.strip())
    query = "&".join(q for q in p.query.split("&") if q and not re.match(r"(utm_|fbclid|gclid|PHPSESSID|sid=)", q))
    return urlunsplit((p.scheme.lower(), p.netloc.lower().removesuffix(":443").removesuffix(":80"),
                       p.path.rstrip("/") or "/", query, ""))


def host_of(url: str) -> str:
    try:
        return re.sub(r"^www\d?\.", "", (urlsplit(url).hostname or "").lower())
    except ValueError:  # malformed links exist on real pages
        return ""


def in_scope(url: str, hosts: set[str]) -> bool:
    h = host_of(url)
    return url.lower().startswith(("http://", "https://")) and any(h == o or h.endswith("." + o) for o in hosts)


def assert_public(host: str, resolve=socket.getaddrinfo) -> None:
    """Refuse hosts that point to this computer or a private network."""
    try:
        addrs = {i[4][0] for i in resolve(host, None)}
    except (OSError, UnicodeError) as e:
        raise CrawlError(f"DNS: {host}: {e}") from None
    for a in addrs:
        if not ipaddress.ip_address(a.split("%")[0]).is_global:
            raise CrawlError(f"blocked: {host} points to a non-public address")


class Fetcher:
    """Shared by all workers: one request at a time and at least cfg.delay seconds apart per host."""

    def __init__(self, cfg: Config, stop: threading.Event | None = None, use_cache: bool = True):
        self.cfg, self.stop, self.use_cache = cfg, stop or threading.Event(), use_cache
        self._lock = threading.Lock()
        self._hosts: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._robots: dict[str, Robots] = {}
        self._local = threading.local()

    @property
    def session(self) -> requests.Session:
        if not hasattr(self._local, "s"):
            self._local.s = requests.Session()
            self._local.s.headers.update({"User-Agent": self.cfg.user_agent, "Accept-Language": "el,en;q=0.5"})
        return self._local.s

    def _wait(self, seconds: float) -> None:
        if self.stop.wait(max(0.0, seconds)):
            raise Interrupted

    def _cache_path(self, url: str):
        return self.cfg.cache_dir / hashlib.sha256(canonical(url).encode()).hexdigest()

    def _cached(self, url: str) -> Page | None:
        p = self._cache_path(url)
        try:
            meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
            if time.time() - meta["time"] > self.cfg.cache_days * 86400:
                return None
            pub = datetime.fromisoformat(meta["published"]) if meta["published"] else None
            return Page(meta["url"], p.with_suffix(".bin").read_bytes(), meta["type"], pub, True)
        except (OSError, ValueError, KeyError):
            return None

    def _save(self, url: str, page: Page) -> None:
        p = self._cache_path(url)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.with_suffix(".bin").write_bytes(page.content)
        p.with_suffix(".json").write_text(json.dumps({
            "url": page.url, "type": page.content_type, "time": time.time(),
            "published": page.published.isoformat() if page.published else None}), encoding="utf-8")

    def robots(self, url: str, allow_redirect=None) -> Robots:
        p = urlsplit(url)
        root = f"{p.scheme}://{p.netloc}"
        if root not in self._robots:
            try:
                page = self._request(root + "/robots.txt", {host_of(url)}, 500_000, check_robots=False,
                                     allow_redirect=allow_redirect)
                is_text = page.content.lstrip()[:1] != b"<"  # an HTML page is not a robots.txt
                self._robots[root] = Robots(page.content.decode("utf-8", "replace") if is_text else "",
                                            self.cfg.user_agent)
            except CrawlError as e:
                # 4xx = no rules. Anything else (5xx, no connection) = we do not know, so we stay out.
                if not re.match(r"HTTP 4\d\d", str(e)):
                    raise CrawlError(f"robots.txt not available ({e})") from None
                self._robots[root] = Robots()
        return self._robots[root]

    def get(self, url: str, hosts: set[str], max_bytes: int | None = None, allow_redirect=None) -> Page:
        if self.stop.is_set():
            raise Interrupted
        if self.use_cache and (hit := self._cached(url)):
            return hit
        page = self._request(url, hosts, max_bytes or self.cfg.max_html_bytes, allow_redirect=allow_redirect)
        self._save(url, page)
        return page

    def _request(self, url: str, hosts: set[str], max_bytes: int, check_robots=True, allow_redirect=None) -> Page:
        for hop in range(6):
            if not in_scope(url, hosts) and not (allow_redirect and hop and allow_redirect(url)):
                raise CrawlError(f"blocked: {host_of(url) or url} is not an official domain of this municipality")
            assert_public(urlsplit(url).hostname or "")
            delay = self.cfg.delay
            if check_robots:
                rb = self.robots(url, allow_redirect)
                if not rb.allowed(url):
                    raise CrawlError("robots.txt does not allow it")
                delay = max(delay, min(rb.delay, 30))
            page, target = self._send(url, delay, max_bytes)
            if page is not None:
                return page
            url = urljoin(url, target)
        raise CrawlError("too many redirects")

    def _send(self, url: str, delay: float, max_bytes: int) -> tuple[Page | None, str]:
        """(Page, '') or (None, redirect target). Retries 429/5xx/timeouts with growing waits."""
        host = host_of(url)
        with self._lock:
            lock = self._hosts.setdefault(host, threading.Lock())
        error, backoff = "", delay * 2
        for attempt in range(self.cfg.max_retries):
            pause = 0.0
            with lock:
                self._wait(self._last.get(host, float("-inf")) + delay - time.monotonic())
                try:
                    with self.session.get(url, stream=True, allow_redirects=False,
                                          timeout=(self.cfg.connect_timeout, self.cfg.read_timeout)) as r:
                        self._check_peer(r)
                        if r.is_redirect:
                            return None, r.headers["Location"]
                        if r.status_code == 200:
                            return Page(url, self._read(r, max_bytes), r.headers.get("Content-Type", "").lower(),
                                        _http_date(r.headers.get("Last-Modified"))), ""
                        error = f"HTTP {r.status_code}"
                        if r.status_code not in (429, 500, 502, 503, 504):
                            raise CrawlError(error)
                        after = r.headers.get("Retry-After", "")
                        pause = float(after) if after.isdigit() else 0.0
                        if pause > 120:
                            raise CrawlError(f"{error}, Retry-After {after}s")
                except requests.exceptions.SSLError as e:
                    raise CrawlError(f"TLS certificate problem: {str(e)[-120:]}") from None
                except (requests.RequestException, OSError) as e:
                    error = type(e).__name__
                finally:
                    self._last[host] = time.monotonic()
            if attempt < self.cfg.max_retries - 1:
                self._wait(max(pause, backoff))
                backoff *= 2
        raise CrawlError(error)

    @staticmethod
    def _check_peer(r: requests.Response) -> None:
        """The address really connected to (DNS may have changed since assert_public)."""
        try:
            ip = r.raw.connection.sock.getpeername()[0]
        except AttributeError:
            return
        if not ipaddress.ip_address(ip.split("%")[0]).is_global:
            raise CrawlError("blocked: connected to a non-public address")

    @staticmethod
    def _read(r: requests.Response, max_bytes: int) -> bytes:
        size = r.headers.get("Content-Length", "")
        if size.isdigit() and int(size) > max_bytes:
            raise CrawlError("file too large")
        data, limit = bytearray(), time.monotonic() + 120
        for chunk in r.iter_content(65536):
            data += chunk
            if len(data) > max_bytes:
                raise CrawlError("file too large")
            if time.monotonic() > limit:
                raise CrawlError("download too slow")
        return bytes(data)


def _http_date(s: str | None) -> datetime | None:
    try:
        return parsedate_to_datetime(s).replace(tzinfo=None) if s else None
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- which links to follow

# (topic, points, Greek pattern on normalised text, Latin pattern for URLs in greeklish/English)
TOPICS = [(t, w, re.compile(g), re.compile(u)) for t, w, g, u in [
    ("phones", 14, r"ΤΗΛΕΦΩΝΙΚ\w+ ΚΑΤΑΛΟΓ|ΧΡΗΣΙΜΑ ΤΗΛΕΦΩΝ|ΤΗΛΕΦΩΝΑ|ΚΑΤΑΛΟΓΟΣ ΕΠΙΚΟΙΝΩΝ",
     r"til?efon|thlefwn|thlefon|phone|directory"),
    ("contact", 13, r"ΕΠΙΚΟΙΝΩΝΙ", r"epikoin[ow]n|contact"),
    ("protocol", 11, r"ΠΡΩΤΟΚΟΛΛ|ΚΕΝΤΡΙΚ\w+ ΓΡΑΜΜΑΤ", r"pr[ow]t[ow]k[ow]l"),
    ("procurement", 11, r"ΠΡΟΜΗΘΕΙ", r"prom[ih]?[it]?th|promhth"),
    ("sports", 11, r"ΑΘΛΗΤ", r"athl[ih]t|sport"),
    ("facilities", 8, r"ΓΥΜΝΑΣΤΗΡΙ|ΚΟΛΥΜΒΗΤΗΡΙ|ΓΗΠΕΔ", r"gymnast|gimnast|kol[yi]mv|gipedo"),
    ("technical", 11, r"ΤΕΧΝΙΚ\w+ (?:ΥΠΗΡΕΣΙ|ΕΡΓ)", r"te[xc]h?nik[a-z]*[-_]?(?:yp|ip|erg|serv)"),
    ("structure", 10, r"ΟΡΓΑΝΟΓΡΑΜΜ|ΟΡΓΑΝΩΤΙΚ\w+ ΔΟΜ|ΟΡΓΑΝΙΣΜΟΣ ΕΣΩΤΕΡΙΚ\w+ ΥΠΗΡΕΣ|ΟΡΓΑΝΩΣΗ",
     r"organogram|organot|organosi|structure"),
    ("services", 9, r"\bΔΙΕΥΘΥΝΣΕΙΣ|\bΥΠΗΡΕΣΙΕΣ|\bΔΙΕΥΘΥΝΣΗ|\bΤΜΗΜΑ|\bΤΜΗΜΑΤΑ|ΔΙΟΙΚΗΤΙΚ",
     r"d[iy]e?[uyf]?[vf]?th[yi]ns|[yi]p[ih]res|tmima|services|department"),
    ("deputies", 9, r"ΑΝΤΙΔΗΜΑΡΧ", r"antidimar|antidhmar|deputy"),
    ("mayor", 5, r"\bΔΗΜΑΡΧΟΣ|ΓΡΑΦΕΙΟ ΔΗΜΑΡΧ|\bΔΙΟΙΚΗΣΗ", r"dimarxos|dimarchos|mayor|dioikisi"),
    ("finance", 5, r"ΟΙΚΟΝΟΜΙΚ\w+ ΥΠΗΡΕΣ", r"oikonomik\w*-?yp"),
    ("tenders", 4, r"ΔΙΑΓΩΝΙΣΜ|ΔΙΑΚΗΡΥΞ|ΠΡΟΚΗΡΥΞ", r"diag[ow]nism|diak[iy]r[iy]|prok[iy]r[iy]|tender"),
]]
_BAD_URL = re.compile(r"/(?:feed|wp-json|wp-admin|wp-login|login|register|cart|calendar|print|tag|tags|author|search|"
                      r"xmlrpc)(?:[/.?]|$)|[?&](?:replytocom|share|print|format=pdf|s=|q=|orderby|month=|day=)|"
                      r"/(?:en|fr|de|it|ru|zh|bg|tr|es|sq)(?:/|$)|[?&]lang=(?!el)", re.I)
_NEWS_URL = re.compile(r"/20[012]\d[/\-]|/(?:news|nea|deltia?|anakoin|enimerosi|press|events?|ekdiloseis)[\w\-]*/|"
                       r"[?&/](?:page|paged|start)[=/]?\d", re.I)
_NEWS_TEXT = re.compile(r"ΔΕΛΤΙΟ ΤΥΠΟΥ|ΑΝΑΚΟΙΝΩΣ|ΠΡΟΣΛΗΨ|ΑΠΟΤΕΛΕΣΜΑΤ|ΠΙΝΑΚΕΣ|ΑΠΟΦΑΣ|ΠΡΟΣΚΛΗΣΗ ΣΕ|ΣΥΝΕΔΡΙΑΣ")
_NOT_HTML = re.compile(r"\.(?:jpe?g|png|gif|webp|svg|ico|css|js|zip|rar|7z|docx?|xlsx?|odt|pptx?|mp[34]|avi|xml|ics|kmz|"
                       r"exe|csv|woff2?)$", re.I)
TOPIC_LIMIT = 5  # pages per topic, so thirty tender pages cannot use up the whole visit


def link_score(url: str, text: str = "") -> tuple[int, str]:
    """(points, topic). 0 = not relevant."""
    parts = urlsplit(url)
    if _BAD_URL.search(url) or _NOT_HTML.search(parts.path):
        return 0, ""
    path = unquote(parts.path + "?" + parts.query)
    greek, latin = norm(f"{text} · {path}"), path.lower()
    topic, points = next(((t, w) for t, w, g, u in TOPICS if g.search(greek) or u.search(latin)), ("", 0))
    if not points:
        return 0, ""
    if _NEWS_URL.search(path) or _NEWS_TEXT.search(greek):
        points -= 8
    if len(text) > 90 or len(path) > 140:  # long titles are articles, not department pages
        points -= 5
    return max(points, 0), topic


def pdf_score(url: str, text: str) -> int:
    s = norm(f"{text} {unquote(url.rsplit('/', 1)[-1])}")
    low = url.lower()
    if re.search(r"ΤΗΛΕΦΩΝ|ΕΠΙΚΟΙΝΩΝ|ΚΑΤΑΛΟΓΟΣ ΥΠΗΡΕΣ", s) or re.search(r"til?efon|epikoinon", low):
        return 10
    if re.search(r"ΟΡΓΑΝΟΓΡΑΜΜ|ΟΡΓΑΝΙΣΜΟΣ ΕΣΩΤ", s) or "organogram" in low:
        return 6
    if re.search(r"ΠΡΟΜΗΘΕΙ|ΔΙΑΚΗΡΥΞ|ΠΡΟΣΚΛΗΣΗ ΕΚΔ|ΠΡΟΣΚΛΗΣΗ ΥΠΟΒ", s) or re.search(r"promith|diakiry", low):
        return 5  # invitations name the responsible department with its contact details
    return 0


# ---------------------------------------------------------------- one website

@dataclass
class CrawlResult:
    pages: list[Page] = field(default_factory=list)
    pdfs: list[tuple[Page, str]] = field(default_factory=list)  # (page, link text)
    errors: list[dict] = field(default_factory=list)
    hosts: set[str] = field(default_factory=set)
    homepage: str | None = None


class _Frontier:
    """Links waiting to be visited, best first; every URL enters once, so loops are impossible."""

    def __init__(self, cfg: Config, hosts: set[str], start: str):
        self.cfg, self.hosts = cfg, hosts
        self.heap: list = []
        self.seen = {canonical(start)}
        self.start = urlsplit(canonical(start))
        self.pdfs: dict[str, tuple[int, str]] = {}

    def offer(self, raw: str, text: str, depth: int) -> None:
        try:
            url = canonical(raw)
        except ValueError:
            return
        p = urlsplit(url)
        if host_of(url) == host_of(self.start.geturl()) and p.netloc != self.start.netloc:
            # links with and without www are the same site; use the form that answered (the other may lack a certificate)
            url = urlunsplit((self.start.scheme, self.start.netloc, p.path, p.query, ""))
        if url in self.seen or not in_scope(url, self.hosts):
            return
        if urlsplit(url).path.lower().endswith(".pdf"):
            pts = pdf_score(url, text)
            if pts > self.pdfs.get(url, (0, ""))[0]:
                self.pdfs[url] = (pts, text)
            return
        pts, topic = link_score(url, text)
        if pts > 0 and depth <= self.cfg.max_depth:
            self.seen.add(url)
            heapq.heappush(self.heap, (-(pts - depth), len(self.seen), url, text, depth, topic))

    def add_links(self, page: Page, depth: int) -> None:
        soup = BeautifulSoup(page.content, "lxml")
        base = soup.find("base", href=True)
        for a in soup.find_all("a", href=True):
            try:
                url = urljoin(urljoin(page.url, base["href"]) if base else page.url, a["href"].strip())
            except ValueError:
                continue
            text = " ".join(f"{a.get_text(' ', strip=True)} {a.get('title') or ''}".split())
            self.offer(url, text, depth + 1)


def crawl(cfg: Config, fetcher: Fetcher, start_urls: list[str], accept_redirect, on_page=None) -> CrawlResult:
    """Best-first visit from the homepage. accept_redirect(url) decides about a homepage that moved elsewhere."""
    res = CrawlResult(hosts={host_of(u) for u in start_urls})
    home = _homepage(fetcher, start_urls, res, accept_redirect)
    if home is None:
        return res
    res.homepage = home.url
    res.hosts.add(host_of(home.url))
    front = _Frontier(cfg, res.hosts, home.url)
    visited = {canonical(home.url)}
    per_topic: Counter = Counter()
    res.pages.append(home)
    front.add_links(home, 0)
    for url in _sitemap_urls(fetcher, home.url, res):
        front.offer(url, "", 2)

    while front.heap and len(res.pages) < cfg.max_pages:
        _s, _n, url, text, depth, topic = heapq.heappop(front.heap)
        if per_topic[topic] >= TOPIC_LIMIT:
            continue
        try:
            page = fetcher.get(url, res.hosts)
        except CrawlError as e:
            res.errors.append({"url": url, "error": str(e)})
            continue
        final = canonical(page.url)
        if final != url and final in visited:
            continue  # redirected to a page we already have
        visited.update((url, final))
        if page.content[:5] == b"%PDF-":
            if len(res.pdfs) < cfg.max_pdfs:
                res.pdfs.append((page, text))
            continue
        if "html" not in page.content_type or _needs_login(page):
            continue
        per_topic[topic] += 1
        res.pages.append(page)
        if on_page:
            on_page(len(res.pages))
        if depth < cfg.max_depth:
            front.add_links(page, depth)

    for url, (_pts, text) in sorted(front.pdfs.items(), key=lambda x: -x[1][0]):
        if len(res.pdfs) >= cfg.max_pdfs:
            break
        try:
            page = fetcher.get(url, res.hosts, cfg.max_pdf_bytes)
        except CrawlError as e:
            res.errors.append({"url": url, "error": str(e)})
            continue
        if page.content[:5] == b"%PDF-":
            res.pdfs.append((page, text))
    return res


def _homepage(fetcher: Fetcher, start_urls: list[str], res: CrawlResult, accept_redirect) -> Page | None:
    tried = set()
    for u in start_urls:
        host = host_of(u)
        for v in (u, f"https://www.{host}", f"https://{host}", f"http://www.{host}"):
            c = canonical(v)
            if c in tried:
                continue
            tried.add(c)
            try:
                page = fetcher.get(c, res.hosts, allow_redirect=accept_redirect)
                if "html" in page.content_type:
                    return page
                res.errors.append({"url": c, "error": f"not a web page ({page.content_type})"})
            except CrawlError as e:
                res.errors.append({"url": c, "error": str(e)})
    return None


def _needs_login(page: Page) -> bool:
    return len(page.content) < 60_000 and b'type="password"' in page.content.lower()


def _sitemap_urls(fetcher: Fetcher, home: str, res: CrawlResult, max_files: int = 6) -> list[str]:
    p = urlsplit(home)
    try:
        listed = fetcher.robots(home).sitemaps
    except CrawlError:
        listed = []
    todo = [s for s in listed if in_scope(s, res.hosts)] or [f"{p.scheme}://{p.netloc}/sitemap.xml"]
    urls: list[str] = []
    seen: set[str] = set()
    while todo and len(seen) < max_files:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        try:
            page = fetcher.get(sm, res.hosts, fetcher.cfg.max_pdf_bytes)
            root = etree.fromstring(page.content, etree.XMLParser(resolve_entities=False, no_network=True, recover=True))
        except (CrawlError, etree.XMLSyntaxError, ValueError):
            continue  # a sitemap is only a bonus
        if root is None or not isinstance(root.tag, str):
            continue
        locs = [(e.text or "").strip() for e in root.iter("{*}loc")]
        if root.tag.endswith("sitemapindex"):
            pages_first = sorted(locs, key=lambda x: (not re.search(r"page|department|contact|service", x), x))
            todo += [x for x in pages_first
                     if not re.search(r"image|video|tag|author|post-sitemap|posts-post|product", x)]
        else:
            urls += locs
    return urls[:20000]
