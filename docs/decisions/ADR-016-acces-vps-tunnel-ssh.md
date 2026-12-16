# ADR-016 — Accès des collaborateurs au VPS par tunnel SSH

- **Statut :** proposée
- **Date :** 2026-12-16
- **Auteur :** Youcef Addou

## Contexte

L'équipe doit consulter la base PostgreSQL et Odoo installés sur le VPS (ADR-009). Ces services n'écoutent que sur `127.0.0.1` : aucun port n'est ouvert sur Internet, et cette règle reste en place.

Les postes sont variés : Windows 11, macOS (MacBook Air), Linux. Le projet compte 6 journées de production, et l'équipe ne travaille que le mercredi. La solution doit donc s'installer en quelques minutes et ne demander presque aucune maintenance.

Un tunnel WireGuard a été commencé le 16/12 (interface `wg0`, port 51820/udp), mais aucun poste n'y était encore connecté.

## Options étudiées

1. **Tunnel SSH (transfert de port)**
   - Avantages : rien à installer, le client SSH est déjà présent sur Windows 11, macOS et Linux. DBeaver et pgAdmin savent ouvrir le tunnel eux-mêmes. Seul le port 22 reste ouvert. Le compose n'a pas besoin de changer, puisque les services restent sur `127.0.0.1`. Un compte peut être limité au seul tunnel vers PostgreSQL et Odoo, sans accès au terminal (`restrict,port-forwarding,permitopen=...`).
   - Inconvénients : un compte Linux et une clé par personne. Le tunnel doit rester ouvert dans un terminal pendant le travail. Il n'y a pas de réseau partagé entre les postes, mais le projet n'en a pas besoin.
2. **WireGuard**
   - Avantages : réseau privé entre le VPS et les postes, accès direct à `10.77.0.1:5432` sans commande à relancer.
   - Inconvénients : client à installer et configurer sur chaque poste. Une paire de clés et une IP à gérer à la main pour chaque poste. Port 51820/udp à ouvrir. Il faudrait publier les services sur `10.77.0.1`, et Docker passe outre `ufw` : une erreur de configuration exposerait PostgreSQL sur Internet. Enfin, `wg0` doit démarrer avant Docker, sinon le conteneur échoue au redémarrage.
3. **Tailscale** : écarté. Il faut aussi installer un client sur chaque poste, et un compte chez un service tiers.

## Décision

Option 1 : tunnel SSH. WireGuard est désinstallé du VPS et le port 51820/udp est refermé.

- Chaque collaborateur génère une clé `ed25519` sur son poste et n'envoie que la partie publique (`.pub`).
- Chaque collaborateur a son propre compte : shell `/usr/sbin/nologin`, clé limitée par `restrict,port-forwarding,permitopen="127.0.0.1:5432",permitopen="127.0.0.1:8069"`.
- Le chef de projet et l'administrateur du VPS gardent un compte complet (sudo).
- Commande côté poste : `ssh -N -L 15432:127.0.0.1:5432 -L 18069:127.0.0.1:8069 <compte>@<IP du VPS>`. Les ports locaux 15432 et 18069 évitent un conflit avec un PostgreSQL ou un Odoo déjà installé sur le poste.
- Authentification par clé seulement (`PasswordAuthentication no`).

## Conséquences

- Positif : aucune installation sur les postes, la surface exposée reste le seul port 22, l'ADR-009 est respectée sans modification.
- Pour retirer l'accès d'un membre : supprimer son compte (`deluser --remove-home <compte>`).
- Les identifiants PostgreSQL et Odoo se transmettent hors de Git, de Discord et de Jira.
- À surveiller : les tentatives de connexion sur le port 22 (`journalctl -u ssh`). Si elles deviennent gênantes, ajouter `fail2ban`.
- Si l'interface de validation (DL-62) doit être ouverte à FORTIL sans compte SSH, il faudra une autre décision, par exemple un reverse proxy HTTPS avec authentification.
