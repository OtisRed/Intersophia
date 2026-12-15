# Staging member flow

The application gives invited users basic member access when they log in. The first visit shows a placeholder for community rules and a “Rozumiem” button. This only dismisses the welcome screen. There is no declaration submission or approval. After the welcome step a member can generate a 48-hour one-time link for a Gmail address and copy it for manual delivery. The service records the issuing member and allows up to ten links per member per 24 hours. The old declaration table and template are kept temporarily but are no longer used by the panel.

## Local verification

Create a Python virtual environment, install `requirements.txt`, then run `python -m unittest discover -v`. Membership tests live in `tests/` by feature, and `test_database_migrations.py` covers SQLite migrations. The tests use temporary databases and replace the provider response after token validation.

## Initial deployment

- Deploy the tested `smoke` revision to a root-owned versioned directory and point `/opt/intersophia-accounts/current` at it. Install dependencies in `/opt/intersophia-accounts/venv`.
- Run the service from `deploy/intersophia-accounts.service` with a dedicated local account. Install and include `deploy/staging-accounts.conf` only in the existing staging Nginx server. Keep the current static deployment and Cloudflare tunnel.
- Create the private root-owned mode-0600 `/etc/intersophia-accounts/staging.env` containing a random `INTERSOPHIA_SESSION_KEY` of at least 32 characters. Add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` from the staging OAuth Web application. The callback is exactly `https://dev.intersophia.pl/auth/google/callback`. Use scopes `openid email profile`. Keep the OAuth client and session key separate from production.
- Start the service. Run `nginx -t` before reloading. Check `/auth/health` and the public FAQ. `google_configured: false` means the Google integration cannot yet be exercised. Replacing the backend version and reloading the service is separate from the static publishing timer. The smoke timer uses `deploy/publish-static.py` installed as `/usr/local/bin/intersophia-publish-static`, with `deploy/intersophia-deploy-smoke.conf` installed only as the smoke service override. It publishes only the public index and assets, preserving their URLs and supporting earlier smoke revisions that kept those files at the root.

## Shared member data and production cutover

- Both environments use the same Intersophia PostgreSQL database. The production unit reads the private `/etc/intersophia-accounts/shared-postgres.env` file containing the same DSN as staging. It requires a DSN at startup. The old SQLite database is retained as a migration backup.
- When enabling production, point `/opt/intersophia-accounts/production-current` at the tested production release, then install `deploy/intersophia-accounts-production.service` and include `deploy/production-accounts.conf` in the production Nginx server block. The service uses loopback port 8092. Install `deploy/publish-static.py` as `/usr/local/bin/intersophia-publish-static` and use `ExecStart=/usr/local/bin/intersophia-publish-static main` in the main static service override so it publishes the public files from `frontend/`.
- Create `/etc/intersophia-accounts/production.env` as a root-owned mode-0600 file with a separate session key and production Google OAuth credentials. Register callback `https://intersophia.pl/auth/google/callback` and check the production HTTPS login before advertising it.
- Existing accounts, roles, access blocks and welcome acknowledgements are shared. A member signs in once on the production domain with the same Google account. Existing invitations keep the hostname in their URLs and share a single usage and revocation history.
- Use `flask --app membership:create_app init-db` to apply pending migrations. The systemd unit also runs it before starting Flask. Version 1 adopts the previous schema by running its idempotent DDL in a transaction. SQLite records the version in `PRAGMA user_version`.
- Name future migrations `0002_description.sql`, `0003_description.sql`, and so on. Terminate each statement with a semicolon and leave transaction control to the migration runner. Test migrations against an isolated database and back up the shared PostgreSQL database before changing its schema. Keep changes compatible with both running releases while both domains serve accounts.

## Kopia PostgreSQL na dev

