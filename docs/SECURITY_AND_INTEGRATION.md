# Guide Sécurité & Intégration — FinAll-Wallet

## 1. Workflow Git
- Ne jamais pousser directement sur \main\ ou \develop\.
- Créer une branche dédiée depuis \develop\ : \git checkout -b feat/<module>\.
- Travailler uniquement dans son dossier :
  - \ackend/app/modules/identity/\
  - \ackend/app/modules/wallet/\
  - \ackend/app/modules/behavior/\
  - \rontend/\

## 2. Gestion des Secrets
- Ne jamais commiter de mots de passe, clés API ou secrets JWT.
- Utiliser \.env\ en local et documenter toute nouvelle variable dans \.env.example\.

## 3. Contrats de Données (Non négociables)
- **Identifiants :** UUID v4 uniquement.
- **Montants :** entiers \BIGINT\ / \int\ en **millimes** (ex: \15000\ = \15.000 TND\). Jamais de \loat\.
- **Base de données :** importer \Base\ depuis \ackend/app/db/base.py\ et \get_db\ depuis \ackend/app/db/session.py\.

## 4. Intégration API
- Exposer un seul objet \outer = APIRouter()\ dans \ackend/app/modules/<module>/router.py\.
- Valider toutes les entrées avec Pydantic et ne jamais exposer de stacktrace dans les erreurs HTTP.
