# Résultats expérimentaux

## Classement (5 CV, 422 jugements)

P@K, R@K, MAP : pertinent = note ≥ 1. P2@K, MAP2 : pertinent = note 2 (strict). nDCG gradué. Les sujets non annotés comptent comme non pertinents (voir judged@K).

| method                     |   P@5 |   R@5 |   nDCG@5 |   P2@5 |   judged@5 |   P@10 |   R@10 |   nDCG@10 |   P2@10 |   judged@10 |   MAP |   MAP2 |
|:---------------------------|------:|------:|---------:|-------:|-----------:|-------:|-------:|----------:|--------:|------------:|------:|-------:|
| exact                      |  1    | 0.089 |    0.858 |   0.76 |          1 |   0.9  |  0.156 |     0.8   |    0.7  |           1 | 0.501 |  0.453 |
| tfidf                      |  1    | 0.089 |    0.915 |   0.88 |          1 |   0.98 |  0.173 |     0.885 |    0.82 |           1 | 0.61  |  0.585 |
| embedding                  |  0.88 | 0.078 |    0.731 |   0.64 |          1 |   0.88 |  0.155 |     0.73  |    0.64 |           1 | 0.503 |  0.428 |
| hybrid (poids défaut)      |  1    | 0.089 |    0.926 |   0.92 |          1 |   1    |  0.178 |     0.934 |    0.92 |           1 | 0.66  |  0.659 |
| hybrid (poids appris, LOO) |  1    | 0.089 |    0.907 |   0.88 |          1 |   1    |  0.178 |     0.931 |    0.92 |           1 | 0.706 |  0.674 |

Poids hybrides appris sur tous les CV : `{'exact': 0.2, 'tfidf': 0.3, 'embedding': 0.5}`

## Extraction de compétences (40 sujets annotés)

- **sans compétences implicites** — micro P/R/F1 = 0.911 / 0.881 / 0.895 ; macro F1 = 0.893
- **avec compétences implicites** — micro P/R/F1 = 0.861 / 0.889 / 0.874 ; macro F1 = 0.881

## Compétences : dictionnaire seul vs dictionnaire + NLP (40 sujets)

P/R/F1 micro sur les compétences de la taxonomie (sans compétences implicites) ; « hors taxonomie » = termes techniques trouvés en plus, non mesurables par la référence.

| Méthode | Précision | Rappel | F1 | Hors taxonomie (occurrences) | Précision hors taxo. | Couverture hors taxo. |
|---|---|---|---|---|---|---|
| dict | 0.911 | 0.881 | 0.895 | 0 |  |  |
| dict+emb | 0.895 | 0.881 | 0.888 | 25 | 0.75 | 0.69 |
| dict+gliner | 0.911 | 0.881 | 0.895 | 25 | 0.88 | 0.85 |
| dict+gliner+emb | 0.895 | 0.881 | 0.888 | 35 | 0.77 | 1.00 |

Sensibilité au seuil de liaison τ (dict+emb) :

| τ | Précision | Rappel | F1 |
|---|---|---|---|
| 0.70 | 0.881 | 0.885 | 0.883 |
| 0.75 | 0.888 | 0.881 | 0.884 |
| 0.80 | 0.895 | 0.881 | 0.888 |
| 0.85 | 0.899 | 0.881 | 0.890 |
| 0.90 | 0.907 | 0.881 | 0.894 |

## Extraction des champs (40 sujets, référence = texte brut des pages)

| Champ | Précision | Rappel | F1 | VP | FP | FN |
|---|---|---|---|---|---|---|
| titre | 0.974 | 0.974 | 0.974 | 38 | 1 | 1 |
| entreprise | 1.000 | 0.975 | 0.987 | 39 | 0 | 1 |
| durée | 1.000 | 0.963 | 0.981 | 26 | 0 | 1 |
| localisation | 0.880 | 0.846 | 0.863 | 22 | 3 | 4 |