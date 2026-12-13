# daytona_events

A single-page board of **in-person events within 50 miles of Daytona Beach, FL** — pulled from Eventbrite and Meetup. Static site, no backend, no build step.

**Live:** https://daytona-events-wildaces215.vercel.app/ — static deployment on Vercel, auto-deployed from `main` on every push.

## What it shows

- Events from two sources, merged and sorted by date:
  - **Eventbrite** via the internal `destination/search` endpoint (unofficial; needs a CSRF token dance)
  - **Meetup** via the `gql2` persisted query the meetup.com web app uses (`recommendedEventsWithSeries`)
- **In-person only** — online events are filtered out (Eventbrite `is_online_event`, Meetup `eventType == ONLINE`).
- **≤ 50 miles from Daytona Beach** (28.94°N, 80.89°W). Neither API returns venue coordinates, so distance is resolved from locality/city names against a built-in gazetteer of Volusia/Flagler/north-Brevard towns (haversine), with a cached Nominatim fallback for unknown localities. Anything that can't be resolved near Daytona Beach is excluded.
- Each event links out to the source site for tickets/details.

## Files

| File | Purpose |
|---|---|
| `index.html` | Self-contained board (data embedded, no server needed) |
| `refresh.py` | Re-fetches both sources, rebuilds `index.html` + `data.json` |
| `data.json` | Latest normalized snapshot (audit/debug) |

## Refresh the data

```bash
python3 refresh.py
```

Requires Python 3 + `requests`. Prints how many events were kept per source and rewrites `index.html`. Run it, then commit/push (or just open `index.html` locally).

## Caveats

- Both endpoints are **unofficial and undocumented** — they can change or start rejecting requests at any time.
- Eventbrite's location filter is fuzzy; distance filtering here is best-effort via the locality name, not exact venue coordinates.
- The deployed page is a snapshot from the last `refresh.py` run; it does not update itself.

Built with Hermes Agent. Data belongs to Eventbrite and Meetup; respect their terms of service.
