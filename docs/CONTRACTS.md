# Contrats transverses — FinAll-Wallet

Ce document décrit les contrats communs aux modules backend `identity`, `wallet`,
`behavior` et aux clients qui intègrent l'API. Il distingue les comportements
déjà présents dans le dépôt des décisions ou branchements qui restent à faire.

## 1. Règles transverses

### Identifiants

- Utiliser des UUID version 4 pour les utilisateurs et les ressources qui
  l'exigent.
- `parse_strict_uuid4` accepte une valeur `UUID` ou une chaîne convertible en
  UUID, puis vérifie la version. Une valeur mal formée ou qui n'est pas v4
  provoque une réponse `401`.
- Appeler cette validation aux frontières de confiance; ne pas considérer un
  UUID fourni par le client comme une preuve d'ownership.

### Montants financiers

- Représenter les montants exclusivement en **millimes**, sous forme d'un
  `int` Python strict. Ne jamais convertir en `float` ni accepter des chaînes,
  des booléens ou des décimaux.
- Un montant d'opération doit être strictement positif. `bool` est rejeté même
  si Python le traite comme un sous-type de `int`.
- Un cumul journalier peut être égal à zéro; il doit rester un entier strict
  non négatif.
- Exemple : `15 000` millimes = `15.000 TND`.

### Environnements et base de données

- **Développement local avec SQLite :** la configuration lit `DATABASE_URL` et
  `TEST_DATABASE_URL` depuis l'environnement. Pour tenter SQLite, les deux URL
  peuvent être surchargées, par exemple `sqlite:///./finall_dev.db` et
  `sqlite:///./finall_test.db`. Le dépôt ne sélectionne toutefois pas SQLite
  par défaut et sa compatibilité avec tous les modèles/migrations n'est pas
  établie par le code inspecté; valider les tests et migrations avant d'en faire
  un environnement de référence.
- **Cible PostgreSQL :** Docker Compose fournit `postgres:16-alpine`. Le
  `.env.example` et les valeurs par défaut de `settings` utilisent déjà des URL
  PostgreSQL pour l'application et les tests, y compris en développement.
- Ne pas supposer que changer `APP_ENV` change le moteur de base : seul le
  contenu des URL `DATABASE_URL` et `TEST_DATABASE_URL` détermine la connexion.

## 2. Authentification et autorisations

### Authentification Bearer

Pour les routes qui déclarent les dépendances d'authentification, envoyer :

```http
Authorization: Bearer <token>
```

Le schéma Bearer est configuré sans erreur automatique; la dépendance de
sécurité renvoie `401` si les identifiants sont absents ou si le token est
invalide. Les JWT sont signés en `HS256`. Le décodage vérifie la signature et
l'expiration, puis exige le type attendu (`access` pour l'authentification) et
un `sub` valide en UUID v4. Les tokens d'accès ont une durée configurée par
`JWT_ACCESS_EXPIRE_MINUTES` (20 minutes par défaut).

### Claims et `jti`

- Les claims `sub`, `type`, `iat` et `exp` sont émis par les fonctions de
  création de token et ne peuvent pas être remplacés par `extra_claims`.
- Le claim `jti` **n'est actuellement ni émis obligatoirement, ni validé, ni
  comparé à un registre de révocation** par `decode_token`. Sa présence dans
  un token ne fournit donc pas de garantie anti-rejeu ou de révocation. Si le
  module `identity` en a besoin, ajouter explicitement son émission et sa
  validation persistante avant de documenter cette garantie.
- Les claims `role` (chaîne) et `roles` (liste de chaînes) sont lus par
  `require_roles`. Les valeurs sont normalisées en majuscules et espaces
  périphériques retirés avant comparaison.

### Contrôle d'accès par rôle

Les routes doivent déclarer explicitement `Depends(require_roles(...))` avec
les rôles autorisés, par exemple `ADMIN` ou `CLIENT`. Une route qui n'ajoute pas
la dépendance n'est pas protégée par un contrôle global de rôle dans
`main.py`. `require_roles` compare l'intersection des rôles du token et des
rôles autorisés; en l'absence de correspondance, la réponse est `403`.

## 3. Garde-fous financiers et ownership

Le module `finance_guard` sépare deux contrôles indépendants. Les plafonds par
défaut viennent de `settings` et sont configurables avec
`DEFAULT_TX_LIMIT_MILLIMES` et `DEFAULT_DAILY_LIMIT_MILLIMES`.

