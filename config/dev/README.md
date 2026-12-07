Configuration DEV : surcharges de `config/default/`, **chargées uniquement en mode `DEV`**. Aucune donnée réelle.

- `COPROPRIETE.json` : « Résidence des Tilleuls », 4 lots fictifs de 2 500 tantièmes, emails en `@example.invalid`
  (domaine réservé, injoignable) pour les brouillons simulés.
- `CONFIG.json` : appels de fonds trimestriels.

Priorité (la plus forte en dernier) : `config/default` → `config/dev` → `data/dev/config/default` → `data/dev/config/dev`
(ces deux derniers, hors Git, pour tester vos propres valeurs). Après modification : `make build && make dev-stop && make dev-run`.
