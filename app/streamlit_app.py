"""Interface de démonstration.  Lancer :  streamlit run app/streamlit_app.py"""
from __future__ import annotations

import json
from collections import Counter

import pandas as pd
import streamlit as st

from pfe_matcher import config
from pfe_matcher.cv_parser import parse_cv
from pfe_matcher.ingest import run_ingestion
from pfe_matcher.matching import recommend
from pfe_matcher.notify import CV_EXT
from pfe_matcher.store import Store

st.set_page_config(page_title="PFE Matcher", page_icon="🎓", layout="wide")
METHODS = {"hybrid": "Hybride (compétences + TF-IDF + embeddings)", "embedding": "Sentence Transformers",
           "tfidf": "TF-IDF + cosinus", "exact": "Correspondance exacte des compétences"}


@st.cache_resource
def get_store():
    return Store()


@st.cache_data(show_spinner=False)
def load_subjects(_v: int):
    return get_store().subjects()


if "v" not in st.session_state:
    st.session_state.v = 0
subjects = load_subjects(st.session_state.v)

with st.sidebar:
    st.title("🎓 PFE Matcher")
    st.caption(f"{len(subjects)} sujets actifs · {len({s.company for s in subjects})} entreprises")
    method = st.radio("Méthode de matching", list(METHODS), format_func=METHODS.get)
    top_k = st.slider("Nombre de sujets", 5, 50, 15)
    campaigns = sorted({s.campaign for s in subjects if s.campaign}, reverse=True)
    chosen = st.multiselect("Campagne PFE", campaigns, default=campaigns[:1])
    if chosen:
        subjects = [s for s in subjects if s.campaign in chosen]
    st.caption(f"{len(subjects)} sujets retenus pour le matching")
    if st.button("🔄 Relancer la collecte"):
        with st.spinner("Analyse des sources..."):
            r = run_ingestion(get_store())
        st.session_state.v += 1
        st.success(f"{r['total']} sujets · {len(r['new'])} nouveaux · {r['duplicates_removed']} doublons")
        st.rerun()

tab_reco, tab_cat, tab_new, tab_eval = st.tabs(["Recommandations", "Catalogue", "Nouveautés", "Évaluation"])

with tab_reco:
    st.header("Recommandations pour un CV")
    c1, c2 = st.columns([2, 1])
    upload = c1.file_uploader("Importer un CV (PDF, DOCX ou TXT)", type=["pdf", "docx", "txt"])
    examples = sorted(p for p in config.RAW_CVS.rglob("*") if p.suffix.lower() in CV_EXT)
    choice = c2.selectbox("…ou choisir un CV du dossier data/raw/cvs", ["—"] + [p.name for p in examples])
    cv = None
    if upload:
        cv = parse_cv(data=upload.getvalue(), filename=upload.name)
    elif choice != "—":
        cv = parse_cv(next(p for p in examples if p.name == choice))

    if cv:
        with st.expander(f"Profil extrait : {len(cv.skills)} compétences", expanded=False):
            st.write("**Compétences :** " + ", ".join(cv.skills))
            st.write("**Mises en pratique (projets/expériences) :** " + ", ".join(cv.demonstrated_skills))
            st.json({k: v[:500] for k, v in cv.sections.items()}, expanded=False)
        with st.spinner("Calcul des correspondances..."):
            results = recommend(cv, subjects, method=method, top_k=top_k)
        for r in results:
            s, e = r["subject"], r["explanation"]
            with st.container(border=True):
                a, b = st.columns([5, 1])
                a.markdown(f"**#{r['rank']} · {s['title']}**  \n{s['company']}"
                           + (f" · {s['location']}" if s.get("location") else "")
                           + (f" · {s['duration']}" if s.get("duration") else "")
                           + (f" · {s['domain']}" if s.get("domain") else ""))
                b.metric("Score", f"{r['score']:.2f}")
                st.caption(e["summary"])
                if e["matched_skills"]:
                    st.markdown("✅ " + " ".join(f"`{k}`" for k in e["matched_skills"]))
                if e["missing_skills"]:
                    st.markdown("➕ À acquérir : " + " ".join(f"`{k}`" for k in e["missing_skills"]))
                with st.expander("Détails"):
                    if r.get("components"):
                        st.write({k: round(v, 3) for k, v in r["components"].items()})
                    if e.get("cv_evidence"):
                        st.write(f"Passage du CV le plus proche (sim. {e['cv_evidence']['similarity']}) : "
                                 f"_{e['cv_evidence']['passage']}_")
                    st.write(s["description"] or "_(pas de description : sujet extrait par OCR)_")
                    if s.get("requirements"):
                        st.write("**Exigences :** " + s["requirements"])
                    where = s.get("source_url") or s["source_file"]
                    page = f" p.{s['page']}" if s.get("page") else ""
                    st.caption(f"Source : {where}{page} · campagne {s.get('campaign') or '—'} · "
                               f"contact : {s['apply_contact'] or '—'}")
    else:
        st.info("Importez un CV pour obtenir un classement des sujets.")

with tab_cat:
    st.header("Catalogue des sujets")
    companies = sorted({s.company for s in subjects})
    sel = st.multiselect("Entreprises", companies, default=companies)
    all_sk = Counter(k for s in subjects for k in s.skills)
    sk = st.multiselect("Compétences requises", [k for k, _ in all_sk.most_common()])
    q = st.text_input("Recherche texte")
    rows = [s for s in subjects if s.company in sel and set(sk) <= set(s.skills)
            and (not q or q.lower() in s.full_text().lower())]
    st.dataframe(pd.DataFrame([{"Entreprise": s.company, "Titre": s.title, "Durée": s.duration,
                                "Compétences": ", ".join(s.skills), "Source": f"{s.source_file} p.{s.page}"}
                               for s in rows]), width="stretch", hide_index=True)
    st.bar_chart(pd.Series(dict(all_sk.most_common(20))), horizontal=True)

with tab_new:
    st.header("Collectes & nouveautés")
    runs = get_store().runs()
    if runs:
        st.dataframe(pd.DataFrame(runs).drop(columns=["new_ids"]), hide_index=True, width="stretch")
        last_new = [i for r in runs[:1] for i in json.loads(r["new_ids"])]
        st.subheader(f"Nouveaux sujets de la dernière collecte : {len(last_new)}")
        by_id = {s.id: s for s in subjects}
        for i in last_new[:50]:
            if i in by_id:
                st.write(f"- **{by_id[i].title}** — {by_id[i].company}")
    notifs = sorted(config.NOTIFICATIONS.glob("*.json"), reverse=True)
    if notifs:
        st.subheader("Dernière notification")
        st.json(json.loads(notifs[0].read_text(encoding="utf-8")), expanded=False)

with tab_eval:
    st.header("Évaluation")
    rep = config.RESULTS / "report.md"
    if rep.exists():
        st.markdown(rep.read_text(encoding="utf-8"))
    else:
        st.info("Lancer `python -m pfe_matcher evaluate` après avoir annoté data/annotations/.")
