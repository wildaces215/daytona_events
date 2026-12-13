#!/usr/bin/env python3
"""Build a self-contained Daytona Beach events board (board.html).

Sources (both unofficial/undocumented, may change without notice):
  - Eventbrite internal destination search (needs CSRF cookie dance)
  - Meetup gql2 persisted query recommendedEventsWithSeries (needs browser-ish headers)

Filters: in-person events only (online events excluded), within 50 miles of
Daytona Beach (28.94, -80.89). Neither source exposes venue coordinates, so
distance is resolved from locality/city names against a built-in gazetteer
(plus Nominatim fallback with a local cache for anything unknown).

Output: board.html next to this script (data embedded, no server needed).
"""
import json, math, re, sys, pathlib, datetime
import requests

HERE = pathlib.Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}
SESSION = requests.Session()
SESSION.headers.update(UA)

ORIGIN = (28.94, -80.89)  # Daytona Beach
MAX_MILES = 50
NOW = datetime.datetime.now()

# Towns/cities in and around Volusia, Flagler and north Brevard counties (lat, lon)
GAZETTEER = {
    "daytona beach": (28.940, -80.890), "daytona beach shores": (29.199, -80.991),
    "south daytona": (29.128, -81.006), "holly hill": (29.157, -81.016),
    "ormond beach": (29.285, -81.055), "ormond-by-the-sea": (29.305, -81.068),
    "port orange": (29.093, -81.022), "ponce inlet": (29.077, -80.927),
    "new smyrna beach": (29.026, -80.929), "edgewater": (28.986, -80.955),
    "oak hill": (28.877, -80.927), "de land": (29.028, -81.303), "deland": (29.028, -81.303),
    "orange city": (28.943, -81.274), "deltona": (28.900, -81.235), "debary": (28.943, -81.252),
    "lake helen": (29.035, -81.184), "cassadaga": (29.017, -81.139), "de leon springs": (29.108, -81.376),
    "deleon springs": (29.108, -81.376), "barberville": (29.208, -81.272), "pierson": (29.200, -81.343),
    "seville": (29.170, -81.400), "volusia county": (29.030, -81.070),
    "palm coast": (29.585, -81.207), "flagler beach": (29.470, -81.129), "bunnell": (29.459, -81.251),
    "marineland": (29.683, -81.228), "beverly beach": (29.545, -81.149), "federal point": (29.551, -81.143),
    "titusville": (28.608, -80.807), "rockledge": (28.390, -80.807),
    "cocoa": (28.357, -80.744), "cape canaveral": (28.392, -80.608),
    "port st. john": (28.711, -80.926), "palm coast park": (29.585, -81.207),
}

def haversine_mi(a, b):
    R = 3958.8
    la1, lo1, la2, lo2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))

_geo_cache = {}
CACHE_FILE = HERE / ".geocache.json"
if CACHE_FILE.exists():
    try:
        _geo_cache = json.loads(CACHE_FILE.read_text())
    except Exception:
        _geo_cache = {}

def geocode(name):
    key = name.strip().lower()
    if not key:
        return None
    if key in GAZETTEER:
        return GAZETTEER[key]
    if key in _geo_cache:
        v = _geo_cache[key]
        return tuple(v) if v else None
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": f"{name}, Florida, USA", "format": "json", "limit": 1},
                         headers=UA, timeout=15)
        hits = r.json()
        coords = (float(hits[0]["lat"]), float(hits[0]["lon"])) if hits else None
    except Exception:
        coords = None
    _geo_cache[key] = list(coords) if coords else None
    try:
        CACHE_FILE.write_text(json.dumps(_geo_cache))
    except Exception:
        pass
    return coords

def within_50mi(*names):
    """True if any candidate place name resolves within 50 mi of Daytona Beach."""
    for raw in names:
        if not raw:
            continue
        candidates = [raw] + [p.strip() for p in re.split(r"[,/()|]", raw) if len(p.strip()) > 2]
        for cand in candidates:
            c = geocode(cand)
            if c and haversine_mi(ORIGIN, c) <= MAX_MILES:
                return True
        low = raw.lower()
        for town, coords in GAZETTEER.items():
            if town in low and haversine_mi(ORIGIN, coords) <= MAX_MILES:
                return True
    return False


