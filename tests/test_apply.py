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
