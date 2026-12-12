"""Construction-site, house-building and drone footage (user, 2026-11-12): openly licensed video only.

  sitevideos  Internet Archive (CC and public-domain recordings: smallest MP4 + subtitles) and Wikimedia Commons
              videos (CC and public domain, original file), filed as
              22 Construction Site & Drone Footage/<theme>/<source>/<title>/

Footage can show real places and people. Only licences that allow reuse are taken, and each folder records its
licence and where it came from (meta_note). Nothing is cut or edited.
"""
import time
from urllib.parse import quote

from .common import english, get, safe, session
from .public import PUB, _download, meta_note

SITE = f"{PUB}/22 Construction Site & Drone Footage"
CAP = 800 * 2 ** 20  # per Commons file
LIC_OK = ("creativecommons.org", "publicdomain")
LIC_WORDS = ("cc by", "cc-by", "cc0", "public domain", "pd-")

# theme -> search phrases (every word of a phrase must appear in the title/subjects/description)
SEARCHES = {
    "Drone & Aerial Footage": ["drone construction site", "aerial construction site", "aerial view building site",
                               "drone footage house", "drone footage building construction", "aerial footage new houses"],
    "House Building Timelapse": ["house construction timelapse", "building a house timelapse", "house being built",
                                 "new house construction time lapse", "timelapse house construction"],
    "Construction Sites": ["construction site footage", "construction site time lapse", "construction crane footage",
                           "building site video", "concrete pouring construction site", "steel frame construction video"],
    "Skyscrapers & Towers": ["skyscraper construction timelapse", "tower construction time lapse"],
    "Construction Technology": ["construction robot", "3d printed house construction", "BIM site walkthrough",
                                "laser scanning construction site", "construction drone survey"],
}


def _ok_license(text):
    t = (text or "").lower()
    return any(w in t for w in LIC_WORDS) or any(x in t for x in LIC_OK)


def _ia(s, sink, st, per_phrase=2):
    seen = st.setdefault("sitevideo_ia_seen", [])
    seen_set = set(seen)
    n = 0
    for theme, phrases in SEARCHES.items():
        for q in phrases:
            if sink.full():
                return n
            time.sleep(1)
            r = get(s, "https://archive.org/advancedsearch.php", params={
                "q": f'{q} AND mediatype:movies', "fl[]": ["identifier", "title", "licenseurl", "subject",
                                                              "description", "language"],
                "rows": 50, "page": 1, "output": "json", "sort[]": "downloads desc"})
            docs = r.json().get("response", {}).get("docs", []) if r else []
            want = [w for w in q.lower().split() if len(w) > 2]
            took = 0
            for doc in docs:
                if took >= per_phrase or sink.full():
                    break
                ident, lic = doc["identifier"], doc.get("licenseurl") or ""
                if ident in seen_set or not any(x in lic for x in LIC_OK):
                    continue
                subj = doc.get("subject") or ""
                # every word must be in the title (not the description or subjects), so loose matches are dropped
                text = str(doc.get("title", "")).lower()
                if not all(w in text for w in want) or not english(text, doc.get("language")):
                    continue
                seen.append(ident)
                seen_set.add(ident)
                md = get(s, f"https://archive.org/metadata/{ident}")
                files = md.json().get("files", []) if md else []
                vids = {}
                for f in files:  # smallest MP4 per original video
                    nm = f.get("name", "")
                    if nm.lower().endswith(".mp4") and f.get("size"):
                        stem = nm.rsplit(".", 1)[0].replace(".ia", "").rsplit("_512kb", 1)[0]
                        if stem not in vids or int(f["size"]) < int(vids[stem]["size"]):
                            vids[stem] = f
                if not vids:
                    continue
                dest = f"{SITE}/{theme}/Internet Archive/{safe(doc.get('title') or ident, 90)}"
                got = 0
                for f in sorted(vids.values(), key=lambda f: f["name"])[:10]:
                    if sink.full():
                        break
                    if _download(s, f"https://archive.org/download/{ident}/{quote(f['name'])}", 2 * 2 ** 30, sink,
                                 f"{dest}/{f['name'].rsplit('/', 1)[-1]}"):
                        got += 1
                if got:
                    meta_note(sink, dest, {"source": "Internet Archive", "item": f"https://archive.org/details/{ident}",
                                           "title": doc.get("title"), "license": lic, "search": q})
                    took += 1
                    n += 1
    return n


def _commons(s, sink, st, per_phrase=4):
    seen = st.setdefault("sitevideo_commons_seen", [])
    seen_set = set(seen)
    n = 0
    for theme, phrases in SEARCHES.items():
        for q in phrases:
            if sink.full():
                return n
            r = get(s, "https://commons.wikimedia.org/w/api.php", params={
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                "gsrsearch": f"filetype:video {q}", "gsrlimit": 30, "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata"})
            pages = ((r.json() if r else {}).get("query") or {}).get("pages", {})
            took = 0
            for p in pages.values():
                if took >= per_phrase or sink.full():
                    break
                info = (p.get("imageinfo") or [{}])[0]
                mime, url, size = info.get("mime", ""), info.get("url") or "", info.get("size", 0)
                if not mime.startswith("video/") or not url or size > CAP or url in seen_set:
                    continue
                meta = info.get("extmetadata") or {}
                lic = (meta.get("LicenseShortName") or {}).get("value", "")
                if not _ok_license(lic):
                    continue
                title = p.get("title", "").replace("File:", "").rsplit(".", 1)[0]
                ext = url.rsplit(".", 1)[-1].lower()
                if ext not in ("webm", "ogv", "mp4", "mov"):
                    continue
                dest = f"{SITE}/{theme}/Wikimedia Commons/{safe(title, 100)}"
                if _download(s, url, CAP, sink, f"{dest}/{safe(title, 100)}.{ext}"):
                    seen.append(url)
                    seen_set.add(url)
                    meta_note(sink, dest, {"source": "Wikimedia Commons", "item": f"https://commons.wikimedia.org/wiki/{quote(p.get('title', ''))}",
                                           "license": lic, "search": q})
                    took += 1
                    n += 1
    return n


def sitevideos(sink, st):
    """Internet Archive first, then Commons, each with its own share of the slice."""
    s = session()
    end = sink.slice_end
    n = 0
    sink.slice_end = time.time() + max(300, (min(end, sink.deadline) - time.time()) / 2)
    n += _ia(s, sink, st)
    sink.slice_end = time.time() + max(300, (min(end, sink.deadline) - time.time()))
    n += _commons(s, sink, st)
    sink.slice_end = end
    return n


SOURCES = {"sitevideos": sitevideos}