Timer `intersophia-postgresql-backup-dev.timer` uruchamia kopię codziennie o 03:30 czasu warszawskiego. Po przerwie usługa wykonuje pominiętą kopię. Skrypt wymaga bazy `intersophia_dev` i TLS z weryfikacją nazwy hosta. Zapisuje archiwum pg_dump w prywatnym katalogu `/var/backups/intersophia-accounts/postgresql` na Mikrusie. Po sprawdzeniu katalogu archiwum udostępnia gotowy plik i usuwa kopie z tego harmonogramu mające co najmniej 14 dni. Ręczne kopie migracyjne znajdują się poza tym katalogiem.

Na Mikrusie instalujemy skrypt jako `/usr/local/lib/intersophia/backup-staging-postgres.py`, pliki usługi i timera w `/etc/systemd/system`, a katalog kopii tworzymy z uprawnieniami `0700` dla roota. Po przeładowaniu systemd uruchamiamy najpierw usługę i sprawdzamy jej wynik, następnie włączamy timer przez `systemctl enable --now intersophia-postgresql-backup-dev.timer`. Przed przywróceniem dostępu do odtworzonego Portalu stosujemy procedurę z [instrukcji zamykania kont](account-closure.md).

## Publishing annotations to GitHub

Preview works without a GitHub App. Enable sending only after installing a dedicated
app on `OtisRed/Intersophia` with repository Issues write permission. Set
`INTERSOPHIA_GITHUB_APP_ID`, `INTERSOPHIA_GITHUB_INSTALLATION_ID` and
`INTERSOPHIA_GITHUB_KEY_FILE` in the staging service configuration. The last
variable names a private PEM readable by the service. Never put the private key
in a release or in Git. Both IDs are numeric.

The panel asks for a preview confirmation and retains the issue URL once known.
The preview shows the exact image bytes proposed for publication. Only the
confirmed image copy becomes public, at the host that published the issue.
Publishing without the image keeps the original private and creates no public
image link. Preserve that origin and the shared account database across releases.
`Sprawdź wynik na GitHubie` reconciles uncertain outcomes by checking for the
app and publication identifier. An uncertain result never causes another issue
creation request, including after a restart. Resolve prolonged uncertainty
against GitHub before changing the record.

To assign the first Opiekun after their normal invited Google sign-in, run
`flask --app membership:create_app bootstrap-guardian <gmail>` with the staging
service account, working directory and private environment. This operation
requires an existing active account, is idempotent for that account and refuses
to assign a second Opiekun. Use the Dostęp tab to assign or remove the Zarząd
role or revoke panel access. Revocation applies on the next authenticated request
and prevents future sign-ins by that account.

Under Zaproś, members see and can revoke their own active invitations. Zarząd
and Opiekun can see and revoke all active invitations, including CLI-issued links.
Revocation also expires the link so a backend rollback cannot reactivate it.
Links replaced before revocation tracking was introduced remain listed as expired.

Issue a test invitation under the service account with the same private environment and working directory:

```sh
flask --app membership:create_app invite TEST_ACCOUNT@gmail.com --hours 48
```

Share the output directly with the tester. Keep real invite links and account addresses out of PRs and logs. Run the browser smoke with the invited Google account and confirm that a different Gmail cannot claim it, “Rozumiem” opens the member panel, and the welcome screen is skipped after logout and login.

## Moving dev from SQLite to PostgreSQL

Use a dedicated database and service role for Intersophia. Set `INTERSOPHIA_POSTGRES_DSN` in the private staging service environment. A PostgreSQL DSN defaults to certificate and hostname verification. Configure the trusted CA as needed. The service uses SQLite when the DSN is absent.

For cutover, stop the staging account service to freeze writes and take a consistent SQLite backup. In the new release with the destination DSN configured, run `python -m database.transfer /path/to/snapshot.sqlite --target-database <database>`. The transfer requires an empty destination and verifies all copied rows, including binary attachments. Run it from a protected environment and keep the original SQLite file intact.

Start staging with the new release and verify account, topic and annotation operations. A rollback to SQLite after writes on PostgreSQL requires reconciling those writes first. Keep production credentials and deployment independent of the dev cutover.
