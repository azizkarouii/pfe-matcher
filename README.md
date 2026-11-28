# PFE Matcher — détection et recommandation de sujets de PFE

Projet NLP · Mohamed Aziz Karoui · École Polytechnique de Sousse · 2026–2027

Le système collecte des sujets de PFE (PFE books PDF, sites carrières, catalogues web autorisés),
en extrait les informations structurées, analyse un CV, puis **classe les sujets par pertinence
avec un score explicable** : compétences communes, compétences manquantes, compétences proches et
passage du CV le plus proche. Il compare quatre approches de matching (correspondance exacte,
TF-IDF, Sentence Transformers et hybride) et quatre méthodes d'extraction de compétences
(dictionnaire seul, ou dictionnaire + NLP).

## Installation

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements.txt -e .
cd front; npm install
```
- **OCR** : Tesseract (`C:\Program Files\Tesseract-OCR`, ou la variable `TESSERACT_CMD`). Le
  modèle français est fourni dans `data/tessdata/`.
- **Embeddings** : `paraphrase-multilingual-MiniLM-L12-v2` (environ 470 Mo), téléchargé à la
  première utilisation.
- **GLiNER** (reconnaissance d'entités zero-shot, environ 1,1 Go), optionnel : placer les poids
  dans `data/models/gliner_multi-v2.1/`. Le téléchargement se fait avec curl, car il est plus
  fiable que la bibliothèque Hugging Face sur ce réseau :
  ```powershell
  curl -L -o data/models/gliner_multi-v2.1/pytorch_model.bin https://huggingface.co/urchade/gliner_multi-v2.1/resolve/main/pytorch_model.bin
  curl -L -o data/models/gliner_multi-v2.1/gliner_config.json https://huggingface.co/urchade/gliner_multi-v2.1/resolve/main/gliner_config.json
  ```
  Sans ces poids, le système utilise automatiquement la méthode « dictionnaire + embeddings ».

## Utilisation

**Interface web (Angular)** : deux terminaux depuis la racine du projet.
```powershell
.venv\Scripts\python -m api                               # 1. API (docs : http://127.0.0.1:8000/docs)
cd front; npm start                                       # 2. front : http://localhost:4200
```
Le front (`front/`, Angular 20, Angular Material, CSS) appelle l'API via `/api`, grâce au proxy
de dev `front/proxy.conf.json`. Il propose 5 pages :
- **Recommandations** : dépôt du CV, choix de la méthode et de la campagne, profil extrait
  (compétences, technologies hors taxonomie, parcours structuré), cartes de sujets avec
  explications et pastille « Nouveau » pour les sujets apparus depuis la dernière visite ;
- **Catalogue** : recherche, filtres (campagne, entreprise, compétence, type de source), détail ;
- **Notifications** : nouveaux sujets pertinents pour les CVs suivis, avec une pastille de compteur
  dans le menu et l'état de la configuration e-mail ;
- **Sources & collecte** : sources surveillées, nature (statique ou périodique), historique ;
- **Évaluation** : comparaison chiffrée des méthodes de matching.

`python -m api` lance uvicorn sur la boucle asyncio « Selector » : sous Windows, la boucle
« Proactor » utilisée par défaut peut cesser d'accepter les connexions après une déconnexion
brutale d'un client (WinError 64). Les routes de calcul (analyse de CV, recommandation) sont
synchrones et exécutées dans un pool de threads, ce qui laisse le serveur réactif pendant un
calcul. Le front propose aussi un export CSV des recommandations (compatible Excel).

L'ancienne interface Streamlit (`app/streamlit_app.py`) reste disponible, mais le front Angular
la remplace.

**Ligne de commande** :
```powershell
.venv\Scripts\python -m pfe_matcher collect               # collecte web incrémentale (sources.json)
.venv\Scripts\python -m pfe_matcher ingest [--force]      # books + web -> base SQLite + CSV/JSONL
.venv\Scripts\python -m pfe_matcher recommend data\raw\cvs\MonCV.pdf -k 10 --campaign 2026-2027
.venv\Scripts\python -m pfe_matcher annotate              # pools d'annotation (conserve l'existant)
.venv\Scripts\python -m pfe_matcher evaluate              # toutes les métriques -> results/report.md
.venv\Scripts\python -m pfe_matcher watch --once          # collecte + ingestion + notifications
.venv\Scripts\python scripts\segmentation_report.py       # sujets extraits vs annoncés, par book
.venv\Scripts\python -m pytest                            # 36 tests
```

**Tâche planifiée** : `PFE-Matcher-Watch` exécute la collecte, l'ingestion et les notifications
**le lundi et le jeudi à 8 h**, sans fenêtre (`pythonw` et `scripts\watch_task.py`, journal dans
`data/notifications/watch.log`). Si le PC est éteint à 8 h, elle s'exécute au démarrage suivant.
Elle est aussi autorisée sur batterie, empêche la mise en veille pendant la collecte (quelques
minutes), attend jusqu'à 5 min que la connexion Internet soit disponible, et se relance jusqu'à
3 fois (toutes les 30 min) en cas d'échec. Ces réglages viennent d'un incident du 16/11 : la
collecte, lancée au démarrage du PC avant la connexion Wi-Fi, avait été interrompue par la mise
en veille.
Elle se crée avec `powershell -ExecutionPolicy Bypass -File scripts\schedule_windows.ps1` et se
supprime avec `Unregister-ScheduledTask -TaskName PFE-Matcher-Watch -Confirm:$false`. Le serveur
uvicorn n'a pas besoin d'être lancé pour la collecte.

**Notifications par e-mail** (optionnel) : créer `data/notify_config.json` (fichier non versionné)
```json
{"smtp_host": "smtp.gmail.com", "smtp_port": 587, "smtp_user": "moi@gmail.com",
 "smtp_password": "mot-de-passe-d-application", "to": "moi@gmail.com"}
