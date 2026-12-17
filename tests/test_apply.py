from pfe_matcher import apply
from pfe_matcher.apply import apply_info, generate_mail, LLMError
from pfe_matcher.cv_parser import CVProfile
from pfe_matcher.schema import Subject


def subj(**kw):
    return Subject(company="ACME", title="Stage PFE", **kw).finalize()


def test_company_job_link_is_site():
    i = apply_info(subj(apply_contact="https://acme.com/jobs/pfe-42", source_url="https://pfebooks.com/x"))
    assert i["mode"] == "site" and i["url"] == "https://acme.com/jobs/pfe-42"


def test_form_detected_but_not_formulation():
    assert apply_info(subj(apply_contact="https://forms.gle/abc"))["mode"] == "formulaire"
    i = apply_info(subj(apply_contact="https://acme.com/stages/formulation-creme"))
    assert i["mode"] == "site"


def test_email_in_text_beats_aggregator_page():
    i = apply_info(subj(apply_contact="https://pfebooks.com/stages/x", source_url="https://pfebooks.com/stages/x",
                        description="Envoyez votre CV à PFE@Acme.tn avant le 1er mars."))
    assert i["mode"] == "email" and i["email"] == "pfe@acme.tn"


def test_bare_domain_and_no_contact():
    assert apply_info(subj(apply_contact="acme.com"))["url"] == "https://acme.com"
    i = apply_info(subj(source_url="https://pfebooks.com/stages/y", apply_contact="https://pfebooks.com/stages/y"))
    assert i["mode"] == "offre"
    assert apply_info(subj())["label"] == "Aucun contact indiqué dans l'offre"


def test_generate_mail_falls_back_and_keeps_recipient(monkeypatch):
    def fail(prompt):
        raise LLMError("quota")
    monkeypatch.setitem(apply.PROVIDERS, "gemini", (fail, lambda: "g"))
    monkeypatch.setitem(apply.PROVIDERS, "ollama", (lambda p: {"objet": "Candidature", "corps": "Bonjour"}, lambda: "o"))
    s = subj(description="Contact : rh@acme.tn")
    cv = CVProfile(name="cv", text="", sections={"entete": "Jean Dupont"}, skills=["Python"])
    m = generate_mail(s, cv, "gemini")
    assert m["to"] == "rh@acme.tn" and m["provider"] == "ollama" and m["fallback_reason"] == "quota"


def test_cover_letter_requested_vs_topic():
    from pfe_matcher.apply import needs_cover_letter
    assert needs_cover_letter(subj(description="Candidature : envoyez votre CV et une lettre de motivation à rh@acme.tn"))
    assert needs_cover_letter(subj(description="Envoyez votre CV (Nom_CV.pdf) et une lettre de motivation à hr@x.com"))
    assert needs_cover_letter(subj(requirements="Please send your resume and a cover letter."))
    # sujets qui portent sur les lettres de motivation : pas une exigence de candidature
    assert not needs_cover_letter(subj(description="Accompagner les candidats dans l'amélioration de leur CV et de leurs lettres de motivation."))
    assert not needs_cover_letter(subj(description="AI helps craft customized resumes and cover letters."))
    assert not needs_cover_letter(subj(description="Le sujet DARIJA-LM : petit modèle de langage."))


def test_notifications_linked_to_active_subject(monkeypatch):
    from api import main
    s = subj(description="x")
    monkeypatch.setattr(main.store, "subjects", lambda: [s])
    items = [{"company": "ACME", "title": "Stage PFE"},                            # ancien format
             {"company": "ACME", "title": "Stage PFE", "subject_id": "remplace"},  # sujet remplacé
             {"company": "Autre", "title": "Retiré", "subject_id": "vieux"}]
    main._link_subjects([{"batches": [{"items": items}]}])
    assert [(i["subject_id"], i["active"]) for i in items] == [(s.id, True), (s.id, True), ("vieux", False)]


def _profiles(tmp_path, monkeypatch):
    from pfe_matcher import config
    for n in ("cv_fr Jean Dupont.pdf", "cv_eng Jean Dupont.pdf"):
        (tmp_path / n).write_bytes(n.encode())
    monkeypatch.setattr(config, "RAW_CVS", tmp_path)


def test_two_languages_are_one_profile(tmp_path, monkeypatch):
    from pfe_matcher.notify import profile_cvs, profile_variants
    _profiles(tmp_path, monkeypatch)
    assert [p.name for p in profile_cvs()] == ["cv_fr Jean Dupont.pdf"]
    assert {k: v.name for k, v in profile_variants()[0].items()} == {
        "fr": "cv_fr Jean Dupont.pdf", "en": "cv_eng Jean Dupont.pdf"}