| Contrôle | Défaut | Règle |
| --- | ---: | --- |
| Par transaction | `1 000 000` millimes | Rejeter si le montant est supérieur au plafond unitaire. |
| Cumul journalier | `3 000 000` millimes | Rejeter si `dépensé aujourd'hui + montant` dépasse le plafond du jour. |

Les plafonds sont inclusifs : une opération exactement égale au plafond passe
ce contrôle. `enforce_transaction_limits` applique d'abord le contrôle unitaire,
puis le contrôle journalier. Les deux vérifient les montants entiers stricts;
le cumul doit être un entier non négatif et les plafonds des entiers positifs.
Un dépassement ou un montant mal typé renvoie `422`.

Avant de lire ou modifier un portefeuille, `assert_wallet_ownership` valide
les deux identifiants comme UUID v4. L'accès est accordé au propriétaire ou à
un acteur portant le rôle `ADMIN` (comparaison insensible à la casse); sinon,
la réponse est `403`. L'UUID invalide suit le contrat de
`parse_strict_uuid4` et renvoie `401`.

### Scoring de risque

`assess_transaction_risk` retourne un `RiskAssessment` avec un score entier
borné entre 0 et 100, un niveau (`LOW`, `MEDIUM`, `HIGH`), une action
(`ALLOW`, `STEP_UP_OR_REVIEW`, `BLOCK`) et les raisons associées. Il valide
l'opération via `validate_millimes_amount` et lit les deux plafonds courants
depuis `settings`.

Le barème déterministe ajoute les points suivants pour chaque signal :

| Signal | Points |
| --- | ---: |
| Montant ou cumul prévisionnel à au moins 50 % du plafond correspondant | `+10` |
| Montant ou cumul prévisionnel à au moins 80 % du plafond correspondant | `+25` (remplace `+10`) |
| Montant ou cumul prévisionnel supérieur au plafond correspondant | `+60` (remplace les autres points de ce ratio) |
| 5 à 9 opérations récentes | `+20` |
| 10 opérations récentes ou plus | `+35` (remplace `+20`) |
| Nouveau bénéficiaire | `+15` |
| Contexte inhabituel signalé | `+15` |

Le score est plafonné à 100. `LOW` (moins de 25) entraîne `ALLOW`, `MEDIUM`
(25 à 59) entraîne `STEP_UP_OR_REVIEW`, et `HIGH` (60 ou plus) entraîne
`BLOCK`. Si aucun signal n'est actif, la liste `reasons` indique qu'aucun
signal significatif n'a été détecté. Ce barème est une heuristique explicable,
pas un modèle calibré ni un remplacement de `finance_guard` : les routes
doivent également appliquer les limites métier, puis faire respecter l'action
du score avant tout effet financier.

## 4. Idempotence des opérations

Pour une mutation qui doit pouvoir être rejouée sans répéter ses effets,
transmettre l'en-tête :

```http
Idempotency-Key: <clé>
```

Le middleware CORS autorise cet en-tête. Le module `IdempotencyManager` valide
une clé non vide de 1 à 128 caractères ASCII parmi lettres, chiffres, `.`, `_`,
`:`, `-`. La clé est isolée par `(actor_id, endpoint, idempotency_key)`;
l'identifiant de l'acteur doit être un UUID v4.

Le payload est sérialisé en JSON avec les clés triées (`sort_keys=True`), sans
espaces superflus, puis haché en SHA-256. Pour une même clé et un même payload,
`execute(...)` renvoie la réponse mémorisée avec `replay=True` sans rappeler
l'opération. Si le payload diffère, il lève `409` avec le détail
`Conflit de clé d'idempotence`.

Le gestionnaire protège les réservations concurrentes d'une même clé dans un
processus : une requête attend l'opération en cours, puis réutilise sa réponse
si elle réussit. En cas d'échec de l'opération, l'enregistrement en attente est
retiré et une nouvelle tentative peut l'exécuter.

**Limites actuelles :** les enregistrements sont en mémoire, propres à
l'instance du gestionnaire et sans expiration. Ils ne sont pas partagés entre
processus ou réplicas et sont perdus au redémarrage. `main.py` n'instancie ni
n'intègre le gestionnaire aux routes : chaque module doit l'appeler, partager
la même instance dans son processus et remplacer ce stockage par Redis ou
PostgreSQL avant de compter sur l'idempotence en déploiement multi-instance.

