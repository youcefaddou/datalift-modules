# Sources des données synthétiques v2 (DL-49)

Décision du 25/11/2026 (commentaire de DL-37). Script : `synthetic_data/sources.py`, lancé par `make sources`.

| Source | Usage | Licence | Version | Fichier |
| --- | --- | --- | --- | --- |
| AdventureWorks, base d'exemple Microsoft ([`microsoft/sql-server-samples`](https://github.com/microsoft/sql-server-samples/tree/master/samples/databases/adventure-works/oltp-install-script), `PurchaseOrderDetail.csv`) | Nombre de lignes et montant de chaque ligne des factures (8 845 lignes, 4 012 commandes) | MIT | branche `master`, téléchargée le 16/12/2026 | `sources/aw_order_lines.csv`, commité |
| Base SIRENE de l'INSEE, fichier `StockUniteLegale` ([data.gouv.fr](https://www.data.gouv.fr/fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret/)) | Raisons sociales des fournisseurs : 5 000 unités tirées au hasard (graine 42) | Licence Ouverte Etalab 2.0 | stock du 01/12/2026 | `sources/sirene_suppliers.csv`, non commité |
| Faker (`Faker("fr_FR")`) | Prénoms et noms des collaborateurs, noms de sociétés quand l'extrait SIRENE est absent | MIT | version fixée par `uv.lock` | généré à la volée |

## Filtre SIRENE

On ne garde que les unités légales :

- actives (`etatAdministratifUniteLegale = A`) ;
- diffusibles (`statutDiffusionUniteLegale = O`), non purgées ;
- de catégorie juridique 5xxx (sociétés commerciales : SARL, SA, SAS...) ;
- avec une dénomination renseignée.

La catégorie 1xxx (entrepreneurs individuels) est exclue : sa dénomination est le nom d'une personne.

## Pourquoi l'extrait SIRENE n'est pas commité

Le stock pèse environ 1 Go. Chaque poste le télécharge avec `make sources` (dans `sources/raw/`, ignoré par Git). Sans extrait, le générateur prend des noms de sociétés Faker : la CI et un poste neuf fonctionnent sans téléchargement.

Pour changer de stock : mettre à jour `SIRENE_URL` dans `sources.py` et la date ci-dessus. Le jeu généré change alors aussi.