def test_cv_follows_mail_language_but_never_replaces_someone_elses(tmp_path, monkeypatch):
    from io import BytesIO
    from fastapi import UploadFile
    from api.main import _pick_cv
    _profiles(tmp_path, monkeypatch)
    assert _pick_cv(None, "en")[0] == "cv_eng Jean Dupont.pdf" and _pick_cv(None, "fr")[0] == "cv_fr Jean Dupont.pdf"
    mine = UploadFile(BytesIO(b"cv_fr Jean Dupont.pdf"), filename="copie.pdf")
    assert _pick_cv(mine, "en")[0] == "cv_eng Jean Dupont.pdf"
    assert _pick_cv(UploadFile(BytesIO(b"autre"), filename="autre.pdf"), "en") == ("autre.pdf", b"autre", False)


def test_mail_language_follows_offer(monkeypatch):
    prompts = []
    monkeypatch.setitem(apply.PROVIDERS, "gemini", (lambda p: prompts.append(p) or {"objet": "o", "corps": "c"}, lambda: "g"))
    cv = CVProfile(name="cv", text="", skills=["Java"])
    s = subj(skills=["Java", "Python"], description="We are looking for an intern to work on the design of a platform with the team.")
    assert generate_mail(s, cv, "gemini")["language"] == "en" and "Langue de l'e-mail : anglais" in prompts[-1]
    assert "ne mentionne PAS : Python." in prompts[-1]  # compétence demandée mais absente du CV
    assert generate_mail(s, cv, "gemini", "fr")["language"] == "fr" and "Langue de l'e-mail : français" in prompts[-1]


def test_mail_citing_skills_absent_from_cv_is_flagged(monkeypatch):
    monkeypatch.setitem(apply.PROVIDERS, "gemini", (lambda p: {"objet": "o", "corps": "I am proficient in Python and Java."}, lambda: "g"))
    s = subj(skills=["Java", "Python", "Docker"])
    assert generate_mail(s, CVProfile(name="cv", text="", skills=["Java"]), "gemini")["unsupported"] == [
        {"skill": "Python", "sentence": "I am proficient in Python and Java."}]


def test_unsupported_skills_ignores_company_and_project_description():
    from pfe_matcher.apply import unsupported_skills
    s = Subject(company="Nexor Robotics", title="LawyBot").finalize()
    miss = ["Juridique", "Robotique", "Python", "LangChain", "PostgreSQL"]
    found = lambda body: [u["skill"] for u in unsupported_skills(body, s, miss)]
    assert found("Je vous propose ma candidature pour la plateforme LawyBot chez Nexor Robotics à Sousse.\n\n"
                 "Ce projet d'assistance juridique intelligente retient toute mon attention, car il correspond "
                 "parfaitement à mon parcours et à mes compétences techniques.") == []
    assert found("Votre expertise en robotique m'intéresse.") == []
    assert found("Je maîtrise la robotique.") == ["Robotique"]
    assert found("De plus, mes compétences en Docker, Python et robotique sont solides.") == ["Python", "Robotique"]
    assert found("I also have experience with LangChain.") == ["LangChain"]
    assert found("I am interested in the use of PostgreSQL, skills I have previously demonstrated.") == ["PostgreSQL"]


def test_catalog_sorts_by_application_mode(monkeypatch):
    from api import main
    subs = [Subject(company="A", title="t", apply_contact="https://a.com/jobs/1").finalize(),
            Subject(company="B", title="t", apply_contact="rh@b.tn").finalize(),
            Subject(company="C", title="t").finalize()]
    monkeypatch.setattr(main.store, "subjects", lambda: list(subs))
    order = lambda sort: [i["company"] for i in main.list_subjects(sort=sort)["items"]]
    assert order("apply") == ["B", "A", "C"] and order("-apply") == ["C", "A", "B"]


def test_catalog_filters_several_companies(monkeypatch):
    from api import main
    subs = [Subject(company=c, title="t").finalize() for c in ("Deloitte", "Capgemini", "Sonomi")]
    monkeypatch.setattr(main.store, "subjects", lambda: list(subs))
    names = lambda c: [i["company"] for i in main.list_subjects(company=c)["items"]]
    assert names("deloitte") == ["Deloitte"] and names("Deloitte|Sonomi") == ["Deloitte", "Sonomi"] and len(names("")) == 3
