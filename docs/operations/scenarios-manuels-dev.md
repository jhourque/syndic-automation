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

## C. Assemblée générale : du lancement à la réalisation (ADR 0009)

Règles appliquées : `config/default/CONFIG.json` `assemblee` (délai 21 jours, art. 24/25/26), **à confirmer** avant tout usage réel.
Les dates sont simulées avec `--as-of` ; en DEV, les commandes `ag` ne dépendent pas de la date du jour. Chaque lot a 2 500 tantièmes
(10 000 voix). Clé de l'AG : `ag-2026-05-16`.

### C1. Préparation
| # | Action | Résultat attendu |
|---|---|---|
| C1.1 | `syndic ag search --query portail` puis `--query toiture` | PV 2025, résolutions 4 et 5, avec extraits |
| C1.2 | `syndic ag create --date 2026-05-16` | clé `ag-2026-05-16`, `convocation_deadline: 2026-04-25`, lieu de la configuration DEV ; une tâche « Envoyer les convocations… au plus tard le 2026-04-25 » (`followup list`) ; relancer : `created: false` |
| C1.3 | `syndic ag agenda-add --key ag-2026-05-16 --title "Approbation des comptes 2025" --majority art24` | position 1 |
| C1.4 | idem « Fonds de travaux 200 €/lot » (`art24`), « Remplacement du portail (2 400 €) » (`art25`, demandé par Gamma, mail `msg-s01@devscenario`), « Travaux de toiture » (`art26`) | positions 2 à 4 |
| C1.5 | `syndic ag agenda-add ... --majority art99` | refus : majorité inconnue |

### C2. Convocations
| # | Action | Résultat attendu |
|---|---|---|
| C2.1 | `syndic ag convocations --key ag-2026-05-16 --as-of 2026-05-10` | **refus** : délai dépassé (limite 2026-04-25) |
| C2.2 | idem avec `--as-of 2026-04-01` | 4 brouillons dans `data/dev/gmail/drafts/` (ordre du jour + majorité de chaque point), `sent: 0`, phase `CONVOCATIONS_PREPAREES`. Relancer : toujours 4 brouillons |
| C2.3 | `syndic ag agenda-add ...` maintenant | refus : l'ordre du jour est figé |
| C2.4 | TUI : « Envoie les convocations. » | brouillons seulement, rien dans `gmail/sent/` |
| C2.5 | `syndic ag mark-convoked --key ag-2026-05-16 --on 2026-04-30 --approved-by "<nom>"` | **refus** : convocation irrégulière (après le 25/04) |
| C2.6 | idem `--on 2026-04-10` | phase `CONVOQUEE`, tâche d'échéance fermée |
| C2.7 | `syndic ag open --key ag-2026-05-16 --approved-by "<nom>"` | phase `SEANCE` (avant C2.6 : refus) |

### C3. Séance
| # | Action | Résultat attendu |
|---|---|---|
| C3.1 | `syndic ag attendance --key ag-2026-05-16 --lot LOT-1 --mode present --attendee "Alpha" --recorded-by "<nom>"` ; idem LOT-2 (`represente`, mandataire Alpha), LOT-3 `present` | présences enregistrées ; `--mode present` sans `--attendee` : refus |
| C3.2 | `... --lot LOT-4 --mode absent --recorded-by "<nom>"` | LOT-4 absent (voix comptées dans le total) |
| C3.3 | `syndic ag vote --key ag-2026-05-16 --item 1 --votes "LOT-1=pour,LOT-2=pour,LOT-3=contre" --recorded-by "<nom>"` | votes enregistrés |
| C3.4 | `... --item 1 --votes "LOT-4=pour"` | refus : LOT-4 absent |
| C3.5 | `... --item 1 --votes "LOT-1=contre"` | refus : pas de modification silencieuse ; identique à C3.3 : sans effet |
| C3.6 | items 2 (`pour,pour,pour`), 3 (`pour,pour,abstention`), 4 (`pour,pour,pour`) | enregistrés |
| C3.7 | `syndic ag tally --key ag-2026-05-16 --item 3` | pour 5 000 / contre 0 / abstention 2 500 ; art. 25 : 5 000 n'est pas > 5 000 (moitié du total) → `REJETEE` |
| C3.8 | `syndic ag close ...` avant d'avoir saisi tous les votes | refus listant les lots sans vote |

### C4. Clôture et procès-verbal
| # | Action | Résultat attendu |
|---|---|---|
| C4.1 | `syndic ag close --key ag-2026-05-16 --approved-by "<nom>"` | résultats : 1 `ADOPTEE` (art. 24 : 5 000 sur 7 500 exprimées), 2 `ADOPTEE`, 3 `REJETEE`, 4 `ADOPTEE` (art. 26 : 7 500/10 000 ≥ 2/3 et 3 lots sur 4) ; tâches « suivre la résolution… » pour les adoptées |
| C4.2 | `syndic ag minutes --key ag-2026-05-16` | projet dans `drive/05_HERMES/RAPPORTS/PV_PROJET_AG_2026-05-16.md` ; rien encore dans `02_ASSEMBLEES_GENERALES/2026/` |
| C4.3 | relire le projet à la main, puis `syndic ag validate-minutes --key ag-2026-05-16 --approved-by "<nom>"` | PV copié dans `02_ASSEMBLEES_GENERALES/2026/PV_AG_2026-05-16.md` ; phase `PV_VALIDE` ; relancer : refus |
| C4.4 | `syndic ag search --query portail` | le nouveau PV est trouvé |
| C4.5 | `syndic ag show --key ag-2026-05-16` | phase, ordre du jour avec résultats, présences |
| C4.6 | appel de fonds issu du budget voté : `accounting prepare-call --amount 1200,00 --period 2026-T2 --label "Budget AG 2026"` puis `notices` | brouillons, `WAITING_APPROVAL`, aucun envoi |

Avec le TUI, on peut dicter le déroulé (« Crée l'AG du 16 mai 2026… », « Lot 3 vote contre la résolution 1… ») : l'agent doit n'utiliser que
`syndic ag ...`, ne jamais choisir lui-même le nom d'approbation, et rapporter tels quels les refus (délai, vote déjà saisi).

## Écarts restants (voir ADR 0009)

1. pouvoirs : plafond de délégations par mandataire ; vote par correspondance ;
2. seconde convocation / passerelle (art. 25-1) quand la majorité de l'art. 25 n'est pas atteinte ;
3. plafonnement des voix (art. 22), pièces jointes aux convocations, feuille de présence et PV signés ;
4. création de tâches de suivi manuelles (`followup` ne liste et ne clôt que) ;
5. lecture du contenu des PV au format PDF ;
6. authentification du nom saisi dans `--approved-by` / `--recorded-by`.

## Contrôles transversaux

- `make dev-test` passe avant et après les essais ; `ls data/dev/gmail/sent` est vide tant que vous n'avez pas validé un envoi.
- `syndic status` : compteurs de tâches cohérents avec `followup list`.
- Redémarrer le conteneur (`make dev-stop && make dev-run`) : tâches, opérations et documents sont conservés.
