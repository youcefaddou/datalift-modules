# ADR-012 — Contrat des connecteurs en lecture seule

- **Statut :** adoptée
- **Date :** 2026-12-16
- **Auteur :** Youcef Addou

## Contexte

Le harnais `contracts/connector_contract.py` (DL-36) vérifie un connecteur en écrivant des enregistrements, puis en rejouant l'écriture (idempotence, règle 5). Or les connecteurs sources du M1 n'écrivent pas : Yooz (DL-50), Lucca (DL-51) et Progessi (DL-94) sont lus seulement, et seul IFS est une cible. Le connecteur Yooz ne pouvait donc pas utiliser le harnais. `contracts/` ne se modifie que par une ADR.

## Options étudiées

1. **Garder un seul harnais et le contourner dans chaque connecteur source**, en testant la lecture à la main.
   - Avantages : aucune modification de `contracts/`.
   - Inconvénients : chaque équipe réécrit les mêmes vérifications, avec des écarts possibles.
2. **Séparer le harnais en deux** : `assert_read_contract` pour tous les connecteurs, `assert_connector_contract` (lecture et écriture) pour les cibles.
   - Avantages : une seule définition de ce qu'est une lecture correcte ; les connecteurs cibles gardent le contrôle d'idempotence.
   - Inconvénients : une modification de `contracts/`, sans effet sur les appels existants.

## Décision

Option 2. Dans `contracts/connector_contract.py` :

- `assert_read_contract(connector, object_type, id_field, min_records=3)` : contrôle de santé, schéma avec le champ identifiant, au moins `min_records` enregistrements dans la source, aucun enregistrement lu deux fois avec des pages de 2, même résultat avec des pages de 1 000.
- `assert_connector_contract` garde sa signature et son comportement (lecture et écriture).

Un connecteur source garde la méthode `write` de l'interface : elle renvoie chaque enregistrement dans `WriteResult.rejected`, avec la raison. L'interface `contracts/connector.py` ne change pas.

## Conséquences

- Les connecteurs sources (Yooz, Lucca, Progessi) appellent `assert_read_contract` dans leurs tests, contre leur mock.
- Le connecteur IFS (DL-69, DL-77, DL-95) appelle `assert_connector_contract`.
- Si une source devient une cible (M2 : Lucca pour TeamTailor), son connecteur passe au contrat complet.
