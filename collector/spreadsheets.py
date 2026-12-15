"""Construction spreadsheets and workbooks (XLSX, XLS, XLSM, ODS, CSV) from government open-data catalogues (CKAN).

Each query is searched on every portal; only datasets with an open licence and English text are kept, and only their
spreadsheet resources are downloaded. Results land in Public Data/22 Spreadsheets & Workbooks/<topic>/<portal>/.
"""
import re
import time
from urllib.parse import urlparse

from .common import english, get, safe, session
from .public import PUB, _download, _open_portal, meta_note

ROOT = f"{PUB}/22 Spreadsheets & Workbooks"

PORTALS = {  # name: CKAN action API base
    "data.gov.uk (UK)": "https://data.gov.uk/api/action",
    "open.canada.ca (Canada)": "https://open.canada.ca/data/api/action",
    "data.gov.au (Australia)": "https://data.gov.au/data/api/3/action",  # returns 503 while under maintenance
    "data.govt.nz (New Zealand)": "https://catalogue.data.govt.nz/api/3/action",
    "data.gov.ie (Ireland)": "https://data.gov.ie/api/3/action",
}

TOPICS = {
    "Cost Estimating & Unit Prices": ["construction cost", "unit price", "bid tabulation", "bid prices",
                                      "engineer estimate", "construction cost index", "building cost"],
    "Capital Projects & Programmes": ["capital projects", "capital program", "construction projects",
                                      "infrastructure projects", "public works projects"],
    "Contracts & Procurement": ["construction contracts", "construction tenders", "construction procurement",
                                "contract awards construction"],
    "Building Permits & Housing Starts": ["building permits", "housing starts", "new dwellings", "house building",
                                          "residential construction"],
    "Construction Output & Spending": ["construction spending", "construction output", "value of construction",
                                       "construction industry statistics"],
    "Materials & Price Indices": ["construction materials prices", "building materials", "producer price construction"],
    "Labour, Wages & Employment": ["construction employment", "construction wages", "prevailing wage",
                                   "construction workforce"],
    "Health & Safety": ["construction injuries", "construction fatalities", "construction safety inspections"],
    "Roads, Bridges & Transport": ["bridge inventory", "road construction", "highway construction", "pavement condition"],
    "Facilities & Asset Management": ["asset register buildings", "facility condition", "building energy",
                                      "property portfolio"],
}

SHEET_FMT = {"xlsx", "xls", "xlsm", "ods", "csv"}
FQ = 'res_format:(XLSX OR XLS OR xlsx OR xls OR "MS Excel" OR ODS OR CSV)'


STOP = {"for", "of", "and", "the"}


def _want(q):
    return [w for w in q.lower().split() if w not in STOP]


def _ext(res):
    fmt = (res.get("format") or "").lower().replace("ms excel", "xls").strip(". ")
    path = urlparse(res.get("url") or "").path.lower()
    m = re.search(r"\.(xlsx|xls|xlsm|ods|csv)$", path)
    if m:
        return m.group(1)
    return fmt if fmt in SHEET_FMT else None


def ckan(sink, st, per_query=6, per_dataset=4, cap=300 * 2 ** 20):
    """Spreadsheet resources from UK/Canada/Australia/NZ/Ireland CKAN catalogues (US portals: opendata source); workbooks (xlsx/xls) before CSV."""
    s = session()
    s.headers["User-Agent"] = "construction-research-collector/1.0"
    seen = st.setdefault("ckan_seen", [])
    seen_set = set(seen)
    offs = st.setdefault("ckan_offset", {})
    n = 0
    for topic, queries in TOPICS.items():
        for q in queries:
            for portal, api in PORTALS.items():
                if sink.full():
                    return n
                key = f"{portal}|{q}"
                off = offs.get(key, 0)
                time.sleep(1)
                r = get(s, f"{api}/package_search", params={"q": q, "fq": FQ, "rows": 25, "start": off}, tries=2)
                try:
                    res = r.json()["result"]["results"] if r else []
                except Exception:
                    res = []
                offs[key] = off + 25 if res else 0
                took = 0
                for d in res:
                    if took >= per_query or sink.full():
                        break
                    dkey = f"{portal}/{d.get('name') or d.get('id')}"
                    title = d.get("title") or d.get("name") or "dataset"
                    lic = d.get("license_title") or d.get("license_id") or ""
                    if dkey in seen_set or not _open_portal(lic) or not english(
                            f"{title} {(d.get('notes') or '')[:2000]}"):
                        continue
                    text = " ".join([title, " ".join(t.get("name", "") for t in d.get("tags") or [])]).lower()
                    words = set(re.findall(r"[a-z0-9]+", text))
                    if not all(w in words or w + "s" in words for w in _want(q)):
                        continue  # loose catalogue match: every query word must appear in title or tags
                    seen.append(dkey)
                    seen_set.add(dkey)
                    sheets = [(x, _ext(x)) for x in d.get("resources", []) if x.get("url") and _ext(x)]
                    sheets.sort(key=lambda t: t[1] == "csv")  # Excel workbooks first
                    dest = f"{ROOT}/{topic}/{portal}/{safe(title, 90)}"
                    got, used = 0, set()
                    for i, (x, ext) in enumerate(sheets[:per_dataset]):
                        name = safe(x.get("name") or urlparse(x["url"]).path.rsplit("/", 1)[-1] or "data", 90)
                        if name.lower().endswith("." + ext):
                            name = name[:-len(ext) - 1]
                        if name.lower() in used:  # several resources share a name (e.g. "Dataset")
                            name = f"{name} ({i + 1})"
                        used.add(name.lower())
                        name = f"{name}.{ext}"
                        time.sleep(0.5)
                        if _download(s, x["url"], cap, sink, f"{dest}/{name}"):
                            got += 1
                    if got:
                        org = (d.get("organization") or {}).get("title")
                        meta_note(sink, dest, {"source": f"{portal} CKAN catalogue", "publisher": org,
                                               "dataset": d.get("url") or d.get("name"), "license": lic or "not stated",
                                               "search": q, "files": got,
                                               "description": (d.get("notes") or "")[:4000]})
                        took += 1
                        n += got
    return n


SOURCES = {"spreadsheets": ckan}
