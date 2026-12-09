"""Membership tests for invitations."""
import html
import re
import sqlite3
import time
from contextlib import closing

from backend.invitations import digest

from tests.membership_support import MembershipTestCase


class InvitationTests(MembershipTestCase):
    def test_wrong_or_unverified_account_does_not_spend_invite(self):
        self.response(self.invite())
        self.assertEqual(self.callback(email="wrong@gmail.com").status_code, 403)
        self.assertEqual(self.callback(email_verified=False).status_code, 403)
        self.assertEqual(self.callback().status_code, 303)

    def test_expired_invite_cannot_be_used_at_callback(self):
        link = self.invite()
        self.response(link)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("update invitations set expires_at=? where digest=?",
                               (int(time.time()) - 1, digest(link.rsplit("/", 1)[1])))
        self.assertEqual(self.callback().status_code, 410)
        self.assertEqual(self.response("/panel").location, "/logowanie")

    def test_member_can_issue_invite_matching_one_gmail(self):
        self.member_ready()
        page = self.response("/panel").get_data(as_text=True)
        self.assertIn('aria-current="page">Członkowie', page)
        self.assertIn("Wysłane zaproszenia", page)
        self.assertIn('<details class="member-invite-compose">', page)
        self.assertLess(page.index('id="members-title"'), page.index('id="invitations-title"'))
        issued = self.issue_from_panel("New.User@gmail.com")
        self.assertEqual(issued.status_code, 200)
        link = html.unescape(re.search(r'id="invite-link" value="([^"]+)"',
                                       issued.get_data(as_text=True))[1])
        token = link.rsplit("/", 1)[1]
        self.assertNotIn(token, self.response("/panel").get_data(as_text=True))
        with closing(sqlite3.connect(self.path)) as connection:
            row = connection.execute("select email,user_id from invitations join invitation_issuers "
                                     "using(digest) where digest=?", (digest(token),)).fetchone()
            self.assertEqual(row, ("new.user@gmail.com", 1))
        self.client = self.app.test_client()
        self.assertEqual(self.response(link.removeprefix(self.base)).status_code, 303)
        self.assertEqual(self.callback(email="other@gmail.com", sub="two").status_code, 403)
        self.assertEqual(self.callback(email="new.user@gmail.com", sub="two").location, "/panel")
        self.client = self.app.test_client()
        self.assertEqual(self.response(link.removeprefix(self.base)).status_code, 410)

    def test_panel_invites_require_member_csrf_and_gmail(self):
        guest = self.client.post("/panel", data={"action": "invite", "email": "new@gmail.com"},
                                 base_url=self.base)
        self.assertEqual(guest.location, "/logowanie")
        self.member_ready()
        self.assertEqual(self.issue_from_panel("new@wp.pl").status_code, 400)
        self.assertEqual(self.issue_from_panel("new@gmail.com", csrf="wrong").status_code, 400)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("select count(*) from invitation_issuers").fetchone(), (0,))

    def test_member_invites_have_daily_limit(self):
        self.member_ready()
        for n in range(10):
            self.assertEqual(self.issue_from_panel(f"tester{n}@gmail.com").status_code, 200)
        self.assertEqual(self.issue_from_panel("one.more@gmail.com").status_code, 429)

    def revoke_invite(self, link, csrf=None):
        return self.client.post("/panel", data={
            "action": "revoke-invitation",
            "invitation_id": digest(link.rsplit("/", 1)[1]),
            "csrf": csrf or self.csrf("/panel"),
        }, base_url=self.base)

    def issue_link(self, email):
        response = self.issue_from_panel(email)
        self.assertEqual(response.status_code, 200)
        return html.unescape(re.search(r'id="invite-link" value="([^"]+)"',
                                       response.get_data(as_text=True))[1]).removeprefix(self.base)

    def test_invite_management_uses_current_role_and_issuer(self):
        guardian, member = self.access_accounts()
        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        owned = self.issue_link("owned@gmail.com")
        technical = self.invite("technical@gmail.com")
        self.client = guardian
        other = self.issue_link("other@gmail.com")
        self.assertIn("owned@gmail.com", self.response("/panel").get_data(as_text=True))
        self.client = member
        page = self.response("/panel").get_data(as_text=True)
        self.assertIn("owned@gmail.com", page)
        self.assertNotIn("other@gmail.com", page)
        self.assertNotIn("technical@gmail.com", page)
        self.assertEqual(self.revoke_invite(other).status_code, 404)
        self.assertEqual(self.revoke_invite(technical).status_code, 404)
        self.assertEqual(self.revoke_invite(owned, csrf="wrong").status_code, 400)
        self.assertEqual(self.revoke_invite(owned).status_code, 303)
        self.assertEqual(self.revoke_invite(owned).status_code, 404)
        self.assertEqual(self.change_access(guardian, "grant-board").status_code, 303)
        self.assertIn("Wystawca:", self.response("/panel?widok=czlonkowie").get_data(as_text=True))
        self.assertEqual(self.revoke_invite(other).status_code, 303)
        self.assertEqual(self.change_access(guardian, "remove-board").status_code, 303)
        self.assertEqual(self.revoke_invite(technical).status_code, 404)
        self.client = guardian
        self.assertEqual(self.revoke_invite(technical).status_code, 303)

    def test_invite_statuses_and_pending_google_callback(self):
        self.member_ready()
        issuer = self.client
        previous = self.issue_link("replaced@gmail.com")
        current = self.issue_link("replaced@gmail.com")
        used = self.issue_link("used@gmail.com")
        expired = self.issue_link("expired@gmail.com")
        self.client = self.app.test_client()
        self.assertEqual(self.response(used).status_code, 303)
        self.assertEqual(self.callback(email="used@gmail.com", sub="used").status_code, 303)
        self.client = pending = self.app.test_client()
        self.assertEqual(self.response(current).status_code, 303)
        self.client = issuer
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("update invitations set expires_at=? where digest=?",
                               (int(time.time()) - 1, digest(expired.rsplit("/", 1)[1])))
        page = self.response("/panel").get_data(as_text=True)
        self.assertIn('value="active" selected', page)
        self.assertIn("replaced@gmail.com", page)
        self.assertNotIn("used@gmail.com", page)
        self.assertNotIn("expired@gmail.com", page)
        self.assertNotIn("invitation-status-revoked", page)
        self.assertEqual(page.count('value="revoke-invitation"'), 1)
        self.assertNotIn(current.rsplit("/", 1)[1], page)
        self.assertEqual(self.response("/panel?status=unknown").get_data(as_text=True), page)
        filtered = self.response("/panel?status=used").get_data(as_text=True)
        self.assertIn("used@gmail.com", filtered)
        self.assertNotIn("replaced@gmail.com", filtered)
        self.assertNotIn('value="revoke-invitation"', filtered)
        all_invites = self.response("/panel?status=all").get_data(as_text=True)
        for status in ("active", "used", "expired", "revoked"):
            self.assertIn(f"invitation-status-{status}", all_invites)
        self.assertEqual(self.revoke_invite(used).status_code, 404)
        self.assertEqual(self.revoke_invite(expired).status_code, 404)
        self.assertEqual(self.revoke_invite(current).status_code, 303)
        self.client = pending
        self.assertEqual(self.callback(email="replaced@gmail.com", sub="pending").status_code, 410)
        self.assertEqual(self.response(previous).status_code, 410)
        self.assertEqual(self.response(current).status_code, 410)
        with closing(sqlite3.connect(self.path)) as connection:
            # The old deployment ignores the new revocation table during rollback.
            self.assertLessEqual(connection.execute("select expires_at from invitations where digest=?",
                                                   (digest(current.rsplit("/", 1)[1]),)).fetchone()[0],
                                 int(time.time()))
