# synthetic_data

Générateurs de données synthétiques. Chaque défaut injecté est documenté (type, proportion) pour mesurer la détection.

## Jeu v2 (DL-49, à partir du jeu v1 de DL-37)

Données propres des 3 flux du M1, au format silver (`contracts/v1`), sans défaut injecté.

```bash
make sources                # une fois par poste : AdventureWorks + stock SIRENE (~1 Go)
make synth                  # profil small, graine 42 : synthetic_data/output/v2/small/
make synth PROFILE=full     # profil full : synthetic_data/output/v2/full/
make synth SEED=7           # autre graine
```

Sources et licences : [SOURCE.md](SOURCE.md). Sans `make sources`, les fournisseurs portent des noms de sociétés Faker. La sortie n'est pas commitée : avec la même graine et les mêmes sources, le générateur produit exactement les mêmes fichiers.

### Volumes

| Fichier | Objet | Source simulée | small | full |
| --- | --- | --- | --- | --- |
| `suppliers.json` | Fournisseurs | IFS | 20 | 5 000 |
| `purchase_orders.json` | Commandes d'achat | IFS | 60 | 15 000 |
| `purchase_order_lines.json` | Lignes de commande (montants AdventureWorks, quantité 1) | IFS | 138 | 33 198 |
| `supplier_invoices.json` | Factures fournisseurs | Yooz | 50 | 12 000 |
| `employees.json` | Collaborateurs | Lucca | 40 | 10 000 |
| `projects.json` | Projets (1 projet client + 1 sous-projet par client) | Progessi | 8 | 100 |
| `time_entries.json` | Saisies de temps (1 par collaborateur et jour ouvré) | Progessi | 800 (4 semaines) | 50 000 (1 semaine) |

Le profil `full` se génère en quelques secondes (environ 60 Mo de JSON). Les profils sont définis dans `PROFILES` de `generator.py`.

### Règles de génération

- Fournisseurs : raisons sociales SIRENE (sociétés actives, catégorie juridique 5xxx), pays FR.
- Collaborateurs : prénoms et noms Faker `fr_FR`. Emails `prenom.nom.0001@exemple.invalid`, téléphones dans la plage ARCEP réservée à la fiction (06 39 98 xx xx, d'où 10 000 collaborateurs au plus).
- Chaque facture correspond à une seule commande ; une partie des commandes n'est pas facturée. La facture porte le fournisseur de sa commande.
- Lignes de commande : nombre de lignes et montants copiés d'une commande AdventureWorks tirée au hasard ; TTC = HT + TVA à 20 %, arrondie par ligne.
- Lignes de facture : exactement les lignes de la commande facturée (1 à 30 lignes, de 37 à 249 420 par ligne). Montant HT = somme des lignes, TVA à 20 %, TTC = HT + TVA.
- Les commandes sont passées entre le 01/08 et le 30/09/2026. Une facture est émise 5 à 30 jours après sa commande, avec une échéance à 30 jours.
- Les temps sont saisis à partir du 05/10/2026, sur les jours ouvrés, entre 7 h et 8 h par jour, sur 1 ou 2 sous-projets par collaborateur.
- Date d'extraction fixe (`extracted_at` = 2026-11-02T06:00Z). Aucune date du jeu n'est postérieure à l'extraction.
- `datalift_id` est un UUID v5 calculé à partir du type d'objet, de `source_system` et de `source_id`. Il est donc stable d'une exécution à l'autre.

Tests : `uv run pytest -q tests/unit/synthetic_data`

## Défauts injectés (DL-38)

Le même jeu v1, avec des défauts connus et leur vérité terrain (`ground_truth.json`) :

```bash
make synth-defects            # graine 42, sortie dans synthetic_data/output/v1_defects/
```

Catalogue des défauts, champs visés et format de la vérité terrain : [DEFECTS.md](DEFECTS.md).

## Jeu v2 dans les API simulées (DL-49)

Par défaut, chaque mock garde son petit `seed.json`. Pour lui faire servir le jeu v2 :

```bash
DATALIFT_MOCK_DATA=v2 make mocks                      # jeu propre, profil small
DATALIFT_MOCK_DATA=v2 DATALIFT_MOCK_DEFECTS=1 make mocks   # avec les défauts de DEFECTS.md
DATALIFT_MOCK_DATA=v2 DATALIFT_MOCK_PROFILE=full make mocks
```

| Mock | Contenu v2 |
| --- | --- |
| Odoo (:8005, source du flux 1) | Fournisseurs, factures validées et leurs lignes ; toujours le jeu v2 (défauts si `DATALIFT_MOCK_DEFECTS=1`) |
| Lucca (:8004, source du flux 2) | Collaborateurs, un contrat et un poste actifs chacun ; un doublon injecté a un nouvel identifiant Lucca |
| IFS (:8001, cible) | Données de référence seulement : fournisseurs, commandes et lignes, projets. Collaborateurs, factures et temps vides : ils arrivent par les flux 2, 1 et 3 |

Conversion : `synthetic_data/mock_data.py`. Vrai Odoo : `make load-odoo`. Tests : `uv run pytest -q tests/unit/synthetic_data/test_mock_data.py`
