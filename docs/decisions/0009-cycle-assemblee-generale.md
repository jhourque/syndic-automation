# ADR 0009 — Cycle d'assemblée générale

Statut : acceptée (règles juridiques à confirmer par l'administrateur).

## Contexte
Seule la recherche dans les PV existait. Le cahier des charges interdit toute décision d'AG autonome et tout envoi sans validation humaine.

## Décision
- État persisté en SQLite (migration `0002_assemblees.sql` : `assemblies`, `agenda_items`, `attendance`, `votes`). Phases :
  `PREPARATION → CONVOCATIONS_PREPAREES → CONVOQUEE → SEANCE → CLOTUREE → PV_VALIDE`.
- Les règles juridiques (délai de convocation, quorum, majorités art. 24/25/26) sont **dans `CONFIG.json` `assemblee`**, pré-remplies et
  marquées « à confirmer » ; le code (`services/assembly.py`, entiers uniquement) ne contient aucune règle en dur. Sans configuration valide, la CLI refuse.
- Convocations : brouillons uniquement. La date réelle d'envoi est **déclarée par un humain** (`mark-convoked`) et contrôlée contre le délai : hors délai, refus (l'AG se reporte).
- Un vote enregistré ne se modifie pas silencieusement ; les présences conditionnent les votes ; la clôture exige présences et votes complets.
- Un résultat est « calculé » ; il ne devient une décision qu'à la validation du PV (`validate-minutes`, nom obligatoire, audit). Le projet est écrit dans
  `05_HERMES/RAPPORTS/`, le PV définitif copié dans `02_ASSEMBLEES_GENERALES/<année>/` sans jamais écraser.

## Limites
Pas de gestion des pouvoirs (plafond par mandataire), des votes par correspondance, de seconde convocation / passerelle (art. 25-1), de la répartition
des voix plafonnée (art. 22), des pièces jointes aux convocations, ni de la signature du PV. Nombre de voix = tantièmes (obligatoires pour voter).
Le nom saisi dans `--approved-by` / `--recorded-by` n'est pas authentifié (même limite que l'envoi d'emails).