def fetch_eventbrite():
    """Internal search endpoint; requires csrftoken cookie + matching X-CSRFToken and Referer."""
    out = []
    try:
        r = SESSION.get("https://www.eventbrite.com/d/fl--daytona-beach/events/", timeout=30)
        ref = r.url
        csrf = SESSION.cookies.get("csrftoken")
        r = SESSION.post(
            "https://www.eventbrite.com/api/v3/destination/search/",
            headers={"Content-Type": "application/json", "X-CSRFToken": csrf or "", "Referer": ref},
            json={"event_search": {"q": "daytona beach", "dates": "current_future",
                                    "page": 1, "page_size": 40}},
            timeout=30)
        r.raise_for_status()
        results = r.json().get("events", {}).get("results", [])
        for e in results:
            if e.get("is_online_event"):
                continue  # in-person only
            loc = next((l["name"] for l in e.get("locations", []) if l.get("type") == "locality"), None)
            region = next((l["name"] for l in e.get("locations", []) if l.get("type") == "region"), None)
            if not within_50mi(loc, f"{e.get('name','')}", None if loc else region):
                continue
            tags = [t.get("display_name") for t in e.get("tags", [])
                    if t.get("prefix") in ("EventbriteCategory", "EventbriteSubCategory")]
            out.append({
                "source": "Eventbrite",
                "id": str(e.get("id")),
                "title": e.get("name") or "Untitled",
                "date": e.get("start_date") or "",
                "time": e.get("start_time") or "",
                "url": e.get("url") or e.get("tickets_url") or "",
                "venue": loc or region or "Volusia area",
                "summary": (e.get("summary") or "").strip(),
                "online": False,
                "tags": [t for t in tags if t][:3],
            })
    except Exception as ex:
        print(f"[warn] Eventbrite fetch failed: {ex}", file=sys.stderr)
    return out


