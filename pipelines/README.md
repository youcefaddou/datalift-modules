# pipelines

Ingestion bronze, conversion silver (modèle commun), vues gold.

## Bronze (`bronze.py`, DL-52)

Copie brute et horodatée de chaque lecture d'un connecteur, dans PostgreSQL.

- Une table par source et objet : `bronze_<source>_<objet>` (ex. `bronze_yooz_supplier_invoice`), créée au premier chargement.
- Colonnes : `bronze_id`, `run_id` (une lecture), `source_id`, `extracted_at`, `payload` (`jsonb`, l'enregistrement tel que lu).
- `ingest(conn, connector, object_type, id_field=...)` : lit tout et ajoute une lecture, en une transaction (une lecture interrompue n'écrit rien). Relancer avec le même `run_id` n'ajoute rien.
- `replay(conn, source, object_type, run_id=None)` : relit une lecture (la dernière par défaut) sans appeler la source. Les lectures précédentes ne sont jamais modifiées.

Tests sur un vrai PostgreSQL, ignorés sans base :

```bash
podman run -d --name datalift-pg-test -e POSTGRES_USER=datalift -e POSTGRES_PASSWORD=datalift-test \
  -e POSTGRES_DB=datalift -p 127.0.0.1:5433:5432 docker.io/library/postgres:17-alpine
DATALIFT_TEST_DATABASE_URL=postgresql://datalift:datalift-test@localhost:5433/datalift \
  uv run pytest -q tests/unit/pipelines/test_bronze.py
```

La CI démarre son propre PostgreSQL (`.github/workflows/ci.yml`).

## Silver (`silver.py`, DL-54)

Conversion d'une lecture bronze vers le modèle commun (`contracts/v1`), puis chargement dans PostgreSQL.

| Source | Objet bronze | Objets silver | Tables |
| --- | --- | --- | --- |
| Yooz | `supplier_invoice` | `SupplierInvoice` + `InvoiceLine` | `silver_supplier_invoice`, `silver_invoice_line` |
| Lucca | `employee` | `Employee` | `silver_employee` |

- `load(conn, source, objet, run_id=None)` : convertit une lecture bronze (la dernière par défaut) et la charge, en une transaction. Les tables sont typées à partir des contrats (`numeric` pour les montants, `date`, `timestamptz`). Chargement par upsert sur `datalift_id` : recharger la même lecture ne crée aucun doublon.
- Lignage : `source_system`, `source_id`, `extracted_at` sur chaque ligne (repris du bronze).
- Identité (ADR-005) : `datalift_id` = UUID v5 de la clé commune aux logiciels. Fournisseur : son code (`thirdPartyCode` Yooz = `SupplierId` IFS). Collaborateur : son matricule (`employeeNumber` Lucca = `EmpNo` IFS). Commande : son numéro (`YZ_ORDER_NUMBER_YZ_INVOICE` = `OrderNo` IFS). Chaque couple (source, identifiant source) est enregistré dans `silver_identity_map` ; une correspondance déjà enregistrée l'emporte.
- Un enregistrement rejeté par les contrats est mis de côté (`SilverResult.rejected`, avec l'erreur), sans identité créée. Les autres sont chargés.

Le connecteur Lucca (DL-51) n'existe pas encore : la conversion Lucca est testée sur un enregistrement écrit d'après la spec.

## Qualité (`quality.py`)

Règles de `docs/QUALITY_RULES.md` sur les enregistrements silver (dictionnaires, avant validation par les contrats). Chaque détecteur renvoie des `Anomaly` (`rule`, `flow`, `object`, `record_id`, `field`, `severity`, `detail`).

| Règle | Détecteur | Ticket |
| --- | --- | --- |
| Q-DUP | `detect_duplicates` | DL-55 |
| Q-AMOUNT | `detect_amounts` | DL-57 |
| Q-MISSING | `detect_missing` | DL-57 |
| Q-HOURS | `detect_hours` | DL-57 |
| Q-ORPHAN | `detect_orphans` | DL-56 |
| Q-NO-PO | `detect_invoices_without_po` | DL-56 |
| Q-PO-GAP | `detect_po_gaps` | DL-58 |

`detect_all(dataset)` applique toutes les règles. Mesure sur la vérité terrain (graine 42) : 100 % des défauts injectés détectés en profil `small` et `full`, aucun faux positif sur le jeu propre.

Tests : `uv run pytest -q tests/unit/pipelines`

## Rapport de qualité v1 (`quality_report.py`, DL-59)

Rapport destiné à un utilisateur métier, en français, sans jargon.

```bash
make quality-report     # ou : uv run python -m pipelines.quality_report --data synthetic_data/output/v1_defects
```

Dans `reports/qualite/` (ignoré par Git) :

| Fichier | Contenu |
| --- | --- |
| `rapport_qualite.html` | Synthèse (enregistrements contrôlés, part sans anomalie, bloqués), anomalies par type avec leur explication, taux de détection des défauts injectés (si `ground_truth.json` est présent), détail par table (50 premières anomalies par table) |
| `anomalies.csv` | Toutes les anomalies, séparateur `;`, UTF-8 avec BOM : s'ouvre directement dans un tableur |
| `synthese.json` | Les chiffres de la synthèse |

`--data` accepte tout dossier de fichiers silver JSON (un fichier par table). Profil `full` : environ 130 000 enregistrements traités en moins d'une seconde.

## Profilage Bronze (DL-53)

Le profiler Bronze fournit une vue d'ensemble en lecture seule de toutes les tables Bronze du schema PostgreSQL courant.

Il detecte automatiquement les tables dont le nom commence par `bronze_`.

Pour chaque table et chaque colonne, il calcule :
- Le nombre total de lignes.
- Le type de donnees PostgreSQL.
- Le nombre de valeurs NULL.
- Le pourcentage de valeurs NULL.
- Le nombre de valeurs distinctes.

Les resultats sont exportes au format CSV dans :

`reports/profiling/bronze_profile.csv`

Pour lancer le profilage :

```powershell
uv run python -m pipelines.profiling
```

La variable d'environnement `DATABASE_URL` doit etre configuree.
Le profiler ne modifie aucune table Bronze.
