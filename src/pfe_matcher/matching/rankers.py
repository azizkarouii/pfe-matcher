"""Approches de matching CV <-> sujets.

1. ExactSkillRanker  : référence — recouvrement exact des compétences (taxonomie).
2. TfidfRanker       : TF-IDF (mots + bigrammes) et similarité cosinus.
3. EmbeddingRanker   : Sentence Transformers multilingue, appariement par passages.
4. HybridRanker      : combinaison pondérée des trois scores normalisés, réduite si le titre
                       du sujet annonce un autre métier que celui du CV (cf. profession.py).

Chaque ranker expose `fit(subjects)` puis `score(cv) -> np.ndarray` (un score
par sujet, dans l'ordre de `subjects`)."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .. import config
from ..cv_parser import CVProfile, cv_chunks
from ..schema import Subject
from ..skills import get_extractor
from ..text_utils import FR_STOPWORDS, normalize
from .profession import factors

EN_STOPWORDS = set("""a an and are as at be by for from has have in into is it its of on or that the their this
to with will you your we our using use based able experience knowledge strong skills project projects internship
intern interns months develop development""".split())

# Les langues et soft skills comptent peu pour discriminer des sujets techniques.
LOW_WEIGHT_CATEGORIES = {"Langues": 0.25, "Soft skills": 0.25, "Bureautique": 0.5}


def skill_weight(name: str) -> float:
    return LOW_WEIGHT_CATEGORIES.get(get_extractor().category(name), 1.0)


class Ranker:
    name = "base"

    def fit(self, subjects: list[Subject]) -> "Ranker":
        self.subjects = subjects
        return self

    def score(self, cv: CVProfile) -> np.ndarray:  # pragma: no cover
        raise NotImplementedError


class ExactSkillRanker(Ranker):
    """score = part (pondérée) des compétences du sujet présentes dans le CV."""
    name = "exact"

    def score(self, cv):
        cv_sk = set(cv.skills)
        out = np.zeros(len(self.subjects))
        for i, s in enumerate(self.subjects):
            req = set(s.skills)
            if not req:
                continue
            total = sum(skill_weight(k) for k in req)
            out[i] = sum(skill_weight(k) for k in req & cv_sk) / total
            # léger bonus de volume pour départager 1/1 et 6/8
            out[i] = 0.85 * out[i] + 0.15 * min(len(req & cv_sk), 6) / 6
        return out


def _tfidf_preprocess(text: str) -> str:
    t = normalize(text)
    return re.sub(r"[^a-z0-9+#./ ]", " ", t)


class TfidfRanker(Ranker):
    name = "tfidf"

    def fit(self, subjects):
        super().fit(subjects)
        self.vec = TfidfVectorizer(preprocessor=_tfidf_preprocess, ngram_range=(1, 2), sublinear_tf=True,
                                   stop_words=sorted(FR_STOPWORDS | EN_STOPWORDS), min_df=1,
                                   token_pattern=r"(?u)\b[\w+#.]{2,}\b")
        self.matrix = self.vec.fit_transform([s.full_text() for s in subjects])
        return self

    def score(self, cv):
        q = self.vec.transform([cv.text])
        return cosine_similarity(q, self.matrix).ravel()


def subject_chunks(s: Subject, max_words: int = 60) -> list[str]:
    """Titre + passages de la description/exigences (le titre seul si c'est tout ce qu'on a)."""
    chunks = [s.title + (f" ({s.domain})" if s.domain else "")]
    body = "\n".join(x for x in (s.description, s.tasks if s.tasks != s.description else "",
                                 s.requirements, s.profile) if x)
    buf: list[str] = []
    for sent in re.split(r"\n|(?<=[.;:])\s", body):
        w = sent.split()
        if not w:
            continue
        if buf and sum(len(b.split()) for b in buf) + len(w) > max_words:
            chunks.append(" ".join(buf))
            buf = []
        buf.append(sent.strip())
    if buf:
        chunks.append(" ".join(buf))
    if s.skills:
        chunks.append("Compétences : " + ", ".join(s.skills))
    return [c for c in chunks if c.strip()]


_MODEL = None


def get_model():
    global _MODEL
    if _MODEL is None:
        from sentence_transformers import SentenceTransformer
        _MODEL = SentenceTransformer(config.EMBEDDING_MODEL)
    return _MODEL


def embed(texts: list[str]) -> np.ndarray:
    return get_model().encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)


class EmbeddingRanker(Ranker):
    """Pour chaque passage du sujet, on prend le passage du CV le plus proche ;
    le score est la moyenne de ces maxima (le titre compte double).
    → mesure « à quel point le CV couvre le sujet », robuste FR/EN."""
    name = "embedding"
    cache_dir = config.PROCESSED / "emb_cache"

    def fit(self, subjects):
        super().fit(subjects)
        self.cache_dir.mkdir(exist_ok=True)
        self.subject_embs = [self._subject_emb(s) for s in subjects]
        return self

    def _subject_emb(self, s: Subject) -> np.ndarray:
        chunks = subject_chunks(s)
        key = hashlib.sha1((config.EMBEDDING_MODEL + "||".join(chunks)).encode(), usedforsecurity=False).hexdigest()[:20]
        f = self.cache_dir / f"{key}.npy"
        if f.exists():
            return np.load(f)
        e = embed(chunks)
        np.save(f, e)
        return e

    def score(self, cv):
        self.cv_chunks = cv_chunks(cv)
        cv_emb = embed(self.cv_chunks)
        out = np.zeros(len(self.subjects))
        self.evidence: list[tuple[int, float]] = []
        for i, se in enumerate(self.subject_embs):
            sims = se @ cv_emb.T                     # (passages sujet) x (passages CV)
            best = sims.max(axis=1)
            w = np.ones(len(best))
            w[0] = 2.0                               # titre
            out[i] = float((best * w).sum() / w.sum())
            j = np.unravel_index(sims.argmax(), sims.shape)[1]
            self.evidence.append((int(j), float(sims.max())))
        return out


def minmax(x: np.ndarray) -> np.ndarray:
    lo, hi = float(np.min(x)), float(np.max(x))
    return np.zeros_like(x) if hi - lo < 1e-9 else (x - lo) / (hi - lo)


class HybridRanker(Ranker):
    name = "hybrid"

    def __init__(self, weights: dict[str, float] | None = None):
        self.weights = weights or {"exact": 0.4, "tfidf": 0.15, "embedding": 0.45}
        self.parts = {"exact": ExactSkillRanker(), "tfidf": TfidfRanker(), "embedding": EmbeddingRanker()}

    def fit(self, subjects):
        super().fit(subjects)
        for name, r in self.parts.items():
            if self.weights.get(name, 0) > 0:
                r.fit(subjects)
        return self

    def component_scores(self, cv) -> dict[str, np.ndarray]:
        return {n: r.score(cv) for n, r in self.parts.items() if self.weights.get(n, 0) > 0}

    def combine(self, comps: dict[str, np.ndarray]) -> np.ndarray:
        total = sum(self.weights[n] for n in comps)
        return sum(self.weights[n] * minmax(v) for n, v in comps.items()) / total

    def score(self, cv):
        self.last_components = self.component_scores(cv)
        return self.combine(self.last_components) * np.array(factors(cv, self.subjects))


RANKERS = {"exact": ExactSkillRanker, "tfidf": TfidfRanker, "embedding": EmbeddingRanker,
           "hybrid": HybridRanker}


def make_ranker(name: str, **kw) -> Ranker:
    return RANKERS[name](**kw)
