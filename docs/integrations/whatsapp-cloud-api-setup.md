# WhatsApp Cloud API : créer l'application Meta, pas à pas

But : obtenir les quatre valeurs dont le service sales a besoin, faire approuver les deux messages, et brancher
le webhook. Les menus de Meta changent souvent : si un libellé diffère, cherchez le même mot dans la page.

| Variable (service sales) | Ce que c'est |
|---|---|
| `WHATSAPP_PHONE_NUMBER_ID` | identifiant du numéro d'envoi (pas le numéro) |
| `WHATSAPP_ACCESS_TOKEN` | jeton d'accès à l'API |
| `WHATSAPP_APP_SECRET` | clé secrète de l'application, signe les réponses reçues |
| `WHATSAPP_VERIFY_TOKEN` | mot de passe de votre choix, vérifie l'adresse du webhook |

Les modèles `gnango_optin` et `gnango_news` ont leurs textes dans `whatsapp-consent-template.md`.

## 0. Avant de commencer

- Un compte Facebook personnel (il sert de connexion à Meta).
- Un **numéro dédié à Gnango** qui peut recevoir un SMS ou un appel, et qui n'est **pas** déjà inscrit sur
  l'application WhatsApp ou WhatsApp Business. Un numéro déjà inscrit doit d'abord être supprimé de l'application.
- Pour la production : les papiers de l'entreprise (nom légal, adresse, site) pour la vérification.
- Pour tester tout de suite, Meta fournit un **numéro de test** : vous pouvez sauter l'étape 4 et revenir au vôtre
  plus tard.

## 1. Compte développeur et portefeuille Business

