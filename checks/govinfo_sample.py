"""Independent completeness check: compare the mirror's document numbers for a sample of days with GPO's own
list of that day's Federal Register granules on govinfo.gov (a different publisher's system than
FederalRegister.gov). Shares no code with fr_mirror.

    python checks/govinfo_sample.py 2026-11-02 2026-11-20 ...   (GOVINFO_API_KEY optional; DEMO_KEY otherwise)

Prints, per day: rows in the mirror, granules on govinfo, and the document numbers in only one of them.
"""
import io
import json
import os
import sys
import urllib.parse
import urllib.request

import pyarrow.parquet as pq

KEY = os.environ.get("GOVINFO_API_KEY", "DEMO_KEY")
REPO = "abigailhaddad/federal-register"


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "fr-mirror-check"}), timeout=60) as r:
        return r.read()


def govinfo(day):
    nums, mark = set(), "*"
    while mark:
        q = urllib.parse.urlencode({"pageSize": 1000, "offsetMark": mark, "api_key": KEY})
        d = json.loads(fetch(f"https://api.govinfo.gov/packages/FR-{day}/granules?{q}"))
        nums |= {g["granuleId"] for g in d.get("granules", [])}
        nxt = d.get("nextPage")
        mark = urllib.parse.parse_qs(urllib.parse.urlparse(nxt).query).get("offsetMark", [None])[0] if nxt else None
    return nums


_cache = {}


def mirror(day):
    y, m = day[:4], day[5:7]
    if (y, m) not in _cache:
        url = f"https://huggingface.co/datasets/{REPO}/resolve/main/data/year={y}/{y}-{m}.parquet"
        t = pq.read_table(io.BytesIO(fetch(url)), columns=["document_number", "publication_date"])
        _cache[(y, m)] = t.to_pylist()
    return {r["document_number"] for r in _cache[(y, m)] if str(r["publication_date"]) == day}


if __name__ == "__main__":
    out = []
    for day in sys.argv[1:]:
        g, h = govinfo(day), mirror(day)
        row = {"date": day, "mirror": len(h), "govinfo": len(g), "only_govinfo": sorted(g - h), "only_mirror": sorted(h - g)}
        out.append(row)
        print(json.dumps(row))
    print(json.dumps({"days": len(out), "all_match": all(not r["only_govinfo"] and not r["only_mirror"] for r in out)}))
