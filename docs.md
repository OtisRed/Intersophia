# Intersophia

- The static FAQ is published from `main` to `intersophia.pl` and from `smoke` to `dev.intersophia.pl`.
- The GitHub Pages redirect is published separately from `pages-redirect`.
- [Candidate flow and staging setup](docs/staging-accounts.md)

## Application structure

- The frontend lives in `frontend/`, including the public entry page, assets and Flask templates. Nginx serves the public assets and Flask renders the member panel.
- `backend/membership.py` contains the Flask application. The root `membership.py` re-exports its factory for the installed service and CLI. It handles HTTP, templates, sessions and CLI commands. Invitation rules live in `backend/invitations.py`, which also handles transaction boundaries for member actions.
- `database/` contains the SQLite connection lifecycle, the current schema and queries for accounts and invitations. The remaining feature queries still live in `backend/membership.py`. The current `init-db` command loads `database/schema.sql`, with no change to the live database path or schema.