```
ou définir les variables `PFE_SMTP_HOST`, `PFE_SMTP_PORT`, `PFE_SMTP_USER`, `PFE_SMTP_PASSWORD`
et `PFE_NOTIFY_TO`. Les CVs suivis sont ceux placés directement dans `data/raw/cvs/`.

### Ajouter un PFE book à la main

Déposer le PDF dans `data/raw/pfebooks/`, puis cliquer sur « Mettre à jour les sujets »
(page Sources & collecte) ou lancer `python -m pfe_matcher ingest`. Un fichier
`<book>.meta.json` facultatif, à côté du PDF, complète ce que le book n'indique pas :

```json
{"company": "Nexa", "campaign": "2026-2027", "location": "Tunis", "website": "https://nexa.com.tn",
 "exclude_pages": "1-4,21", "subject_pages": ["5-6", "7-8", "9-10"]}
```
- `exclude_pages` : pages de présentation à ignorer (sommaire, témoignages, « qui sommes-nous ») ;
- `subject_pages` : un sujet par groupe de pages, quand chaque fiche tient sur plusieurs pages.

Modifier ces deux indications suffit à faire ré-analyser le book à la mise à jour suivante. Les
sujets déjà présents dans le corpus (même book collecté sur le web, même offre publiée sur un site
carrières) sont reconnus comme doublons et ne sont comptés qu'une fois.

## Architecture

```
data/raw/pfebooks/      books PDF (import manuel + web/<source>/ téléchargés, + .meta.json)
data/raw/cvs/           CVs suivis (+ exemples_fictifs/)
data/raw/web/           sujets collectés sur le web (JSONL)
data/sources/           sources.json (configuration) + state.json (état incrémental)
data/taxonomy/          skills.json (153 compétences, alias FR/EN)
data/models/            GLiNER (optionnel)
data/annotations/       pertinence, compétences de référence, champs de référence
data/processed/         pfe.sqlite, subjects.csv / .jsonl, caches (embeddings, compétences)
results/                report.md et métriques CSV
src/pfe_matcher/
  parsers/        capgemini, draxlmaier, etafakna, tradrly (+ tradrly 2027 par OCR ciblé),
                  ocr (books en images), auto (books à mise en page inconnue)
  collect/        web.py (4 collecteurs incrémentaux), pages.py (JSON-LD JobPosting, fiches)
  skills.py       extraction par dictionnaire (taxonomie, alias, frontières de mots)
  skill_nlp.py    extraction NLP : liaison par embeddings + GLiNER, compétences hors taxonomie
  locations.py    gazetteer des lieux (villes, gouvernorats, zones, télétravail / hybride)
  cv_parser.py    lecture du CV (PDF/DOCX/TXT, OCR, accents LaTeX), sections, compétences
  cv_structure.py formation (diplôme, école, années), expériences (rôle, entreprise, durée), projets
  ingest.py       pipeline : parsing, enrichissement, dédoublonnage, base, exports
  matching/       rankers.py (4 approches) + explain.py (explications)
  evaluation/     metrics, annotation, evaluate (classement), fields (champs), skills_nlp (compétences)
  notify.py       notifications (JSON + e-mail)