def fetch_meetup():
    """gql2 persisted query the meetup.com web app uses; needs apollographql-client-name header."""
    out = []
    body = {"operationName": "recommendedEventsWithSeries",
            "variables": {"first": 50, "lat": ORIGIN[0], "lon": ORIGIN[1],
                          "startDateRange": NOW.strftime("%Y-%m-%dT00:00:00-05:00[US/Eastern]"),
                          "numberOfEventsForSeries": 5,
                          "seriesStartDate": NOW.strftime("%Y-%m-%d"),
                          "sortField": "RELEVANCE",
                          "doConsolidateEvents": True, "doPromotePaypalEvents": False,
                          "indexAlias": '{"filterOutWrongLanguage": "true","modelVersion": "split_offline_online"}',
                          "dataConfiguration": '{"isSimplifiedSearchEnabled": true, "include_events_from_user_chapters": true}'},
            "extensions": {"persistedQuery": {"version": 1,
                          "sha256Hash": "fe189ee9858cbae80c3cb4100ed216f1c60b4f2956d26e27187fb6d0aca23506"}}}
    try:
        r = SESSION.post("https://www.meetup.com/gql2",
                         headers={"Content-Type": "application/json",
                                  "Accept": "*/*",
                                  "apollographql-client-name": "nextjs-web",
                                  "Origin": "https://www.meetup.com",
                                  "Referer": "https://www.meetup.com/find/?location=Daytona%20Beach%2C%20FL%2C%20USA&source=EVENTS"},
                         json=body, timeout=30)
        r.raise_for_status()
        edges = r.json().get("data", {}).get("result", {}).get("edges", [])
        for e in edges:
            n = e.get("node") or {}
            if (n.get("eventType") or "").upper() == "ONLINE":
                continue  # in-person only
            v = n.get("venue") or {}
            raw_city = (v.get("city") or "").strip()
            city = raw_city.split(",")[0].strip()  # "Ponce Inlet, FL 32127" -> "Ponce Inlet"
            group = (n.get("group") or {}).get("name") or ""
            venue_name = v.get("name") or group or "Meetup"
            if venue_name.lower() == "online event":
                continue
            if city:
                if not within_50mi(city):
                    continue
            elif not within_50mi(group, n.get("title", "")):
                # no address on the venue; keep only if title/group names a known nearby town
                continue
            dt = n.get("dateTime") or ""
            d, t = (dt.split("T") + ["", ""])[:2] if dt else ("", "")
            out.append({
                "source": "Meetup",
                "id": str(n.get("id")),
                "title": n.get("title") or "Untitled",
                "date": d,
                "time": t[:5],
                "url": n.get("eventUrl") or "",
                "venue": f"{venue_name} — {city}" if city else venue_name,
                "summary": re.sub(r"<[^>]+>", " ", n.get("description") or "").strip()[:240],
                "online": False,
                "tags": [group] if group else [],
            })
    except Exception as ex:
        print(f"[warn] Meetup fetch failed: {ex}", file=sys.stderr)
    return out


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Daytona Beach — What's On (In Person, ≤50 mi)</title>
<style>
:root{--bg:#10141c;--card:#1a2030;--line:#2b3450;--txt:#e8eaf2;--dim:#9aa3b8;--eb:#f05537;--mu:#f65858;--acc:#ffc857}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{padding:28px 32px 16px;border-bottom:1px solid var(--line);display:flex;flex-wrap:wrap;gap:14px;align-items:flex-end;justify-content:space-between}
h1{font-size:26px;margin:0}
.sub{color:var(--dim);font-size:13px;margin-top:4px}
.controls{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--txt);border-radius:8px;padding:8px 12px;min-width:220px}
.chip{border:1px solid var(--line);background:var(--card);color:var(--dim);border-radius:999px;padding:6px 14px;cursor:pointer;font-size:13px}
.chip.on{color:#111;background:var(--acc);border-color:var(--acc);font-weight:600}
main{padding:20px 32px 60px;display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px;max-width:1400px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:8px;transition:transform .15s}
.card:hover{transform:translateY(-2px);border-color:var(--acc)}
.top{display:flex;justify-content:space-between;gap:10px;font-size:12px;color:var(--dim)}
.badge{font-weight:700;font-size:11px;letter-spacing:.06em;text-transform:uppercase;border-radius:4px;padding:2px 7px;height:fit-content}
.badge.Eventbrite{background:var(--eb);color:#fff}
.badge.Meetup{background:var(--mu);color:#fff}
h2{font-size:16px;margin:0;line-height:1.35}
h2 a{color:var(--txt);text-decoration:none}
h2 a:hover{color:var(--acc)}
.meta{font-size:13px;color:var(--dim)}
.summary{font-size:13px;color:#c6ccdd;max-height:3.6em;overflow:hidden}
.tags{display:flex;gap:6px;flex-wrap:wrap}
.tag{font-size:11px;border:1px solid var(--line);border-radius:999px;color:var(--dim);padding:1px 8px}
footer{color:var(--dim);font-size:12px;padding:0 32px 30px}
.empty{color:var(--dim);padding:40px;text-align:center;grid-column:1/-1}
</style>
</head>
<body>
<header>
  <div>
    <h1>Daytona Beach — What&rsquo;s On</h1>
    <div class="sub">In-person events only · within 50 miles of Daytona Beach · generated __STAMP__ · __EB__ Eventbrite + __MU__ Meetup</div>
  </div>
  <div class="controls">
    <input type="search" id="q" placeholder="Filter events…" aria-label="Filter events">
    <button class="chip on" data-src="">All</button>
    <button class="chip" data-src="Eventbrite">Eventbrite</button>
    <button class="chip" data-src="Meetup">Meetup</button>
  </div>
</header>
<main id="grid"></main>
<footer>Sources: eventbrite.com internal destination search · meetup.com gql2. Filtered to in-person, ≤50 mi from 28.94°N 80.89°W. Rebuild with <code>python3 refresh.py</code>. Event links open on the source site.</footer>
<script>
const EVENTS = __DATA__;
let src = "", q = "";
const grid = document.getElementById("grid");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function fmtDate(d, t){ if(!d) return "Date TBD"; const dt = new Date(d + "T" + (t || "00:00") + ":00"); if (isNaN(dt)) return d; return dt.toLocaleDateString("en-US",{weekday:"short",month:"short",day:"numeric"}) + (t ? " · " + dt.toLocaleTimeString("en-US",{hour:"numeric",minute:"2-digit"}) : ""); }
function render(){
  const ql = q.trim().toLowerCase();
  const rows = EVENTS.filter(e => (!src || e.source === src) && (!ql || [e.title,e.venue,e.summary,(e.tags||[]).join(" ")].join(" ").toLowerCase().includes(ql)));
  grid.innerHTML = rows.length ? rows.map(e => `<article class="card">
    <div class="top"><span class="badge ${esc(e.source)}">${esc(e.source)}</span><span>${esc(fmtDate(e.date, e.time))}</span></div>
    <h2><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a></h2>
    <div class="meta">${esc(e.venue || "")}</div>
    ${e.summary ? `<div class="summary">${esc(e.summary)}</div>` : ""}
    <div class="tags">${(e.tags||[]).map(t=>`<span class="tag">${esc(t)}</span>`).join("")}</div>
  </article>`).join("") : '<div class="empty">No events match.</div>';
}
document.getElementById("q").addEventListener("input", e => { q = e.target.value; render(); });
document.querySelectorAll(".chip").forEach(b => b.addEventListener("click", () => { document.querySelectorAll(".chip").forEach(x=>x.classList.remove("on")); b.classList.add("on"); src = b.dataset.src; render(); }));
render();
</script>
</body>
</html>
"""


def main():
    eb = fetch_eventbrite()
    mu = fetch_meetup()
    events = eb + mu
    events.sort(key=lambda e: (e["date"] or "9999", e["time"] or "99:99"))
    stamp = NOW.strftime("%Y-%m-%d %H:%M")
    html = (TEMPLATE
            .replace("__STAMP__", stamp)
            .replace("__EB__", str(len(eb)))
            .replace("__MU__", str(len(mu)))
            .replace("__DATA__", json.dumps(events, ensure_ascii=False)))
    out = HERE / "board.html"
    out.write_text(html, encoding="utf-8")
    (HERE / "data.json").write_text(json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out} — {len(eb)} Eventbrite + {len(mu)} Meetup = {len(events)} in-person events ≤{MAX_MILES} mi")


if __name__ == "__main__":
    main()
