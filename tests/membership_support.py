"""Shared Flask client and account fixtures."""
import html
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from membership import create_app


class MembershipTestCase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = str(Path(scratch.name) / "test.sqlite")
        self.app = create_app({
            "TESTING": True, "SECRET_KEY": "test-only-not-a-secret-" * 2, "DATABASE": self.path,
            "POSTGRES_DSN": None,
            "GOOGLE_CLIENT_ID": "test-client", "GOOGLE_CLIENT_SECRET": "test-secret",
        })
        result = self.app.test_cli_runner().invoke(args=["init-db"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.client = self.app.test_client()
        self.base = "https://dev.intersophia.pl"
        self.google = self.app.extensions["authlib.integrations.flask_client"].google
        self.claims = {"sub": "one", "email": "tester@gmail.com", "email_verified": True, "name": "Ania Nowak"}

    def invite(self, address="tester@gmail.com"):
        result = self.app.test_cli_runner().invoke(args=["invite", address])
        self.assertEqual(result.exit_code, 0, result.output)
        url = result.output.strip()
        return url.removeprefix(self.base)

    def response(self, path, **kw):
        return self.client.get(path, base_url=self.base, **kw)

    def csrf(self, path):
        data = self.response(path).get_data(as_text=True)
        return html.unescape(re.search(r'name="csrf" value="([^"]+)"', data)[1])

    def callback(self, **changes):
        with patch.object(self.google, "authorize_access_token",
                          return_value={"userinfo": self.claims | changes}):
            return self.response("/auth/google/callback")

    def member_ready(self):
        self.response(self.invite())
        self.callback()
        self.client.post("/panel", data={"csrf": self.csrf("/panel"), "action": "welcome"},
                         base_url=self.base)

    def issue_from_panel(self, email, csrf=None):
        return self.client.post("/panel?widok=czlonkowie", data={"action": "invite", "email": email,
                                                 "csrf": csrf or self.csrf("/panel")},
                                base_url=self.base)

    def access_accounts(self):
        self.member_ready()
        guardian = self.client
        user = self.claims
        self.client = self.app.test_client()
        self.claims = user | {"email": "second@gmail.com", "sub": "two"}
        self.response(self.invite(self.claims["email"]))
        self.assertEqual(self.callback().location, "/panel")
        self.client.post("/panel", data={"csrf": self.csrf("/panel"), "action": "welcome"}, base_url=self.base)
        return guardian, self.client

    def bootstrap(self, email):
        return self.app.test_cli_runner().invoke(args=["bootstrap-guardian", email])

    def change_access(self, client, action, target=2, csrf=None):
        previous, self.client = self.client, client
        try:
            csrf = csrf or self.csrf("/panel")
        finally:
            self.client = previous
        return client.post("/panel?widok=czlonkowie", data={
            "action": action, "user_id": target, "csrf": csrf,
        }, base_url=self.base)
