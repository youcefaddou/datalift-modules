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

`detect_all(dataset)` applique toutes les règles. Mesure sur la vérité terrain (graine 42) : 100 % des défauts injectés détectés en profil `small` et `full`, aucun faux positif sur le jeu propre.

Tests : `uv run pytest -q tests/unit/pipelines`
