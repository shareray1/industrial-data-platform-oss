# SmartOps Web · Community preview

This is a sanitized, read-only selection of the original SmartOps front-end pages. It includes the overview, device, water, chiller, gas, barrel-weight, trend, recommendation, and health views. HTML, CSS, and JavaScript are included as editable source; no production credentials, device addresses, or bundled third-party vendor assets are included.

## Try the sample-data preview

From this directory:

```bash
python3 -m http.server 18765 --bind 127.0.0.1
```

Open `http://127.0.0.1:18765/index.html?demo=1`. The banner explicitly labels all values as **sample data, not live device data**. The preview never sends device-control or manual-write requests. Other included pages are linked from the navigation; the demo flag persists in this browser tab.

## Connect a read-only API

The UI uses same-origin `/api/*` routes. Without `?demo=1`, it expects a compatible SmartOps API and must display unavailable data when that API is absent. The API contract currently used by the pages includes `/api/latest`, `/api/config`, `/api/health`, `/api/history`, and `/api/recommendations/latest`. The production backend and device-control endpoints are not part of this Community front-end release. The shipped `assets/api.js` rejects write requests.

This preview preserves the original page structure and visual system while replacing field addresses with documentation-only addresses. It does not claim field deployment acceptance.
