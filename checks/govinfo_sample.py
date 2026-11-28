"""Independent completeness check: compare the mirror's document numbers for a sample of days with GPO's own
issue file on govinfo.gov (https://www.govinfo.gov/content/pkg/FR-YYYY-MM-DD/xml/FR-YYYY-MM-DD.xml), a
different publisher's system than FederalRegister.gov. Shares no code with fr_mirror. No key needed.

Each document in the GPO file ends with an <FRDOC>[FR Doc. NUMBER Filed ...]</FRDOC> element; only those are
counted (a plain "FR Doc. NUMBER" also appears inside corrections, citing the earlier document).

    python checks/govinfo_sample.py 2026-11-02 2026-11-20 ...

Prints, per day: rows in the mirror, documents in the GPO issue, and the numbers found in only one of them.
"""
import io
import json
import re
import sys
import urllib.request

import pyarrow.parquet as pq

REPO = "abigailhaddad/federal-register"
FRDOC = re.compile(r"<FRDOC>\s*\[FR Doc\.\s*([0-9A-Z]+(?:-[0-9]+)+)")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "federal-register-mirror-check"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def gpo(day):
    x = fetch(f"https://www.govinfo.gov/content/pkg/FR-{day}/xml/FR-{day}.xml").decode("utf-8", errors="replace")
    return set(FRDOC.findall(x))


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
        g, h = gpo(day), mirror(day)
        row = {"date": day, "mirror": len(h), "gpo": len(g), "only_gpo": sorted(g - h), "only_mirror": sorted(h - g)}
        out.append(row)
        print(json.dumps(row))
    print(json.dumps({"days": len(out), "all_match": all(not r["only_gpo"] and not r["only_mirror"] for r in out)}))
