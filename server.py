#!/usr/bin/env python3
"""Little Days: a localhost-only planner with public, source-linked event lookups."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
import time
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
KK = "https://kulturogfritidn.kk.dk"
BIB = "https://bornibyen.dk"
KK_LIST = KK + "/det-sker?" + urlencode({"group[0]": "204", "free": "all", "title": "For børn"})
TZ = ZoneInfo("Europe/Copenhagen")
CACHE = {}
LOCK = threading.RLock()
FETCH_ERRORS = (URLError, TimeoutError, OSError, ValueError, KeyError, TypeError)
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "maj": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "okt": 10, "nov": 11, "dec": 12}


class Node:
    def __init__(self, tag="", attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def text(self):
        return " ".join(
            child.text() if isinstance(child, Node) else child
            for child in self.children
        ).strip()

    def find(self, predicate):
        return next((node for node in self.walk() if predicate(node)), None)

    def has_class(self, name):
        return name in self.attrs.get("class", "").split()


class Tree(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, attrs))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                self.stack = self.stack[:index]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def compact(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def schema_text(value):
    if isinstance(value, str):
        return compact(value)
    if isinstance(value, list):
        return " / ".join(schema_text(item) for item in value)
    if value is None:
        return ""
    raise ValueError("Unexpected structured text field")


def fetch(url, ttl=1800):
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in {
        "kulturogfritidn.kk.dk", "bornibyen.dk"
    }:
        raise ValueError("Unrecognised event source")
    with LOCK:
        cached = CACHE.get(url)
    if cached and time.time() - cached[0] < ttl:
        return cached[1]
    request = Request(url, headers={"User-Agent": "LittleDays-PersonalPlanner/1.0", "Accept": "text/html"})
    with urlopen(request, timeout=25) as response:
        if urlsplit(response.url).hostname != urlsplit(url).hostname:
            raise ValueError("Event source redirected to another domain")
        body = response.read(6_000_001)
        if len(body) > 6_000_000:
            raise ValueError("Event page exceeded the size limit")
        result = body.decode("utf-8")
    with LOCK:
        CACHE[url] = (time.time(), result)
    return result


def json_event(tree):
    for node in tree.root.walk():
        if node.tag != "script" or node.attrs.get("type") != "application/ld+json":
            continue
        data = json.loads(node.text())
        records = data if isinstance(data, list) else data.get("@graph", [data])
        for record in records:
            types = record.get("@type", [])
            if types == "Event" or isinstance(types, list) and "Event" in types:
                return record
    return {}


def clock(value):
    match = re.fullmatch(r"\s*(\d{1,2})(?:[.:](\d{2}))?\s*", value)
    if not match:
        return None
    hour, minute = int(match[1]), int(match[2] or 0)
    return f"{hour:02}:{minute:02}" if hour < 24 and minute < 60 else None


def times(label):
    label = re.sub(r"^Kl\.\s*", "", compact(label), flags=re.I)
    # A comma separates performances, not a start/end range.
    result = []
    for part in label.split(","):
        match = re.fullmatch(r"(\d{1,2}(?:[.:]\d{2})?)\s*[-–]\s*(\d{1,2}(?:[.:]\d{2})?)", part.strip())
        if match:
            start, end = clock(match[1]), clock(match[2])
            if start and end and end > start:
                result.append((start, end))
        elif clock(part):
            result.append((clock(part), None))
    return result or [(None, None)]


def age_range(title, label="", description=""):
    # Specific month limits outrank coarse "all ages" or year labels.
    recommendation = re.search(r"fra\s+(\d+)\s*(?:mdr|måneder)", description, re.I)
    for text in (title, description, label):
        match = re.search(r"(\d+)\s*[-–]\s*(\d+)\s*(?:måneder|mdr\.?|months)", text, re.I)
        if match:
            low, high = int(match[1]), int(match[2])
            if recommendation:
                low = max(low, int(recommendation[1]))
            return low, high, f"{low}–{high} months", "Published month range"
    minimum = re.search(r"(?:alder\s*:\s*)?fra\s+(\d+)\s*år", description, re.I)
    plus = re.search(r"(\d+)\s*\+\s*(?:år|years)", title, re.I)
    if plus:
        ranges = re.findall(r"(\d+)\s*[-–]\s*\d+\s*år", title, re.I)
        low = min([int(plus[1])] + [int(value) for value in ranges]) * 12
        return low, None, f"{low // 12}+ years", "Published age groups"
    if minimum:
        low = int(minimum[1]) * 12
        return low, None, f"{minimum[1]}+ years", "Specific minimum age in the description"
    for text in (title, label):
        match = re.search(r"(\d+)\s*[-–]\s*(\d+)\s*(?:år|years)", text, re.I)
        if match:
            low, high = int(match[1]) * 12, int(match[2]) * 12
            if recommendation:
                low = max(low, int(recommendation[1]))
            return low, high, f"{low}–{high} months" if high <= 24 else f"{low // 12}–{high // 12} years", "Published age range"
    if re.search(r"alle aldre|all ages", label, re.I):
        return 0, None, "All ages", "Source lists all ages; not necessarily designed for babies"
    return None, None, "Age not stated", "Check the organiser's age guidance"


def area_for(address, venue):
    text = (address + " " + venue).lower()
    for terms, area in [
        (["2400", "københavn nv", "rentemester", "bispebjerg"], "Nordvest"),
        (["2200", "københavn n", "nørrebro", "osram", "blågård"], "Nørrebro"),
        (["2100", "københavn ø", "østerbro"], "Østerbro"),
        (["frederiksberg", "2000"], "Frederiksberg"),
        (["københavn v", "vesterbro", "absalon", "kristkirken", "carlsberg"], "Vesterbro"),
        (["2700", "brønshøj", "tingbjerg", "rytterskolen", "brøk"], "Brønshøj"),
        (["amager", "2300", "københavn s", "tårnby", "2770"], "Amager"),
        (["københavn k", "glyptotek", "tivoli", "hovedbibliotek", "nytorv"], "City centre"),
        (["valby", "2500"], "Valby"),
        (["vanløse", "2720"], "Vanløse"),
    ]:
        if any(term in text for term in terms):
            return area
    return "Other / not stated"


CURATED = {
    "legestue-i-osramhuset": {
        "summary": "Free, self-service play for parents on leave and their little ones.",
        "baby": True, "environment": "Indoor", "flexible": True, "duration": 45,
        "booking": "Drop in · no ticket",
        "facilities": ["High chairs", "Microwave", "Pram parking outside"],
        "notes": "Ground-floor small hall. Park prams outside; tidy up after play. Closed during school holidays and public holidays. Only explicitly published dates are included."
    },
    "barselstraening-paa-noerrebro": {
        "summary": "Parent-and-baby exercise in Nørrebrohallen.",
        "baby": True, "environment": "Indoor",
        "booking": "Sign up with the organiser · payment after first session",
        "price": "85 DKK / session · 300 DKK / 4 sessions"
    },
    "barselscafe-i-rytterskolen-0": {
        "summary": "Meet other parents with your baby in Rytterskolen.",
        "baby": True, "environment": "Indoor", "flexible": True,
        "booking": "Drop in · no registration",
        "notes": "Special themed sessions can have a separate fee; check the selected occurrence."
    },
    "hoppeloppen-selvbetjent-legestue-for-1-5-aar": {
        "summary": "Self-service indoor movement play for ages 1–5.",
        "environment": "Indoor", "flexible": True,
        "booking": "Drop in · no registration",
        "notes": "Only for ages 1–5; not for babies under one year or older siblings."
    },
    "babysalmesang-drop-in": {
        "summary": "Gentle singing and sensory play for babies aged 0–12 months.",
        "baby": True, "environment": "Indoor", "free": True, "price": "Free",
        "booking": "Drop in · no registration",
        "facilities": ["Feeding welcome", "Space to change baby"],
        "notes": "The organiser asks you to check for same-day cancellations before leaving. A church-based singing activity."
    },
    "babydans-3": {
        "summary": "Guided dancing with your baby in your arms; recommended from 3 months.",
        "baby": True, "environment": "Indoor"
    },
    "puls-styrke-med-baby-2": {
        "summary": "An adult exercise session with baby at Absalon.",
        "baby": True, "environment": "Indoor"
    },
}


def enrich(record):
    try:
        tree = Tree(fetch(record["url"]))
        event = json_event(tree)
        if not event:
            raise ValueError("Event detail has no readable structured event")
        location = event.get("location") or {}
        if isinstance(location, list):
            location = location[0] if location else {}
        address = location.get("address") or {}
        if isinstance(address, dict):
            address = compact(" ".join(str(address.get(key, "")) for key in
                                       ("streetAddress", "postalCode", "addressLocality")))
        record["address"] = address
        record["venue"] = schema_text(location.get("name")) or record.get("venue", "")
        description = compact(event.get("description", ""))
        low, high, label, basis = age_range(record["title"], record.get("ageLabel", ""), description)
        record.update(ageMin=low, ageMax=high, ageLabel=label, ageBasis=basis)
        if re.search(r"\bgratis\b", description, re.I) and re.search(
            r"(?:det er gratis at deltage|gratis adgang|gratis.*legestue)", description, re.I
        ):
            record.update(free=True, price="Free")
        if "EventCancelled" in str(event.get("eventStatus", "")):
            record["cancelled"] = True
        external = tree.root.find(lambda n: n.tag == "a" and "website for event" in n.text().lower())
        if external:
            link = external.attrs.get("href", "")
            if urlsplit(link).scheme in {"https", "http"}:
                record["bookingUrl"] = link
        record["detailVerified"] = True
    except FETCH_ERRORS as error:
        record["detailWarning"] = f"Detail page unavailable: {type(error).__name__}. Check source before booking."
        print(f"Detail lookup failed: {record['url']}: {error}", flush=True)
    record["area"] = area_for(record.get("address", ""), record.get("venue", ""))
    slug = urlsplit(record["url"]).path.rstrip("/").split("/")[-1]
    record.update(CURATED.get(slug, {}))
    record["baby"] = record.get("baby", False) or bool(re.search(
        r"baby|barsel", record["title"], re.I))
    if re.search(r"gratis adgang", record["title"], re.I):
        record.update(free=True, price="Free entry")
    return record


def base_event(title, url, venue, source):
    low, high, label, basis = age_range(title)
    return dict(title=compact(title), url=url, venue=compact(venue), source=source,
                kind="event", category="Event", environment="Not stated",
                ageMin=low, ageMax=high, ageLabel=label, ageBasis=basis,
                free=None, price="Price not verified", booking="Check tickets / availability",
                baby=False, flexible=False, duration=60, facilities=[], notes="",
                checked=datetime.now(TZ).isoformat(timespec="seconds"))


def kk_catalog():
    records, warnings = [], []
    for page in range(5):
        tree = Tree(fetch(KK_LIST + (f"&page={page}" if page else "")))
        settings = tree.root.find(lambda n: n.tag == "script" and
                                  n.attrs.get("data-drupal-selector") == "drupal-settings-json")
        if settings is None:
            raise ValueError("Municipal calendar markup changed")
        calendar = json.loads(settings.text()).get("eventCalendar")
        if not isinstance(calendar, dict):
            raise ValueError("Municipal schedule data unavailable")
        cards = [n for n in tree.root.walk() if n.attrs.get("data-node-id") and n.has_class("card-grid-item")]
        for card in cards:
            anchor = card.find(lambda n: n.tag == "a" and n.attrs.get("href", "").startswith("/det-sker/"))
            heading = card.find(lambda n: n.tag == "h3")
            if not anchor or not heading:
                continue
            meta = calendar.get(card.attrs["data-node-id"], {})
            defaults = meta.get("event_defaults", {})
            item = base_event(heading.text(), urljoin(KK, anchor.attrs["href"]),
                              defaults.get("place", ""), "Kultur & Fritid N")
            price = defaults.get("price_value")
            if price:
                item["price"] = " · ".join(price) if isinstance(price, list) else str(price)
                item["free"] = bool(re.fullmatch(r"gratis", item["price"], re.I))
            status = " ".join(str(defaults.get(key, "")) for key in ("status_key", "status_name"))
            item["cancelled"] = bool(re.search(r"aflyst|cancel", status, re.I))
            item["soldOut"] = bool(re.search(r"udsolgt|sold", status, re.I))
            ticket = defaults.get("ticket_link", "")
            if ticket and urlsplit(ticket).scheme in {"https", "http"}:
                item["bookingUrl"] = ticket
            occurrences = meta.get("event_occurrences") or {}
            for day, slots in occurrences.items():
                for slot in slots:
                    timing = slot.get("date", {})
                    start, end = clock(timing.get("hour_start", "")), clock(timing.get("hour_end", ""))
                    records.append(dict(item, date=day, start=start, end=end))
            if not occurrences:
                date_node = card.find(lambda n: n.has_class("date-text"))
                text = compact(date_node.text()) if date_node else ""
                match = re.search(r"(\d{1,2})\.\s*(\w{3})\.?\s*(\d{4})\s+Kl\.\s*(.*)", text)
                if match and match[2].lower() in MONTHS:
                    day = date(int(match[3]), MONTHS[match[2].lower()], int(match[1])).isoformat()
                    for start, end in times(match[4]):
                        records.append(dict(item, date=day, start=start, end=end))
                else:
                    warnings.append(f"Could not read the date for {item['title']}. Omitted, not assumed daily.")
        next_page = tree.root.find(lambda n: n.has_class("pager__item--next"))
        if not next_page:
            break
    else:
        warnings.append("Municipal results exceeded five pages; coverage is partial.")
    return records, warnings


def bib_records(day):
    url = BIB + f"/koebenhavn/events/on/{day}?size=100&type=Event"
    tree = Tree(fetch(url))
    result = []
    seen = set()
    for anchor in tree.root.walk():
        href = anchor.attrs.get("href", "")
        if anchor.tag != "a" or not href.startswith("/events/") or href.endswith("/new"):
            continue
        nodes = list(anchor.walk())
        time_node = next((node for node in nodes if node.tag == "div" and
                          compact(node.text()).startswith("Kl.") and
                          not any(isinstance(c, Node) and c.tag == "div" for c in node.children)), None)
        if not time_node:
            continue
        heading = next((node for node in nodes if node.tag in {"h2", "h3"}), None)
        if not heading:
            # Current listing uses a direct title div, not a heading.
            heading = next((node for node in nodes if node.tag == "div" and node.has_class("font-bold")), None)
        if not heading:
            raise ValueError("Børn i byen event title markup changed")
        info = next((node for node in nodes if node.tag == "span" and "år" in node.text()), None)
        if not info:
            info = next((node for node in nodes if node.tag == "span" and "Alle aldre" in node.text()), None)
        parts = [compact(c) for c in (info.children if info else []) if isinstance(c, str) and compact(c)]
        venue = parts[0] if parts else ""
        age_label = parts[-1] if parts else ""
        item = base_event(heading.text(), BIB + href, venue, "Børn i byen")
        item["ageLabel"] = age_label
        low, high, label, basis = age_range(item["title"], age_label)
        item.update(ageMin=low, ageMax=high, ageLabel=label, ageBasis=basis)
        for start, end in times(time_node.text()):
            key = (href, start, end)
            if key not in seen:
                seen.add(key)
                result.append(dict(item, date=day, start=start, end=end))
    # A redesigned page must not masquerade as an empty successful calendar.
    if not result and not tree.root.find(lambda n: n.tag == "a" and
                                         f"/events/on/{day}" in n.attrs.get("href", "")):
        text = compact(tree.root.text()).lower()
        if not any(term in text for term in ("ingen events", "ingen arrangementer", "ingen resultater")):
            raise ValueError("No readable Børn i byen events; verify the calendar on the source")
    return result


def snapshot():
    path = ROOT / "snapshot.json"
    if path.exists():
        return json.loads(path.read_text())
    return {"days": {}, "places": json.loads((ROOT / "places.json").read_text())}


def lookup(day):
    records, statuses = [], []
    for name, loader in [
        ("Kultur & Fritid N", lambda: kk_catalog()),
        ("Børn i byen", lambda: (bib_records(day), [])),
    ]:
        try:
            items, warnings = loader()
            items = [item for item in items if item["date"] == day]
            records.extend(items)
            statuses.append({"name": name, "ok": True, "count": len(items), "warnings": warnings})
        except FETCH_ERRORS as error:
            print(f"{name} lookup failed: {error}", flush=True)
            statuses.append({"name": name, "ok": False, "error": str(error)})
    # Fetch each detail once even when the listing contains several performances.
    by_url = {record["url"]: record.copy() for record in records}
    with ThreadPoolExecutor(max_workers=4) as pool:
        details = dict(zip(by_url, pool.map(enrich, by_url.values())))
    unique = {}
    for record in records:
        detail = details[record["url"]]
        item = dict(record, **{key: value for key, value in detail.items()
                              if key not in {"date", "start", "end"}})
        key = (re.sub(r"\W+", "", item["title"].lower()), item["date"], item["start"])
        item["id"] = "|".join((item["url"], item["date"], item["start"] or "unknown"))
        if key in unique:
            unique[key].setdefault("alsoListed", []).append(item["url"])
        else:
            unique[key] = item
    result = {
        "date": day, "events": list(unique.values()), "sources": statuses,
        "checked": datetime.now(TZ).isoformat(timespec="seconds"),
        "complete": all(status["ok"] and not status.get("warnings") for status in statuses),
    }
    with LOCK:
        data = snapshot()
        # A failed refresh never overwrites the last successful snapshot.
        if all(status["ok"] for status in statuses):
            data["days"][day] = result
            data["places"] = json.loads((ROOT / "places.json").read_text())
            temporary = ROOT / "snapshot.json.tmp"
            temporary.write_text(json.dumps(data, ensure_ascii=False))
            temporary.replace(ROOT / "snapshot.json")
    return result


def render():
    payload = json.dumps(snapshot(), ensure_ascii=False).replace("<", "\\u003c")
    return (ROOT / "planner.template.html").read_text().replace("__PLANNER_DATA__", payload).encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") not in allowed:
            self.send_error(403, "Use the localhost planner address")
            return
        parsed = urlsplit(self.path)
        try:
            if parsed.path in {"/", "/planner.html", "/download"}:
                self.respond(render(), "text/html; charset=utf-8",
                             download=parsed.path == "/download")
            elif parsed.path == "/api/events":
                query = parse_qs(parsed.query)
                value = query.get("date", [""])[0]
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    raise ValueError("Choose a valid date")
                date.fromisoformat(value)
                if query.get("refresh") == ["1"]:
                    with LOCK:
                        CACHE.clear()
                self.respond(json.dumps(lookup(value), ensure_ascii=False).encode(), "application/json")
            elif parsed.path == "/health":
                self.respond(b'{"ok":true,"app":"little-days"}', "application/json")
            elif parsed.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
            else:
                self.send_error(404)
        except ValueError as error:
            self.respond(json.dumps({"error": str(error)}).encode(), "application/json", 400)
        except OSError as error:
            print(f"Planner request failed: {error}", flush=True)
            self.respond(b'{"error":"Could not read or save planner data."}', "application/json", 500)

    def respond(self, body, content_type, status=200, download=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="little-days.html"')
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--build", action="store_true", help="Refresh today and write a standalone HTML copy")
    parser.add_argument("--open", action="store_true", help="Open the planner after the server is listening")
    parser.add_argument("--date", default=datetime.now(TZ).date().isoformat())
    args = parser.parse_args()
    if args.build:
        result = lookup(date.fromisoformat(args.date).isoformat())
        (ROOT / "planner.html").write_bytes(render())
        print(json.dumps({"events": len(result["events"]), "sources": result["sources"]}, ensure_ascii=False))
        return
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Little Days is ready at http://127.0.0.1:{args.port}", flush=True)
    if args.open:
        import webbrowser
        threading.Thread(target=webbrowser.open, args=(f"http://127.0.0.1:{args.port}",), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
