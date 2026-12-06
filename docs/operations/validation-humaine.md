# Procédure de validation : emails et opérations comptables

Principe : l'agent **prépare**, l'administrateur **valide**. Rien d'engageant n'est automatique ; chaque validation est tracée
(`approvals`, `audit_log`, avec le nom du valideur).

## Emails
1. `syndic emails list` / `show --id` : lecture seule. 2. `syndic emails ingest --id` : catégorise et classe les pièces jointes
   (facture/relevé → `03_COMPTABILITE/<année>`, AG → `02_`, devis/contrat → `04_`) après SHA-256 et détection de doublon ;
   les pièces non identifiées vont en `05_HERMES/DOCUMENTS_A_VALIDER` (voir `syndic documents to-validate`).
3. `syndic emails draft-reply` : crée un **brouillon** (jamais un envoi). 4. Relire le brouillon dans Gmail.
5. En PROD_SAFE l'envoi est désactivé dans le code ; envoyer à la main depuis Gmail. En DEV, `syndic emails send --correlation --approved-by`
   écrit dans `data/dev/gmail/sent/` uniquement.

## Appel de fonds et règlements
1. `syndic accounting prepare-call --amount 1234,56 --period 2026-T1 --label ...` : répartition déterministe (centimes entiers, règle de
   `CONFIG.json`, arrondi documenté). L'opération reste `WAITING_APPROVAL`. 2. Contrôler `accounting show --key` (total = somme des parts).
3. `accounting notices` prépare les notifications (brouillons) ; validation humaine avant tout envoi.
4. `accounting reconcile --key --payments fichier.json` : PAID / PARTIAL / OVERPAID / UNPAID par lot. Les relevés bancaires sont fournis
   en lecture seule (intégration bancaire non choisie) ; aucun paiement n'est initié.
5. Aucune dépense, appel de fonds ou décision d'AG n'est validé par l'agent : ambiguïté juridique/comptable → décision humaine.

## Suivi
`syndic followup list|overdue|anomalies` ; `followup complete --key --by <nom>`. Les anomalies (résultat d'envoi incertain après crash,
reprise) exigent une vérification manuelle dans Gmail avant clôture.
