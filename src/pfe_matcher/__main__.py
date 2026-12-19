"""Interface en ligne de commande.

    python -m pfe_matcher ingest [--force]        # parse les books + web -> base
    python -m pfe_matcher recommend CV [-m hybrid] [-k 10]
    python -m pfe_matcher annotate [--depth 15]   # fichiers d'annotation
    python -m pfe_matcher evaluate                # métriques -> results/
    python -m pfe_matcher collect                 # collecte web autorisée
    python -m pfe_matcher watch [--every-hours 24] [--once]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def cmd_ingest(a):
    from .ingest import run_ingestion
    r = run_ingestion(force=a.force)
    for f in r["files"]:
        print(f"  {f['file']:<40} parser={f['parser']:<11} sujets={f['subjects']}")
    print(f"Total unique : {r['total']} | doublons supprimés : {r['duplicates_removed']} | "
          f"nouveaux : {len(r['new'])} | modifiés : {len(r['updated'])} | retirés : {r['deactivated']}")


def cmd_recommend(a):
    from .cv_parser import parse_cv
    from .matching import recommend
    from .store import Store
    cv = parse_cv(Path(a.cv))
    print(f"CV « {cv.name} » : {len(cv.skills)} compétences — {', '.join(cv.skills)}\n")
    subjects = [s for s in Store().subjects() if not a.campaign or s.campaign == a.campaign]
    print(f"{len(subjects)} sujets (campagne : {a.campaign or 'toutes'})")
    for r in recommend(cv, subjects, method=a.method, top_k=a.k):
        s, e = r["subject"], r["explanation"]
        print(f"#{r['rank']:>2}  {r['score']:.3f}  {s['title'][:90]}  [{s['company']}]")
        print(f"       {e['summary']}")


def cmd_annotate(a):
    from .cv_parser import parse_cv
    from .evaluation.annotation import build_extraction_template, build_relevance_pool
    from .matching import make_ranker
    from .notify import CV_EXT
    from .store import Store
    from . import config
    subjects = Store().subjects()
    print("Gabarit extraction :", build_extraction_template(subjects))
    cvs = [p for p in config.RAW_CVS.rglob("*") if p.suffix.lower() in CV_EXT]
    rankers = {m: make_ranker(m).fit(subjects) for m in ("exact", "tfidf", "embedding")}
    for p in cvs:
        print("Pool pertinence  :", build_relevance_pool(parse_cv(p), subjects, depth=a.depth, rankers=rankers))


def cmd_evaluate(a):
    from .evaluation.evaluate import evaluate_extraction, evaluate_ranking, write_report
    from .evaluation.fields import evaluate_fields
    from .evaluation.skills_nlp import compare
    from .skill_nlp import gliner_available
    from .store import Store
    subjects = Store().subjects()
    df, info = evaluate_ranking(subjects)
    methods = ("dict", "dict+emb") + (("dict+gliner", "dict+gliner+emb") if gliner_available() else ())
    from .evaluation.dedup_eval import evaluate_dedup
    path = write_report(df, info, evaluate_extraction(subjects), evaluate_fields(subjects),
                        compare(subjects, methods=methods), evaluate_dedup())
    print(path.read_text(encoding="utf-8"))


def cmd_agreement(a):
    from .evaluation.agreement import agreement, make_validation_sample
    r = agreement()
    if r is None:
        print("Échantillon de validation :", make_validation_sample(a.n))
        print("Remplir la colonne relevance_humain (0/1/2), puis relancer cette commande.")
    else:
        print(f"{r['n']} jugements comparés · accord brut {r['accord_brut']:.2f} · "
              f"kappa pondéré {r['kappa_pondere']:.2f} · kappa simple {r['kappa_simple']:.2f}")


def cmd_collect(a):
    from .collect.web import collect_all
    for r in collect_all(only=a.only):
        req = f"[{r['requests']} req.]" if "requests" in r else ""
        print(f"  {r['source']:<28} {r['type']:<19} {req:<10} {r['status']}")


def cmd_watch(a):
    from .collect.web import collect_all
    from .ingest import run_ingestion
    from .notify import compute_notifications, send
    from .store import Store
    while True:
        collect_all()
        r = run_ingestion(collected=True)
        store = Store()
        run_id, new_ids = store.pending_runs()
        path = send(compute_notifications(store, new_ids, top_n=a.top))
        store.mark_run_notified(run_id)
        print(f"[watch] {len(r['new'])} nouveau(x) sujet(s) ; notifications : {path or 'aucune'}")
        if a.once:
            break
        time.sleep(a.every_hours * 3600)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for noisy in ("httpx", "huggingface_hub", "sentence_transformers", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="pfe_matcher")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ingest"); s.add_argument("--force", action="store_true"); s.set_defaults(f=cmd_ingest)
    s = sub.add_parser("recommend"); s.add_argument("cv"); s.add_argument("-m", "--method", default="hybrid",
        choices=["exact", "tfidf", "embedding", "hybrid"]); s.add_argument("-k", type=int, default=10)
    s.add_argument("--campaign", default="2026-2027", help="campagne PFE ('' = toutes)")
    s.set_defaults(f=cmd_recommend)
    s = sub.add_parser("annotate"); s.add_argument("--depth", type=int, default=15); s.set_defaults(f=cmd_annotate)
    s = sub.add_parser("evaluate"); s.set_defaults(f=cmd_evaluate)
    s = sub.add_parser("agreement"); s.add_argument("-n", type=int, default=40); s.set_defaults(f=cmd_agreement)
    s = sub.add_parser("collect"); s.add_argument("--only", nargs="*"); s.set_defaults(f=cmd_collect)
    s = sub.add_parser("watch"); s.add_argument("--every-hours", type=float, default=24)
    s.add_argument("--once", action="store_true"); s.add_argument("--top", type=int, default=20)
    s.set_defaults(f=cmd_watch)
    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
