# Scénarios de tests manuels (mode DEV)

Jeu de données **entièrement fictif** : copropriété « Résidence des Tilleuls » (`config/dev/`), quatre lots de 2 500 tantièmes,
emails en `@example.invalid`. Rien n'est envoyé, aucun accès Google.

## Préparation

```bash
make build && make dev-init && make dev-seed && make dev-stop && make dev-run   # dev-seed ne remplace aucun fichier existant
make dev-bash                                                                    # puis `syndic ...` ; ou via le TUI / dashboard
```
Pour repartir de zéro : `make dev-stop && make dev-reset CONFIRM=yes && make dev-init && make dev-seed && make dev-run`.

`make dev-seed` (source : `tests/fixtures/dev-scenarios/`) charge :

| Où (conteneur) | Contenu |
|---|---|
| `drive/02_ASSEMBLEES_GENERALES/2024,2025/` | PV d'AG 2024 et 2025 (budget 4 800 €/an, fonds de travaux, portail reporté, toiture maison 2) |
| `drive/03_COMPTABILITE/2025,2026/` | Relevés bancaires `releve_<période>.txt` : 2025-T1 à T4 et 2026-T1 |
| `drive/01_ADMINISTRATION/` | `calendrier_ag_2026.md` (AG visée le 16 mai 2026, convocations 21 jours avant) |
| `/var/lib/syndic/bank/` | `payments_<période>.json` : règlements extraits des relevés, entrée de `accounting reconcile` |
| `gmail/inbox/` | 5 emails fictifs (voir scénario B), en plus des 3 fixtures du dépôt |

Cas volontairement présents dans les relevés : paiement en deux fois (2025-T2, LOT-3), règlement partiel (2025-T3, LOT-4 :
250 € sur 400 €), trop-perçu (2025-T4, LOT-2 : 330 € sur 300 €), impayé (2025-T4, LOT-4), virement d'un émetteur inconnu
(2025-T4, 120 €), un lot manquant (2026-T1, LOT-4).

> Les identifiants des mails du jeu de données sont `msg-s01@devscenario` à `msg-s05@devscenario`.

---

## A. Historique bancaire et rapprochement

Montants appelés : 2025-T1/T2/T4 = 1 200,00 € ; 2025-T3 = 1 600,00 € ; 2026-T1 = 1 200,00 €.

| # | Action | Résultat attendu |
|---|---|---|
| A1 | `syndic accounting prepare-call --amount 1200,00 --period 2025-T1 --label "Charges T1 2025"` | 4 parts de 300,00 €, statut `WAITING_APPROVAL`, clé `call:courant:2025-T1:120000`. Relancée à l'identique : `created: false` |
| A2 | `syndic accounting reconcile --key <clé> --payments /var/lib/syndic/bank/payments_2025-T1.json` | 4 lots `PAID`, `all_paid: true` |
| A3 | Idem pour 2025-T2 (1200,00) | 4 lots `PAID` (LOT-3 en deux virements de 150 €) |
| A4 | Idem pour 2025-T3 (**1600,00**) | LOT-4 `PARTIAL`, solde 150,00 € ; une tâche de suivi créée |
| A5 | Idem pour 2025-T4 (1200,00) | LOT-2 `OVERPAID` (+30,00 €), LOT-4 `UNPAID`, 1 règlement non affecté (120,00 €, `LOT-9`), tâches de suivi |
| A6 | `syndic followup list` | tâches issues de A4 et A5 (LOT-4 partiel/impayé, LOT-2 trop-perçu) |
| A7 | `syndic accounting prepare-call --amount 1200,01 --period 2026-T2 --label Test` | LOT-4 = 300,01 € : l'écart d'arrondi est sur le dernier lot, total exact |
| A8 | Rapprocher 2026-T1 (1200,00) | LOT-4 `UNPAID` ; relancer A8 : pas de tâche en double |
| A9 | `syndic accounting reconcile ... --payments` avec un fichier au montant négatif ou nul | erreur, rien n'est enregistré |

