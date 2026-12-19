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
de dev `front/proxy.conf.json`. Il propose 6 pages, avec une apparence inspirée d'un CV :
- **Recommandations** : dépôt du CV, choix de la méthode et de la campagne, profil extrait
  (compétences, technologies hors taxonomie, parcours structuré), cartes de sujets avec
  explications et pastille « Nouveau » pour les sujets apparus depuis la dernière visite ;
- **Catalogue** : recherche, filtres (campagne, entreprise, compétence, type de source), détail ;
- **Notifications** : nouveaux sujets pertinents pour les CVs suivis, avec une pastille de compteur
  dans le menu et l'état de la configuration e-mail ;
- **Candidatures** : suivi de chaque sujet (à postuler, envoyée, relancée, réponse, refus), date
  d'envoi, relance prévue 10 jours après (modifiable), note, pastille des relances à faire ; bouton
  « Suivre » dans les recommandations, le catalogue et les notifications ; mail de relance généré ;
  export CSV. Le suivi est gardé dans la base locale et copié à chaque modification dans
  `data/suivi/candidatures.json` (non versionné), repris si la base est recréée ;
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
.venv\Scripts\python -m pytest                            # 86 tests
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
et `PFE_NOTIFY_TO` (possibles aussi dans `.env`). Chaque collecte signale les 20 meilleurs sujets
parmi les seuls nouveaux (`--top`), hors offres déjà connues et republiées. Les CVs suivis sont ceux placés directement dans `data/raw/cvs/`.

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
data/annotations/       pertinence, compétences, champs et paires de doublons de référence
data/processed/         pfe.sqlite, subjects.csv / .jsonl, caches (books analysés, enrichissement, embeddings)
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
  dedup.py        dédoublonnage multi-sources (règles, appariement sémantique, titres défectueux)
  ingest.py       pipeline : parsing, enrichissement, dédoublonnage, base, exports (caches)
  matching/       rankers.py (4 approches), profession.py (règle métier), explain.py (explications)
  evaluation/     metrics, annotation, evaluate (classement), fields (champs), skills_nlp (compétences),
                  dedup_eval (dédoublonnage)
  notify.py       notifications (JSON + e-mail)