1. Ouvrez developers.facebook.com, « Commencer », acceptez les conditions, vérifiez votre e-mail et votre téléphone.
2. Ouvrez business.facebook.com et créez un **portefeuille Business** (nom de l'entreprise, votre nom, e-mail pro).
   Si vous en avez déjà un, gardez-le.

## 2. Créer l'application

1. developers.facebook.com, « Mes applications », « Créer une application ».
2. Cas d'usage : **Se connecter avec WhatsApp / Connect with customers through WhatsApp** (selon la version, type
   d'application **Business**).
3. Nom : `Gnango`. E-mail de contact. Rattachez-la au portefeuille Business de l'étape 1.
4. Créer. Dans le tableau de bord, ajoutez le produit **WhatsApp** si ce n'est pas déjà fait.

## 3. Récupérer l'App Secret

Paramètres de l'application, **Général** : « Clé secrète de l'application », « Afficher » (mot de passe demandé).
C'est `WHATSAPP_APP_SECRET`. Ne la partagez jamais, ne la commitez pas.

## 4. Numéro d'envoi et identifiant

1. WhatsApp, **Configuration de l'API / API Setup**.
2. En haut, Meta propose un **numéro de test** et son « Phone number ID » : parfait pour essayer.
3. Pour votre vrai numéro : « Ajouter un numéro de téléphone », nom d'affichage (par exemple `Gnango`), catégorie,
   puis code reçu par SMS ou appel. Le nom d'affichage est relu par Meta.
4. Copiez le **Phone number ID** : c'est `WHATSAPP_PHONE_NUMBER_ID`.
5. Avec le numéro de test, ajoutez vos destinataires de test (par exemple +33 6 77 90 74 33) dans « À » puis
   « Gérer la liste des numéros ». Chacun confirme par un code. Seuls ces numéros reçoivent des messages tant que
   l'application n'est pas en production.

## 5. Le jeton d'accès

- **Pour essayer** : le jeton temporaire de la page « Configuration de l'API » (24 h).
- **Pour durer** : Business Settings, Utilisateurs, **Utilisateurs système**, « Ajouter » (rôle Admin). Puis
  « Ajouter des actifs » : votre application avec le contrôle total. « Générer un jeton » : choisissez l'application,
  durée **Jamais** (ou 60 jours), autorisations `whatsapp_business_messaging` et `whatsapp_business_management`.
  C'est `WHATSAPP_ACCESS_TOKEN`. Il ne s'affiche qu'une fois : copiez-le tout de suite.

## 6. Créer et faire approuver les deux messages

WhatsApp Manager, **Modèles de message**, « Créer un modèle ».

1. `gnango_optin` : copiez le corps, le pied de page et les deux boutons « réponse rapide » depuis
   `whatsapp-consent-template.md`. Langues : français et anglais. Exemple de variable `{{1}}` : `Boutique Awa`.
2. `gnango_news` : même méthode, trois variables (boutique, produit, lien). Exemples : `Boutique Awa`, `Wax Vlisco`,
   `https://exemple.com/p/...`.
3. Meta choisit la catégorie (probablement **Marketing**) et répond en quelques minutes à quelques heures. Attendez
   **Approuvé** : un modèle en attente ou refusé fait échouer l'envoi.
4. Les noms doivent être exactement `gnango_optin` et `gnango_news`, sinon changez
   `WHATSAPP_OPTIN_TEMPLATE` et `WHATSAPP_NEWS_TEMPLATE`.

## 7. Le webhook (recevoir « Oui », « Non » et STOP)

Meta doit joindre votre API par une adresse **HTTPS publique** : `https://<votre-domaine>/api/v1/public/webhooks/whatsapp`.

- **En local** : lancez un tunnel (Cloudflare Tunnel ou ngrok) vers le port 5173 ou 8005 et prenez l'adresse
  fournie. Elle change à chaque lancement avec la version gratuite.
- **En production** : le domaine de l'API, avec la règle du passerelle pour `/public/*`.

Puis dans Meta : WhatsApp, **Configuration**, Webhook, « Modifier » :
1. URL de rappel : l'adresse ci-dessus.
2. Jeton de vérification : le texte que vous avez choisi (`WHATSAPP_VERIFY_TOKEN`). Il doit être déjà configuré
   côté Gnango, car Meta teste l'adresse au moment de l'enregistrement.
3. « Vérifier et enregistrer ».
4. « Gérer » et abonnez-vous au champ **messages**.

## 8. Configurer Gnango

Dans l'environnement du service sales (jamais dans le dépôt) :

```
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_ACCESS_TOKEN=...
WHATSAPP_APP_SECRET=...
WHATSAPP_VERIFY_TOKEN=...
PUBLIC_API_URL=https://<domaine public de l'API>   # aperçu des liens dans les annonces
```

Redémarrez sales (api et worker). En production, ces valeurs vont dans le coffre (Vault), pas dans un fichier.

## 9. Tester

1. Fiche d'un client dont le numéro est dans la liste de test, « Demander son accord » : le message arrive.
2. Répondre « Oui, j'accepte » : la fiche passe à « Accepté » (source : réponse sur WhatsApp). Sans webhook,
   la fiche reste à « Demande envoyée ».
3. Publication d'un produit, « Envoyer aux clients » : le client qui a accepté reçoit l'annonce.
4. Répondre STOP : le client passe à « Arrêté (STOP) » dans toutes les boutiques.

## 10. Passer en production

- **Vérification de l'entreprise** (Business Settings, Centre de sécurité) : documents légaux, quelques jours.
- Application en mode **Live** (bascule en haut du tableau de bord), avec une politique de confidentialité en ligne.
- Moyen de paiement ajouté dans WhatsApp Manager : les conversations Marketing sont facturées par message.
- Le nombre de destinataires par jour est limité au départ (palier de 250 contacts), puis il monte avec la qualité.

## Si ça ne marche pas

| Symptôme | Cause probable |
|---|---|
| `502 WHATSAPP_UNAVAILABLE` | une des variables manque, ou sales n'a pas été redémarré |
| Le message n'arrive pas | modèle non approuvé, numéro absent de la liste de test, jeton expiré (24 h) |
| Meta refuse l'adresse du webhook | adresse non publique ou sans HTTPS, jeton de vérification différent |
| Réponses jamais prises en compte | champ **messages** non abonné, ou `WHATSAPP_APP_SECRET` incorrect (signature refusée) |
