# pipelines

Ingestion bronze, conversion silver (modèle commun), vues gold.

## Qualité (`quality.py`)

Règles de `docs/QUALITY_RULES.md` sur les enregistrements silver (dictionnaires, avant validation par les contrats). Chaque détecteur renvoie des `Anomaly` (`rule`, `flow`, `object`, `record_id`, `field`, `severity`, `detail`).

| Règle | Détecteur | Ticket |
| --- | --- | --- |
| Q-DUP | `detect_duplicates` | DL-55 |
| Q-AMOUNT | `detect_amounts` | DL-57 |
| Q-MISSING | `detect_missing` | DL-57 |
| Q-HOURS | `detect_hours` | DL-57 |

`detect_all(dataset)` applique toutes les règles. Mesure sur la vérité terrain (graine 42) : 100 % des défauts injectés détectés en profil `small` et `full`, aucun faux positif sur le jeu propre.

Tests : `uv run pytest -q tests/unit/pipelines`