api/main.py · front/ (Angular) · app/streamlit_app.py · scripts/ · tests/
```

## Corpus (au 17/12/2026)

**4 051 sujets actifs**, dont **3 843 pour la campagne 2026-2027** et 208 pour 2025-2026, proposés
par près de 300 entreprises et issus de 191 books PDF et de 3 sites web. Répartition par source (après
dédoublonnage) : PFEBooks 1 546, books de TheTunisianEngineers 1 984, books déposés à la main 275,
Nuthora 172, books statiques téléchargés 69, site ATS Digital 5.

| Titre | Entreprise | Description | Compétences | Localisation | Durée | Lien ou contact |
|---|---|---|---|---|---|---|
| 100 % | 100 % | 98 % | 94 % | 96 % | 60 % | 97 % |

39 % des sujets ont au moins une compétence hors taxonomie détectée par NLP.

**Titres** (`titles.py`) : un titre défectueux (rubrique, code, fragment) est relu dans la page, puis à
défaut repris du doublon PFEBooks ; l'identifiant du sujet ne change pas. Les titres signalés comme
défectueux passent de 365 à 3. Les pages illisibles pour l'OCR se corrigent dans
`data/sources/title_overrides.json` (`null` = page à ignorer).

**Infos reprises du doublon** : la version d'origine est gardée, complétée par l'e-mail et la lettre de
motivation indiqués par PFEBooks (offres avec e-mail : 1 407 → 2 234 ; lettre : 302 → 492).

## Collecte web (sources et éthique)

`python -m pfe_matcher collect` lit `data/sources/sources.json`. La collecte est incrémentale :
`data/sources/state.json` mémorise ce qui a déjà été vu (date d'ajout, `lastmod`, ETag, SHA-1),
si bien qu'un passage sans nouveauté ne fait qu'une requête par source.

| Source | Nature | Collecteur | Contenu |
|---|---|---|---|
| thetunisianengineers.com/pfe/2027 | **périodique** (colonne « Date Added ») | `pdf_index_table` | 25 PFE books 2027, avec métadonnées (entreprise, lieu, domaine, nombre de stages) |
| edu.nuthora.com/pfe | **périodique** (campagne jusqu'au 31/01/2027) | `html_catalog` | 172 fiches (contexte, objectif, livrables, compétences) |
| pfebooks.com (fiches /stages/) | **périodique** (agrégateur de PFE books) | `jobposting_sitemap` | environ 2 800 offres en JSON-LD `JobPosting` ; offres hors Tunisie et expirées ignorées, 900 pages au plus par passage ; **source secondaire** pour le dédoublonnage |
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

## Dédoublonnage multi-sources

Un même sujet peut arriver par plusieurs canaux : un PFE book déposé à la main et le même book
téléchargé sur TheTunisianEngineers, une offre de site carrières reprise dans un book, et surtout
PFEBooks, qui republie les sujets des books en les **reformulant** (« Un coach personnel IA dans
l'application. » devient « Coach personnel IA pour application de sport - Singleton »).
`dedup.py` compare uniquement des sujets d'entreprises au nom proche (« Telnet » / « TELNET
Holding », sigles « IID » / « International Information Developments ») et de même campagne :

1. **règles de surface** : titres très proches (RapidFuzz) et début de description quasi identique ;
   entre deux sources différentes, contenu proche une fois reformaté ; face à un agrégateur, titre
   très proche. Dans une même source, deux titres différents sont deux variantes distinctes
   (« (Tunis) » / « (Sfax) », « - Ingénieur mécanique » / « - Ingénieur automatisme »), de même
   qu'un même titre avec deux références (« TAC-DIG002/27 » / « TAC-DIG003/27 ») ;
2. **appariement sémantique un à un** : pour chaque entreprise, les sujets de l'agrégateur sont
   affectés aux sujets d'origine (algorithme hongrois sur la similarité des embeddings, moyenne
   titre seul / titre + description, seuil 0,67) ; la version d'origine est gardée ;
3. **titres mal extraits** : un sujet d'origine au titre défectueux (« Description du sujet »,
   « DIRECTION TECHNOLOGIE REF 10 ») est remplacé par la version de l'agrégateur si leurs
   descriptions concordent (similarité ≥ 0,78) ;
4. **réglage par book** : `prefer_source` dans le `.meta.json` remplace un book trop mal découpé
   (Orange) par la source indiquée, tant qu'elle publie les sujets de l'entreprise.

**Performances de l'intégration** : chaque book analysé est conservé dans
`data/processed/parse_cache/` (y compris ceux dont tous les sujets sont des doublons),
l'enrichissement (compétences, localisation) et les embeddings du dédoublonnage sont mis en cache
par contenu, et les comparaisons ne se font qu'à l'intérieur d'une même entreprise. Une intégration
sans nouveauté passe de 807 s à 31 s : seuls les books et offres nouveaux ou modifiés sont traités.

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

## Postuler : mode de candidature et e-mail généré (`apply.py`)

- **Mode de candidature** (par règles, sans IA) : formulaire en ligne, lien de candidature sur le
  site de l'entreprise, e-mail cité dans l'offre, ou à défaut la page de l'offre. Sur un agrégateur
  (PFEBooks), le lien pointe vers l'offre elle-même : l'e-mail de l'entreprise est alors prioritaire.
  Le catalogue filtre par mode (e-mail : 2 225 sujets ; site ou formulaire : 875 ; page de l'offre
  ou sans contact : 951).
- **Lettre de motivation demandée** (492 offres) : l'expression doit apparaître dans un contexte de
  candidature (« envoyez votre CV et une lettre de motivation à… »), ce qui écarte les sujets qui
  portent sur les lettres de motivation. Filtre dédié dans le catalogue ; le mail généré annonce
  alors les deux pièces jointes.
- **E-mail de candidature** : le destinataire est extrait de l'offre (jamais généré). L'objet et le
  corps sont rédigés par un LLM à partir de l'offre et du CV (compétences, formation, expériences,
  projets ; ni téléphone ni adresse). Fournisseur : **Gemini** (`gemini-3.5-flash-lite`) par défaut,
  avec repli sur un modèle local **Ollama** (`gemma3:4b`). Rien n'est envoyé automatiquement : le
  brouillon est modifiable puis ouvert dans Gmail (compte choisi par numéro, comme `/mail/u/2`,
  ou par adresse) ou dans la messagerie.
- **Langue** : le mail est rédigé dans la langue de l'offre, avec le CV correspondant (`cv_fr …` /
  `cv_eng …` dans `data/raw/cvs`, reconnus comme une seule personne) ; bouton FR / EN pour changer.
- **Contrôle** : les compétences demandées mais absentes du CV sont interdites au modèle, et une
  alerte montre la phrase concernée si le mail semble en attribuer une au candidat (hors nom de
  l'entreprise, intitulé et description du projet).
- **CV à joindre** : un lien Gmail ne peut pas porter de pièce jointe ; le bon CV se télécharge en un
  clic sous le brouillon.
- Configuration : copier `.env.example` en `.env` et renseigner `GEMINI_API_KEY`
  (https://aistudio.google.com/apikey).
- API : `GET /subjects/{id}/apply`, `POST /subjects/{id}/mail` (CV en pièce jointe facultatif ;
  à défaut, CV du profil dans `data/raw/cvs`).

## Protocole et résultats d'évaluation (`results/report.md`)

Annotations (dans `data/annotations/`), établies par annotation assistée par LLM selon des
critères écrits :
- `relevance_<cv>.csv` : 886 jugements de pertinence (7 CV, dont 6 fictifs), dont **852** sur des
  sujets encore présents. Pools : top de chaque méthode + sujets aléatoires, présentés mélangés,
  complétés quand le corpus grandit. Notes : **2** sujet adapté au profil, **1** envisageable avec
  des lacunes importantes, **0** hors profil ;
- `lots.json` : deux lots figés de 300 sujets tirés au hasard (campagne 2026-2027) ;
- `extraction_gold.csv` : compétences réellement demandées pour 40 sujets (noms de la taxonomie) ;
- `fields_gold.csv` : titre, entreprise, durée et localisation de 40 sujets, établis à partir du
  **texte brut des pages** (sans voir la sortie du système) ;
- `extra_skills_judged.csv` : chaque terme hors taxonomie trouvé, jugé « compétence » ou non ;
- `dedup_gold.csv` : 97 paires de sujets (fusionnées, par règle, ou juste sous le seuil
  sémantique), jugées « même sujet » ou non.

**Classement sur le corpus entier** (4 051 sujets, 7 CV ; top 10 entièrement annoté) :

| Méthode | P@10 | P2@10 (strict) | nDCG@10 | MAP |
|---|---|---|---|---|
| Compétences (exact) | 0,89 | 0,83 | 0,86 | 0,35 |
| TF-IDF | 1,00 | 0,90 | 0,94 | 0,45 |
| Sémantique (embeddings) | 0,94 | 0,73 | 0,83 | 0,40 |
| **Hybride** | **1,00** | **0,99** | **0,99** | **0,62** |
| Hybride, poids appris (LOO) | 1,00 | 0,99 | 0,99 | 0,62 |

Cette mesure est saturée : avec près de 4 000 offres, dix sujets pertinents se trouvent presque
toujours. Les **lots de 300 sujets** sont un test plus difficile, proche des nouveautés d'une collecte.

**Règle métier** (`matching/profession.py`) : un sujet dont le titre relève d'un métier éloigné du CV
(commercial, graphisme, mécanique) voit son score hybride multiplié par 0,6. Effet sur les lots :

| CV | nDCG@10 sans | nDCG@10 avec |
|---|---|---|
| 5 CV d'origine | 0,88 | 0,89 |
| 2 CV de contrôle | 0,79 | 0,82 |
| **Les 7 CV** | 0,85 | **0,87** |

Le gain est faible : la règle corrige des erreurs rares. Les notes viennent d'un LLM, sans validation
humaine, et la règle a été écrite après avoir vu ces erreurs.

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

**Dédoublonnage** (97 paires) :

| Règle | Fusions dans le corpus | Précision (échantillon) |
|---|---|---|
| Titre très proche face à l'agrégateur | 653 | 1,00 (15/15) |
| Sémantique, version de l'agrégateur écartée | 86 | 1,00 (15/15) |
| Sémantique, titre défectueux remplacé | 24 | 0,93 (14/15) |
| Titre + début de description | 11 → 4 | 0,36 (4/11) avant correction, 4/4 après |

L'analyse des 7 erreurs de la règle « titre + description » a montré qu'il s'agissait toutes de
variantes d'un même sujet publiées par une même source (sites, profils, références) : la règle
ne fusionne plus deux titres différents d'une même source. Parmi 40 paires juste sous le seuil
sémantique, 7 sont des doublons manqués (18 %) : le rappel est estimé à 0,98 au plus.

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
- Le corpus reste déséquilibré : PFEBooks fournit plus de la moitié des sujets, et quelques
  entreprises (SFBT, EY, Capgemini, Orange) une grande part.
- Les seuils du dédoublonnage (0,67 et 0,78) ont été fixés sur quelques exemples ; l'échantillon
  de 97 paires les valide, mais la règle « titre + description » a été corrigée sur ce même
  échantillon.
- Les sujets d'un book inchangé sont repris de la base : un sujet remplacé par sa version
  PFEBooks ne réapparaît que si le book change ou si l'agrégateur ne le publie plus.
