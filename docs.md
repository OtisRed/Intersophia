# Intersophia

- The static FAQ is published from `main` to `intersophia.pl` and from `smoke` to `dev.intersophia.pl`.
- The GitHub Pages redirect is published separately from `pages-redirect`.
- [Candidate flow and staging setup](docs/staging-accounts.md)

## Application structure

- The frontend lives in `frontend/`, including the public entry page, assets and Flask templates. Nginx serves the public assets and Flask renders the member panel. Reusable templates live under `frontend/templates/components/`, and browser components for the FAQ and annotations live under `frontend/assets/js/components/`.
- `backend/membership.py` contains the Flask application. The root `membership.py` re-exports its factory for the installed service and CLI. The Flask entry point dispatches the existing panel URL to `backend/profiles.py`, `backend/topics.py` and `backend/annotations.py`. Session and CSRF helpers live in `backend/member_session.py`, and invitation rules in `backend/invitations.py`.
- `database/` contains the SQLite connection lifecycle, the current schema and queries for accounts and invitations. Profiles, topics and annotations still have SQL in their respective feature modules. The current `init-db` command loads `database/schema.sql`, with no change to the live database path or schema.
