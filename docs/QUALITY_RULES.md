# Règles de qualité — DataLift (DL-43)

Règles appliquées aux données silver des 3 flux du M1, avant tout envoi vers IFS. Chaque règle est reliée aux défauts injectés de `synthetic_data/DEFECTS.md` : c'est sur eux que l'on mesure la détection.

## Principes communs

- **Entrée** : les enregistrements silver sous forme de dictionnaires, avant validation par les contrats. Un enregistrement que les contrats rejetteraient (heures négatives, champ obligatoire vide) doit quand même être signalé, avec la règle qui explique pourquoi.
- **Sortie** : une liste d'anomalies, une par enregistrement et par règle, au format suivant.

```json
{
  "rule": "Q-DUP",
  "flow": 1,
  "object": "supplier_invoices",
  "record_id": "<datalift_id de l'enregistrement signalé>",
  "field": "invoice_no",
  "severity": "blocking",
  "detail": "même clé métier que <datalift_id de l'autre enregistrement>"
}
```

- **Sévérité** : `blocking` (l'enregistrement est mis de côté et n'est pas envoyé) ou `warning` (il est envoyé, l'anomalie figure dans le rapport de qualité).
- **Montants** : comparés en `Decimal`, jamais en flottant. Tolérance d'arrondi : 0,01.
- **Mesure** (tests sur la vérité terrain, graine 42) :
  - **taux de détection** = défauts injectés retrouvés / défauts injectés, par règle. Seuil : **au moins 90 %** ;
  - **faux positifs** sur le jeu propre (sans défaut injecté) : **zéro**, sinon la règle est trop large.
- Un défaut injecté est « retrouvé » quand une anomalie de la règle attendue porte sur son `record_id`. Pour un doublon, l'anomalie peut porter sur la copie ou sur l'original.

## Correspondance défauts et règles

| Défaut injecté | Règle | Ticket qui code la règle |
| --- | --- | --- |
| `DUPLICATE` | Q-DUP | DL-55 |
| `AMOUNT_MISMATCH` | Q-AMOUNT, Q-PO-GAP | DL-57, DL-58 |
| `MISSING_FIELD` | Q-MISSING | DL-57 |
| `HOURS_OUT_OF_RANGE` | Q-HOURS | DL-57 |
| `UNKNOWN_SUPPLIER`, `UNKNOWN_EMPLOYEE` | Q-ORPHAN | DL-56 |
| `INVOICE_WITHOUT_PO` | Q-NO-PO | DL-58 |

Le rapport de qualité v1 (DL-59) regroupe les anomalies de toutes les règles, par flux et par règle.

---

## Q-DUP — Doublon

- **Définition** : deux enregistrements d'un même objet représentent la même donnée. Les envoyer tous les deux créerait un doublon dans IFS (règle 5 du projet).
- **Champs** : deux clés, il suffit que l'une coïncide.
  - Clé technique, pour tous les objets : (`source_system`, `source_id`). Une même donnée lue deux fois dans la source.
  - Clé métier, par objet :

    | Objet | Clé métier |
    | --- | --- |
    | `supplier_invoices` | (`identity`, `invoice_no`) : même fournisseur, même numéro de facture |
    | `employees` | `emp_no` ; à défaut `email` |
    | `time_entries` | (`employee_datalift_id`, `work_effort_id`, `from_date`) : même personne, même projet, même début |

  Une clé dont une partie est vide est ignorée : c'est un champ manquant (Q-MISSING), pas un doublon.
- **Signalement** : dans chaque groupe de doublons, le premier enregistrement (ordre de lecture) est gardé, les suivants sont signalés.
- **Sévérité** : `blocking`.
- **Seuil** : au moins 90 % des `DUPLICATE` injectés détectés ; zéro faux positif sur le jeu propre.
- **Exemple** : la facture `FAC-FICT-0012` du fournisseur `SUP-0004` apparaît sous deux `datalift_id` (`…a1` et `…a1-DUP`). La seconde est signalée, avec `detail` = « même clé métier que `…a1` ».

## Q-AMOUNT — Montants incohérents

- **Définition** : les montants d'une facture ne se recoupent pas.
- **Champs et contrôles** (`supplier_invoices`) :
  1. `gross_curr_amount` = `net_curr_amount` + `vat_curr_amount` ;
  2. `net_curr_amount` = somme des `net_curr_amount` de `lines`.

  Un écart de plus de 0,01 sur l'un des deux contrôles déclenche la règle. `field` indique le montant en cause (`gross_curr_amount` ou `net_curr_amount`).
- **Sévérité** : `blocking` (flux 1 : une facture en écart est mise de côté).
- **Seuil** : au moins 90 % des `AMOUNT_MISMATCH` injectés détectés ; zéro faux positif.
- **Exemple** : HT 1 000,00, TVA 200,00, TTC 1 210,00. Écart de 10,00 sur le TTC : anomalie sur `gross_curr_amount`.
- **Hors règle** : l'écart entre la facture et sa commande, traité par Q-PO-GAP.

## Q-MISSING — Champ obligatoire manquant

- **Définition** : un champ nécessaire à l'écriture dans IFS est vide (`None` ou chaîne vide).
- **Champs obligatoires** :

  | Objet | Champs |
  | --- | --- |
  | `supplier_invoices` | `invoice_no`, `identity`, `invoice_date`, `currency`, `net_curr_amount`, `gross_curr_amount`, `supplier_datalift_id` |
  | `employees` | `emp_no`, `given_name`, `family_name`, `email` |
  | `time_entries` | `time_entry_id`, `employee_datalift_id`, `work_effort_id`, `from_date`, `hours` |

  `purchase_order_datalift_id` n'est pas dans la liste : une facture sans commande relève de Q-NO-PO.
- **Signalement** : une anomalie par champ manquant.
- **Sévérité** : `blocking`.
- **Seuil** : au moins 90 % des `MISSING_FIELD` injectés détectés ; zéro faux positif.
- **Exemple** : collaborateur `EMP-0007` avec `family_name` vide : anomalie sur `family_name`.

## Q-HOURS — Heures incohérentes

- **Définition** : une saisie de temps a une durée impossible.
- **Champs et contrôles** (`time_entries`) :
  1. `hours` est compris entre 0 (exclu) et 24 (inclus) ;
  2. `hours` est égal à la durée entre `from_date` et `thru_date`, à 0,01 h près (si les deux dates sont renseignées).
- **Sévérité** : `blocking` pour le contrôle 1, `warning` pour le contrôle 2 (l'écart peut venir d'une pause non saisie).
- **Seuil** : au moins 90 % des `HOURS_OUT_OF_RANGE` injectés détectés (contrôle 1) ; zéro faux positif sur le jeu propre (contrôles 1 et 2).
- **Exemple** : 25,5 h saisies sur une journée : anomalie bloquante sur `hours`.

## Q-ORPHAN — Référence orpheline

- **Définition** : un enregistrement pointe vers un objet absent des données lues.
- **Champs et contrôles** :

  | Objet | Champ | Doit exister dans |
  | --- | --- | --- |
  | `supplier_invoices` | `supplier_datalift_id` | `suppliers` |
  | `purchase_orders` | `supplier_datalift_id` | `suppliers` |
  | `time_entries` | `employee_datalift_id` | `employees` |
  | `time_entries` | `project_datalift_id` | `projects` |

  Une référence vide n'est pas orpheline : c'est Q-MISSING ou Q-NO-PO.
- **Sévérité** : `blocking` (flux 3 : un temps dont le collaborateur est absent d'IFS est mis de côté).
- **Seuil** : au moins 90 % des `UNKNOWN_SUPPLIER` et `UNKNOWN_EMPLOYEE` injectés détectés ; zéro faux positif.
- **Exemple** : temps `TE-10003-20261007` avec `employee_datalift_id` = `UNKNOWN-EMPLOYEE-0001` : anomalie sur `employee_datalift_id`.

## Q-NO-PO — Facture sans commande

- **Définition** : une facture n'est rattachée à aucune commande d'achat, ou à une commande inconnue.
- **Champs** (`supplier_invoices`) : `purchase_order_datalift_id` vide, ou absent de `purchase_orders`.
- **Sévérité** : `blocking` (flux 1 : une facture sans commande est mise de côté).
- **Seuil** : au moins 90 % des `INVOICE_WITHOUT_PO` injectés détectés ; zéro faux positif.
- **Exemple** : facture `FAC-FICT-0103` qui porte la commande `PO-9999`, absente d'IFS (seed du mock Yooz) : anomalie sur `purchase_order_datalift_id`.

## Q-PO-GAP — Écart entre la facture et sa commande

- **Définition** : les montants facturés ne correspondent pas aux lignes de la commande d'achat (rapprochement, DL-58).
- **Champs et contrôles** (`supplier_invoices` face à `purchase_order_lines` de la même commande) :
  1. HT : `net_curr_amount` = somme des `net_amt_curr`, à 0,01 près ;
  2. TTC : `gross_curr_amount` = somme des `gross_amt_curr`, à 0,01 près **par ligne de commande** (IFS arrondit la TVA ligne par ligne, la facture sur le total).

  `detail` donne le montant facturé, le montant commandé et l'écart signé. Les quantités ne sont pas comparées : les lignes de facture Yooz n'ont pas de quantité (ni dans la spec, ni dans `InvoiceLine`).
- **Sévérité** : `blocking` (flux 1 : une facture en écart avec sa commande est mise de côté).
- **Seuil** : au moins 90 % des `AMOUNT_MISMATCH` injectés détectés ; zéro faux positif.
- **Exemple** : commande PO-0001, deux lignes de 600,00 et 400,00 HT (TTC 1 200,00) ; facture à 1 210,00 TTC : « TTC facturé 1210.00, commandé 1200.00, écart +10.00 ».

## Évolution

Une règle ajoutée ou modifiée met à jour ce document, `synthetic_data/DEFECTS.md` si un défaut nouveau sert à la mesurer, et les tests de détection.
