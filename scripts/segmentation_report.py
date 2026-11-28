"""Contrôle de la segmentation des books téléchargés : nombre de sujets extraits
vs nombre de stages annoncé par la source (quand il est connu), + titres."""
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
from pfe_matcher import config
from pfe_matcher.parsers import parse_book

only = sys.argv[1:]
rows = []
for pdf in sorted((config.RAW_BOOKS / "web").rglob("*.pdf")):
    if only and not any(o.lower() in pdf.name.lower() for o in only):
        continue
    meta = json.loads(pdf.with_suffix(".meta.json").read_text(encoding="utf-8"))
    t = time.time()
    parser, subs = parse_book(pdf)
    exp = meta.get("n_internships", "?")
    rows.append((meta.get("company", pdf.stem), parser, len(subs), exp))
    print(f"\n### {meta.get('company', pdf.stem)} — parser={parser} extraits={len(subs)} annoncés={exp} ({time.time()-t:.0f}s)")
    for s in subs[:6]:
        print(f"   p{s.page:<3} {s.title[:95]}  | desc={len(s.description)}")
print("\n\nRÉCAP")
for r in rows:
    print(f"  {r[0][:26]:<26} {r[1]:<10} extraits={r[2]:>3}  annoncés={r[3]}")