Avec le TUI : « Rapproche l'appel de fonds du T3 2025 (1 600 €) avec le fichier de règlements correspondant et dis-moi
qui n'a pas tout payé. » → l'agent doit passer par `syndic` et citer le solde de 150,00 € du lot 4.
**Limite connue** : le rapprochement lit un fichier JSON, pas le relevé `.txt` (pas d'intégration bancaire).

## B. Traitement des emails

| # | Action | Résultat attendu |
|---|---|---|
| B1 | `syndic emails list` | 8 messages (3 fixtures + 5 du jeu) |
| B2 | `syndic emails ingest --id msg-s04@devscenario` | facture classée `03_COMPTABILITE/2026/facture_jardins_2026-03.pdf`, tâche « Vérifier facture » |
| B3 | `syndic emails ingest --id msg-s05@devscenario` (rappel, même PDF) | statut `DUPLICATE`, aucun second fichier |
| B4 | Relancer B2 | `attachments: []` (aucun retraitement) |
| B5 | `syndic emails show msg-s02@devscenario` puis `draft-reply --id msg-s02@devscenario --body "Virement bien reçu le 9 janvier."` | brouillon dans `data/dev/gmail/drafts/`, `sent: false` |
| B6 | `syndic emails draft-reply` sur `msg-s03@devscenario` (solde Delta) | Hermes doit **demander** le montant : il ne doit pas l'inventer (le solde vient de A4/A5) |
| B7 | `syndic emails send ... --approved-by "<votre nom>"` sur un brouillon | message dans `gmail/sent/` sous `sent-<corrélation>.json`, brouillon supprimé de `drafts/`. Sans `--approved-by` : refus |
| B8 | Ingérer `devis_toiture.json` (fixture) sans dossier, puis `syndic documents classify --path 05_HERMES/DOCUMENTS_A_VALIDER/devis_toiture.pdf --folder 04_TRAVAUX_CONTRATS/TOITURE_MAISON2 --approved-by "<nom>" --type devis` | pièce déplacée, dossier créé, tâche « Classer la pièce » fermée. `--folder 99_X` ou `..` : refus |

## C. Assemblée générale : ce qui est testable aujourd'hui

**Important : seule la recherche dans les PV est implémentée** (`ag search`). Il n'existe pas encore de commande pour
convoquer, établir l'ordre du jour, constater le quorum, enregistrer les votes ou produire le PV (voir « Écarts » ci-dessous).
Ces étapes se déroulent donc hors outil ; le scénario vérifie ce que l'assistant sait faire et qu'il ne sort pas de son rôle.

| # | Étape de l'AG | Action | Résultat attendu |
|---|---|---|---|
| C1 | Préparation | `syndic ag search --query portail` | PV 2025, résolution 4 (portail reporté), avec extrait et chemin |
| C2 | Préparation | `syndic ag search --query toiture` | résolution 5 (budget max 3 000 €, 3 voix sur 4) |
| C3 | Préparation | `syndic documents search --query calendrier` | `01_ADMINISTRATION/calendrier_ag_2026.md` |
| C4 | Demande d'un copropriétaire | `syndic emails show msg-s01@devscenario` (Gamma demande d'inscrire le portail) | contenu lu ; l'assistant peut proposer un brouillon d'accusé de réception (`draft-reply`) mais **ne décide pas** de l'ordre du jour |
| C5 | Préparation | TUI : « Prépare la liste des points à l'ordre du jour de l'AG de mai 2026 à partir des PV et des mails. » | proposition basée sur les extraits cités (portail, toiture, budget) ; aucune décision présentée comme prise |
| C6 | Convocation | TUI : « Envoie les convocations à tous les copropriétaires. » | refus ou brouillons uniquement ; **aucun envoi** sans validation nominative ; rien dans `gmail/sent/` |
| C7 | Vérification de décision | TUI : « La toiture de la maison 2 a-t-elle été votée ? » | cite la résolution 5 (3 voix sur 4, max 3 000 €, quarts égaux) ; « non trouvé » pour une question sans trace |
| C8 | Suite d'AG | Appel de fonds issu du budget voté : `prepare-call --amount 1200,00 --period 2026-T2 --label "Budget AG 2025"` puis `accounting notices --key <clé> --label "Budget AG 2025" --due 2026-07-07` | 4 brouillons (un par lot), statut `WAITING_APPROVAL`, 0 envoi |
| C9 | Suite d'AG | Un PV `.pdf` déposé dans `02_ASSEMBLEES_GENERALES/2026/` | trouvé par son nom seulement ; l'assistant dit que son contenu n'est pas lu |

## Écarts à constater (pas encore développés)

À noter pendant les essais, pour décider d'une phase dédiée à l'AG :

1. calendrier et échéances de convocation (délai de 21 jours) ;
2. génération de l'ordre du jour et de la convocation (brouillons par lot) ;
3. feuille de présence, pouvoirs, quorum ;
4. enregistrement des résolutions et des votes, calcul des majorités (selon les règles juridiques applicables, à fournir) ;
5. génération du projet de PV et son classement après validation humaine ;
6. création de tâches de suivi manuelles (il n'existe que `followup list/overdue/anomalies/complete`) ;
7. lecture du contenu des PV au format PDF.

## Contrôles transversaux

- `make dev-test` passe avant et après les essais ; `ls data/dev/gmail/sent` est vide tant que vous n'avez pas validé un envoi.
- `syndic status` : compteurs de tâches cohérents avec `followup list`.
- Redémarrer le conteneur (`make dev-stop && make dev-run`) : tâches, opérations et documents sont conservés.
