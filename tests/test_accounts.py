"""Membership tests for accounts."""
import sqlite3
from contextlib import closing
from unittest.mock import patch

from tests.membership_support import MembershipTestCase


class AccountTests(MembershipTestCase):
    def test_invite_welcome_and_member_panel_persist_on_return(self):
        link = self.invite()
        self.assertEqual(self.response(link).location, "/logowanie")
        csrf = self.csrf("/logowanie")
        with patch.object(self.google, "authorize_redirect", return_value=("OAuth", 200)) as auth:
            self.client.post("/auth/google", data={"csrf": csrf}, base_url=self.base)
        auth.assert_called_once_with(self.base + "/auth/google/callback",
                                     prompt="select_account", login_hint="tester@gmail.com")
        self.assertEqual(self.callback().location, "/panel")
        self.assertIn("Witaj w Intersophii", self.response("/panel").get_data(as_text=True))
        form_csrf = self.csrf("/panel")
        for _ in range(2):
            self.assertEqual(self.client.post("/panel", data={"csrf": form_csrf, "action": "welcome"},
                                              base_url=self.base).status_code, 303)
        self.assertIn("Panel członka koła", self.response("/panel").get_data(as_text=True))
        self.client.post("/wyloguj", data={"csrf": form_csrf}, base_url=self.base)
        self.assertEqual(self.response(link).status_code, 410)
        self.assertEqual(self.callback().location, "/panel")
        panel = self.response("/panel")
        self.assertIn("Panel członka koła", panel.get_data(as_text=True))
        self.assertEqual(panel.headers["Cache-Control"], "no-store")

    def test_new_google_identity_without_invite_cannot_enter(self):
        self.assertEqual(self.callback().status_code, 403)
        self.assertEqual(self.response("/panel").location, "/logowanie")

    def test_old_declaration_is_preserved_but_does_not_block_access(self):
        self.response(self.invite())
        self.callback()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("insert into declarations values (1, 'Stare dane', 1)")
        self.assertIn("Rozumiem", self.response("/panel").get_data(as_text=True))
        form_csrf = self.csrf("/panel")
        old_form = self.client.post("/panel", data={"csrf": form_csrf, "name": "Test"}, base_url=self.base)
        self.assertEqual(old_form.status_code, 400)
        no_csrf = self.client.post("/panel", data={"action": "welcome"}, base_url=self.base)
        self.assertEqual(no_csrf.status_code, 400)
        self.client.post("/panel", data={"csrf": form_csrf, "action": "welcome"}, base_url=self.base)
        self.assertIn("Panel członka koła", self.response("/panel").get_data(as_text=True))
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("select name from declarations").fetchall(), [("Stare dane",)])
        self.assertEqual(self.app.test_client().get("/panel", base_url=self.base).location, "/logowanie")

    def test_other_google_subject_cannot_claim_existing_account(self):
        self.response(self.invite())
        self.callback()
        self.client.post("/wyloguj", data={"csrf": self.csrf("/panel")}, base_url=self.base)
        self.response(self.invite())
        self.assertEqual(self.callback(sub="different").status_code, 403)

    def test_roles_on_existing_accounts_and_guardian_only_management(self):
        guardian, member = self.access_accounts()
        self.assertIn("Członek SKN", self.response("/panel").get_data(as_text=True))
        self.assertNotEqual(self.bootstrap("missing@gmail.com").exit_code, 0)
        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        self.assertNotEqual(self.bootstrap("second@gmail.com").exit_code, 0)
        page = guardian.get("/panel?widok=czlonkowie", base_url=self.base)
        self.assertEqual(page.status_code, 200)
        self.assertIn('value="grant-board"', page.get_data(as_text=True))
        self.assertEqual(guardian.get("/panel?widok=dostep", base_url=self.base).location,
                         "/panel?widok=czlonkowie")
        self.assertEqual(self.response("/panel?widok=dostep").status_code, 403)
        self.assertEqual(self.change_access(member, "grant-board").status_code, 403)
        self.assertEqual(self.change_access(guardian, "grant-board", csrf="wrong").status_code, 400)
        self.assertEqual(self.change_access(guardian, "revoke-access", target=1).status_code, 403)
        self.assertEqual(self.change_access(guardian, "grant-board").status_code, 303)
        self.assertIn("Zarząd", self.response("/panel").get_data(as_text=True))
        self.assertEqual(self.change_access(member, "revoke-access", target=1).status_code, 403)
        self.assertEqual(self.issue_from_panel("new@gmail.com").status_code, 200)
        self.assertEqual(self.change_access(guardian, "remove-board").status_code, 303)
        self.assertIn("Członek SKN", self.response("/panel").get_data(as_text=True))
        self.assertEqual(self.issue_from_panel("another@gmail.com").status_code, 200)

    def test_revoke_denies_active_sessions_and_future_google_sign_in(self):
        guardian, member = self.access_accounts()
        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        self.assertEqual(self.response("/panel").status_code, 200)
        csrf = self.csrf("/panel")
        old_cookie = member.get_cookie("intersophia_accounts", domain="dev.intersophia.pl")
        self.assertIsNotNone(old_cookie)
        self.assertEqual(self.change_access(guardian, "revoke-access").status_code, 303)
        self.assertEqual(self.issue_from_panel("new@gmail.com", csrf=csrf).location, "/logowanie")
        self.assertIsNone(member.get_cookie("intersophia_accounts", domain="dev.intersophia.pl"))
        member.set_cookie(old_cookie.key, old_cookie.value, domain="dev.intersophia.pl")
        self.assertEqual(self.response("/panel").location, "/logowanie")
        self.assertEqual(self.callback().status_code, 403)
        page = guardian.get("/panel?widok=czlonkowie", base_url=self.base)
        self.assertNotIn("second@gmail.com", page.get_data(as_text=True))
        archived = guardian.get("/panel?widok=czlonkowie&czlonkowie=usunieci", base_url=self.base).get_data(as_text=True)
        self.assertIn("second@gmail.com", archived)
        self.assertIn("Dostęp odebrany", archived)
        self.assertNotIn('value="revoke-access"', archived)
        self.assertEqual(self.response("/panel?widok=dostep&czlonkowie=usunieci").location, "/logowanie")
        self.assertEqual(self.change_access(guardian, "grant-board").status_code, 403)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("select count(*) from invitation_issuers").fetchone(), (0,))
