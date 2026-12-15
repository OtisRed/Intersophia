# Intersophia

- The static FAQ is published from `main` to `intersophia.pl` and from `smoke` to `dev.intersophia.pl`.
- The GitHub Pages redirect is published separately from `pages-redirect`.
- [Candidate flow and staging setup](docs/staging-accounts.md)
- [Account closure and anonymisation](docs/account-closure.md)

## Application structure

- The frontend lives in `frontend/`, including the public entry page, assets and Flask templates. Nginx serves the public assets and Flask renders the member panel. Reusable templates live under `frontend/templates/components/`, and browser components for the FAQ and annotations live under `frontend/assets/js/components/`.
- `backend/membership.py` contains the Flask application. The root `membership.py` re-exports its factory for the installed service and CLI. The app factory registers the accounts, panel, profiles, topics and annotations Blueprints. `backend/accounts.py` owns the login, invitation and logout routes. `backend/panel.py` owns `/panel` and dispatches its existing query-string views to the named endpoints registered by profiles, topics and annotations. Session and CSRF helpers live in `backend/member_session.py`, and invitation rules in `backend/invitations.py`.
- `database/` contains the SQLite connection lifecycle, queries by feature and ordered migrations for SQLite and PostgreSQL. `init-db` selects the engine from service configuration and records the version for that engine. The SQLite transfer path is in `database/transfer.py`.

### Status records

`database/statuses.py` defines the text values shared by the repositories and the application. Closure, invitation revocation and topic publication records retain the actor and timestamp of the action. Topic visibility stores only hidden or deleted; the visible and published lists derive their status from visibility and publication. Invitation status resolves in this order: used, revoked, expired, active. The revocation trigger also expires the link. Annotation publication tracks the GitHub request independently of discussion closure. Only failed requests can reserve a new key, and a response can update only the pending request for its own key.