## 5. Codes HTTP

| Code | Signification dans les contrats transverses |
| ---: | --- |
| `401` | Authentification manquante/invalide, token rejeté ou identifiant qui ne respecte pas le contrat UUID v4. |
| `403` | Rôle insuffisant ou accès au portefeuille refusé après vérification d'ownership. |
| `409` | Même clé d'idempotence réutilisée avec un payload différent. |
| `422` | Montant, plafond, cumul, clé ou autre entrée non conforme. |
| `429` | Limite de requêtes dépassée : `RATE_LIMIT_PER_MINUTE` requêtes par IP sur une fenêtre de 60 secondes (120 par défaut). |
| `500` | Erreur non gérée; l'application journalise l'exception et renvoie un détail générique. |

Les erreurs d'authentification, d'autorisation, de validation et de conflit ne
doivent pas être transformées en réponses de succès par les modules métiers.

## 6. Checklist d'intégration

### Pour chaque module (`identity`, `wallet`, `behavior`)

- [ ] Ajouter le routeur au point de branchement correspondant dans
  `backend/app/main.py`; les exemples actuels y sont commentés.
- [ ] Déclarer explicitement les dépendances Bearer et `require_roles` sur
  chaque route protégée; appliquer le principe du moindre privilège.
- [ ] Valider les identifiants avec `parse_strict_uuid4` et ne pas assimiler
  authentification à ownership.
- [ ] Pour les opérations wallet, valider le propriétaire avec
  `assert_wallet_ownership`, puis contrôler le montant avec le garde-fou
  pertinent avant tout effet financier.
- [ ] Stocker et calculer les montants en millimes stricts, sans float, dans
  les schémas, règles métier et colonnes de base.
- [ ] Choisir explicitement si une mutation exige `Idempotency-Key`; pour les
  mutations idempotentes, partager le gestionnaire du processus et passer
  l'acteur, l'endpoint, la clé, le payload complet et l'opération à `execute`.
- [ ] Traiter `replay=True` comme la réponse enregistrée et ne pas répéter les
  notifications ou autres effets externes.
- [ ] Pour un déploiement multi-worker/réplica, déplacer les enregistrements
  d'idempotence dans un stockage partagé avec une stratégie d'expiration.
- [ ] Ajouter des tests pour les rôles, l'ownership, les limites, les conflits
  d'idempotence et les erreurs HTTP propres à chaque route.

### Pour l'intégration et l'exploitation

- [ ] Configurer `JWT_SECRET_KEY` avec au moins 32 caractères hors développement
  et ne jamais utiliser les valeurs de démonstration en production.
- [ ] Configurer `DATABASE_URL` et `TEST_DATABASE_URL` de façon cohérente avec
  le moteur effectivement utilisé; PostgreSQL 16 est la cible Compose du dépôt.
- [ ] Conserver les en-têtes `Authorization`, `Content-Type` et
  `Idempotency-Key` autorisés dans CORS pour les clients concernés.
- [ ] Documenter séparément tout futur support du `jti`, de la révocation JWT,
  du stockage distribué d'idempotence ou de SQLite validé.

## 7. Backend et financial-intelligence

Les deux composants ont des responsabilités distinctes : `backend/` fournit
les garde-fous transactionnels et le moteur `assess_transaction_risk`;
`financial-intelligence/` fournit l'évaluation métier détaillée via
`scoring.service.assess_intelligence(AssessmentRequest)`. Le pont
`backend.app.core.intelligence_bridge.evaluate_financial_operation_with_guard`
valide d'abord les millimes, exécute le scoring de risque et, si un
`FinancialProfile` et un `AssessmentContext` sont fournis, construit la requête
Pydantic attendue par le service et retourne les deux évaluations. Si aucun
historique n'est fourni, il utilise un `FinancialHistory` vide : cela représente
des données non observées, pas un historique financier à zéro.

Le pont charge `scoring.schemas` et `scoring.service` depuis le dossier
`financial-intelligence` ajouté au chemin d'import. `financial-intelligence/conftest.py`
ajoute ce chemin une seule fois pour les tests du sous-projet. Depuis la racine
du dépôt, la suite combinée s'exécute avec :

```powershell
python -m pytest -v
```

Le pont est un appel Python en processus; il ne démarre pas ni ne requiert
l'API HTTP indépendante du sous-projet.
