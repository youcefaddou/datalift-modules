# ADR-013 — Lignes de commande d'achat dans le modèle commun

- **Statut :** adoptée
- **Date :** 2026-12-16
- **Auteur :** Youcef Addou

## Contexte

Le flux 1 met de côté une facture en écart avec sa commande (`docs/CONTEXT.md`). Le rapprochement (DL-58) doit donc comparer les montants facturés aux montants commandés. Or le contrat `PurchaseOrder` ne porte aucun montant : dans IFS, les montants sont sur les lignes de commande (`PurchaseOrderHandling/PurchaseOrderLineNopartSet`, champs documentés dans `mocks/specs/ifs/SOURCE.md`, source G1). `contracts/` ne se modifie que par une ADR.

## Options étudiées

1. **Rapprocher directement sur les réponses brutes d'IFS (bronze)**, sans toucher aux contrats.
   - Avantages : aucune modification de `contracts/`.
   - Inconvénients : la règle dépend des noms de champs IFS ; les lignes de commande échappent au lignage et aux contrôles silver.
2. **Ajouter un objet `PurchaseOrderLine` au modèle commun**, relié à `PurchaseOrder` par un lien `lines` (1:N).
   - Avantages : même traitement que les lignes de facture ; règle de qualité indépendante du logiciel source.
   - Inconvénients : version des contrats à monter, schéma JSON à régénérer.

## Décision

Option 2. `contracts/v1/purchase_order_line.py` : `order_no`, `line_no`, `release_no` (clé IFS), `description`, `buy_qty_due` (≥ 0), `buy_unit_price`, `net_amt_curr`, `gross_amt_curr`, `currency_code`, `purchase_order_datalift_id`. Montants en `Decimal`. Lien `PurchaseOrder.lines` ajouté à l'ontologie. Version des contrats : 1.1.0. `contracts/v1/schema.json` régénéré.

## Conséquences

- La règle Q-PO-GAP (`docs/QUALITY_RULES.md`) compare les totaux HT et TTC de la facture à ceux des lignes de sa commande. Tolérance TTC : 0,01 par ligne, car IFS arrondit la TVA ligne par ligne et la facture sur le total.
- Les quantités ne sont pas rapprochées : les lignes de facture Yooz n'en ont pas. Si une source fournit des quantités (M2), il faudra une quantité dans `InvoiceLine`.
- Les données synthétiques produisent `purchase_order_lines.json` ; chaque facture reprend exactement les lignes de sa commande.
- Le connecteur IFS (DL-77) lira `PurchaseOrderLineNopartSet` et le convertira en `PurchaseOrderLine`.