api/main.py · front/ (Angular) · app/streamlit_app.py · scripts/ · tests/
```

## Corpus (au 20/11/2026)

**800 sujets actifs**, dont **592 pour la campagne 2026-2027** et 208 pour 2025-2026, issus de
38 books PDF et de 2 sites web. Taux de remplissage des champs :

| Titre | Entreprise | Description | Compétences | Localisation | Durée | Lien ou contact |
|---|---|---|---|---|---|---|
| 100 % | 100 % | 95 % | 87 % | 80 % | 77 % | 84 % |

La localisation est passée de 57 % à 80 % grâce au gazetteer et aux métadonnées des sources.
30 % des sujets (237) ont au moins une compétence hors taxonomie détectée par NLP.

## Collecte web (sources et éthique)

`python -m pfe_matcher collect` lit `data/sources/sources.json`. La collecte est incrémentale :
`data/sources/state.json` mémorise ce qui a déjà été vu (date d'ajout, `lastmod`, ETag, SHA-1),
si bien qu'un passage sans nouveauté ne fait qu'une requête par source.

| Source | Nature | Collecteur | Contenu |
|---|---|---|---|
| thetunisianengineers.com/pfe/2027 | **périodique** (colonne « Date Added ») | `pdf_index_table` | 25 PFE books 2027, avec métadonnées (entreprise, lieu, domaine, nombre de stages) |
| edu.nuthora.com/pfe | **périodique** (campagne jusqu'au 31/01/2027) | `html_catalog` | 172 fiches (contexte, objectif, livrables, compétences) |
| ats-digital.com (jobs) | **périodique** (site carrières) | `jobposting_sitemap` | offres PFE en JSON-LD `JobPosting`, détection par `lastmod` |
| itserv.tn, NeoXam, ODDO BHF, Medianet, ENET'Com | **statique** (un PDF par book) | `pdf_url` | books 2025-2026 (requête conditionnelle, puis comparaison SHA-1) |
| VCM Tunisia | statique | `pdf_url` | **désactivé** : mise en page en tableaux illisible, 0 sujet |
| thetunisianengineers.com/pfe/international/2027 | périodique | `pdf_index_table` | **désactivé** (stages hors Tunisie) |
| tanitjobs.com | périodique | — | **non collecté** : les CGU limitent l'usage à « une seule copie pour usage personnel » |

Une source n'est collectée que si `enabled` et `tos_checked` valent `true` (CGU vérifiées) et si
son `robots.txt` l'autorise. Les requêtes sont espacées (`delay_s`), avec un User-Agent explicite,
sans API privée (`/api/` est exclu) et sans authentification. Le signal `ai-train=no` de
TheTunisianEngineers est respecté : aucun modèle n'est entraîné sur ce contenu.

**Books à mise en page inconnue** : `parsers/auto.py` repère les marqueurs (« Sujet 01 »,
« Project 9 », « Réf : … », numéros en gros caractères), découpe la page en colonnes ou en
bandes, choisit le titre par taille de police et exclut les pages de présentation. Les pages en
image passent par l'OCR. Pour Tradrly 2027 (diapositives en image), seules la colonne de texte et
le bandeau du bas sont OCRisés, à 300 dpi, ce qui évite le bruit des maquettes d'écran.

## Extraction des compétences : dictionnaire et NLP

1. **Dictionnaire** (`skills.py`) : taxonomie de 153 compétences avec alias FR/EN, frontières de
   mots, priorité aux alias longs et compétences implicites (PyTorch → Deep Learning).
2. **Liaison sémantique par embeddings** (`skill_nlp.py`) : les termes candidats des lignes
   d'exigences sont rapprochés de la compétence la plus proche de la taxonomie (Sentence
   Transformers, cosinus ≥ τ = 0,80, fixé a priori). Un **filtre linguistique** fondé sur la
   fréquence lexicale (`wordfreq`) ne lie que les termes contenant un mot rare (≈ terme
   technique) ; les sigles courts ne sont jamais liés.
3. **Reconnaissance d'entités zero-shot (GLiNER multilingue)** : le modèle repère dans le texte
   les entités « technologie, langage, framework, outil, compétence technique, méthode », qui sont
   ensuite liées à la taxonomie comme en 2, ou gardées comme **compétences hors taxonomie**
   (« Modbus », « OPC UA », « n8n », « NVIDIA Jetson »).

La méthode est réglée par `PFE_SKILL_METHOD` : `auto` (par défaut, dict+gliner si GLiNER est
présent, sinon dict+emb), `dict`, `dict+emb`, `dict+gliner` ou `dict+gliner+emb`. Les compétences
hors taxonomie apparaissent dans les explications (« autres technologies communes ») et dans le
front. Les noms d'entreprises ou de produits internes et les mots génériques en sont écartés.

## Analyse du CV

- Lecture PDF/DOCX/TXT (OCR si le PDF est une image), avec correction des accents séparés des
  PDF LaTeX (« COMP´ETENCES » → « COMPÉTENCES »).
- Sections (profil, formation, expériences, projets, compétences, langues…) et compétences par
  section : une compétence est « mise en pratique » si elle apparaît dans un projet ou une
  expérience.
- **Structuration** (`cv_structure.py`) : formation (diplôme, établissement, années),
  expériences (rôle, entreprise, période, durée ; un PFE ou un stage décrit dans « Projets » est
  reconnu comme une expérience) et projets (titre, description, compétences).

## Approches de matching

| Méthode | Principe |
|---|---|
| `exact` (référence) | part pondérée des compétences du sujet présentes dans le CV (langues et soft skills pèsent peu) |
| `tfidf` | TF-IDF (mots + bigrammes, sans accents, mots vides FR/EN), similarité cosinus |
| `embedding` | Sentence Transformers multilingue. Sujet et CV sont découpés en passages ; pour chaque passage du sujet, on prend le passage du CV le plus proche, puis on fait la moyenne (le titre compte double) |
| `hybrid` | combinaison des 3 scores normalisés. Poids par défaut 0,4 / 0,15 / 0,45, et variante aux poids appris (leave-one-CV-out) |

## Protocole et résultats d'évaluation (`results/report.md`)

Annotations (dans `data/annotations/`), établies par annotation assistée par LLM selon des
critères écrits :
- `relevance_<cv>.csv` : **422 jugements de pertinence** (5 CV, corpus de 781 sujets) sur des
  pools = union du top 15 de chaque méthode + 10 sujets aléatoires, présentés mélangés. Notes :
  **2** sujet adapté au profil, **1** envisageable avec des lacunes importantes, **0** hors profil ;
- `extraction_gold.csv` : compétences réellement demandées pour 40 sujets (noms de la taxonomie) ;
- `fields_gold.csv` : titre, entreprise, durée et localisation de 40 sujets, établis à partir du
  **texte brut des pages** (sans voir la sortie du système) ;
- `extra_skills_judged.csv` : chaque terme hors taxonomie trouvé, jugé « compétence » ou non.

**Classement** (moyenne sur les 5 CV ; tous les sujets du top 10 sont annotés) :

| Méthode | P@10 | P2@10 (strict) | nDCG@10 | MAP |
|---|---|---|---|---|
| Compétences (exact) | 0,90 | 0,70 | 0,80 | 0,50 |
| TF-IDF | 0,98 | 0,82 | 0,89 | 0,61 |
| Sémantique (embeddings) | 0,88 | 0,64 | 0,73 | 0,50 |
| **Hybride** | **1,00** | **0,92** | **0,93** | 0,66 |
| Hybride, poids appris (LOO) | 1,00 | 0,92 | 0,93 | **0,71** |

L'extraction NLP des compétences améliore aussi le matching : la méthode « exacte » passe de
0,74 à 0,80 de nDCG@10 avec dict+gliner, qui relie plus de termes à la taxonomie.

**Extraction des compétences** (40 sujets) :

| Méthode | P | R | F1 (taxonomie) | Précision hors taxonomie | Couverture hors taxonomie |
|---|---|---|---|---|---|
| Dictionnaire seul | 0,911 | 0,881 | 0,895 | — | 0 % |
| + embeddings | 0,895 | 0,881 | 0,888 | 0,75 | 69 % |
| **+ GLiNER** (par défaut) | 0,911 | 0,881 | 0,895 | **0,88** | 85 % |
| + GLiNER + embeddings | 0,895 | 0,881 | 0,888 | 0,77 | 100 % |

Sur les compétences de la taxonomie, le NLP n'améliore pas le dictionnaire : la référence n'utilise
que des noms de la taxonomie, que le dictionnaire couvre déjà. Son apport est de **trouver des
compétences absentes de la taxonomie** ; GLiNER le fait avec la meilleure précision (0,88). Le
seuil τ a été étudié de 0,70 à 0,90 : le F1 varie peu (0,883 à 0,894).

**Extraction des champs** (40 sujets) :

| Champ | F1 avant analyse d'erreurs | F1 après corrections |
|---|---|---|
| Titre | 0,96 | 0,97 |
| Entreprise | 1,00 | 0,99 |
| Durée | 0,72 | 0,98 |
| Localisation | 0,82 | 0,86 |

Les corrections (formats « 4/6 mois », numéro de page collé à la durée, code de site collé au
lieu, texte de la page prioritaire sur les métadonnées de la source) ont été trouvées par analyse
d'erreurs sur **ce même échantillon** : le score « après » est donc optimiste, et un échantillon
neuf serait nécessaire pour une mesure indépendante.

## Limites connues

- Le F1 d'extraction des compétences est probablement optimiste : la taxonomie et les compétences
  de référence ont été construites dans le même processus.
- L'approche sémantique seule est la plus faible : le bloc « compétences » du CV, très général,
  ressemble à beaucoup de sujets et domine le score (analyse d'erreurs dans `results/`).
- L'OCR reste imparfait sur les books en images très graphiques (un titre Tradrly 2027 incomplet) ;
  les sujets YANE CODE n'ont qu'un titre.
- Une mise en page de book très atypique peut demander un parser dédié (environ 50 lignes) ; le
  parser `auto` couvre la plupart des books (voir `scripts/segmentation_report.py`).
- Quelques noms de produits internes restent parmi les compétences hors taxonomie (« Weentime »,
  « SIOTH »).
- Le corpus reste déséquilibré : quelques sources (Nuthora, Capgemini, The Bridge, Designet)
  fournissent une grande part des sujets.
