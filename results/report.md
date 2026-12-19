# Résultats expérimentaux

## Classement (7 CV, 852 jugements)

P@K, R@K, MAP : pertinent = note ≥ 1. P2@K, MAP2 : pertinent = note 2 (strict). nDCG gradué. Les sujets non annotés comptent comme non pertinents (voir judged@K).

| method                     |   P@5 |   R@5 |   nDCG@5 |   P2@5 |   judged@5 |   P@10 |   R@10 |   nDCG@10 |   P2@10 |   judged@10 |   MAP |   MAP2 |
|:---------------------------|------:|------:|---------:|-------:|-----------:|-------:|-------:|----------:|--------:|------------:|------:|-------:|
| exact                      | 0.943 | 0.055 |    0.915 |  0.914 |          1 |  0.886 |  0.101 |     0.862 |   0.829 |           1 | 0.35  |  0.341 |
| tfidf                      | 1     | 0.059 |    0.921 |  0.857 |          1 |  1     |  0.118 |     0.935 |   0.9   |           1 | 0.452 |  0.449 |
| embedding                  | 0.943 | 0.056 |    0.866 |  0.771 |          1 |  0.943 |  0.112 |     0.831 |   0.729 |           1 | 0.404 |  0.377 |
| hybrid (poids défaut)      | 1     | 0.059 |    1     |  1     |          1 |  1     |  0.118 |     0.994 |   0.986 |           1 | 0.624 |  0.665 |
| hybrid (poids appris, LOO) | 1     | 0.059 |    0.984 |  0.971 |          1 |  1     |  0.118 |     0.99  |   0.986 |           1 | 0.621 |  0.65  |

### Lots de 300 sujets (nouveautés simulées d'une collecte)

| method                     |   nDCG@10 |   P@10 |   P2@10 |   judged@10 |
|:---------------------------|----------:|-------:|--------:|------------:|
| hybrid (sans règle métier) |     0.854 |  0.907 |   0.657 |           1 |
| hybrid (poids défaut)      |     0.872 |  0.929 |   0.671 |           1 |

Poids hybrides appris sur tous les CV : `{'exact': 0.3, 'tfidf': 0.1, 'embedding': 0.6}`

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

## Dédoublonnage (97 paires annotées)

Précision = part des paires fusionnées qui sont réellement le même sujet (échantillon stratifié par règle, tiré avant la correction de la règle « titre+description »).

| Règle | Paires jugées | Précision | Fusions dans le corpus |
|---|---|---|---|
| sémantique (agrégateur écarté) | 15 | 1.00 | 86 |
| sémantique (titre défectueux remplacé) | 15 | 0.93 | 24 |
| titre (agrégateur) | 15 | 1.00 | 653 |
| titre+contenu (sources différentes) | 1 | 1.00 | 1 |
| titre+description | 11 | 0.36 | 11 |

Précision globale (échantillon) : 0.86. Paires juste sous le seuil sémantique : 18% de doublons manqués sur 40 jugées.
Rappel estimé (borne haute : les doublons manqués hors de cette bande ne sont pas comptés) : 0.98.