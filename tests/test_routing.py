"""Check that modular route registration keeps public addresses stable."""
from flask import url_for

from tests.membership_support import MembershipTestCase


class RoutingTests(MembershipTestCase):
    def test_feature_blueprints_and_legacy_urls(self):
        self.assertEqual(set(self.app.blueprints), {"accounts", "panel", "profiles", "topics", "annotations"})
        for endpoint in ("profiles.panel", "topics.panel", "annotations.panel",
                         "annotations.session", "annotations.public_image"):
            self.assertIn(endpoint, self.app.view_functions)
        with self.app.test_request_context():
            self.assertEqual(url_for("accounts.login"), "/logowanie")
            self.assertEqual(url_for("accounts.logout"), "/wyloguj")
            self.assertEqual(url_for("accounts.google_start"), "/auth/google")
            self.assertEqual(url_for("accounts.google_callback"), "/auth/google/callback")
            self.assertEqual(url_for("accounts.open_invitation", token="test"), "/zaproszenie/test")
            self.assertEqual(url_for("panel.index", widok="tematy"), "/panel?widok=tematy")
            self.assertEqual(url_for("panel.index", widok="moj-profil"), "/panel?widok=moj-profil")
            self.assertEqual(url_for("panel.index", widok="adnotacje"), "/panel?widok=adnotacje")
            self.assertEqual(url_for("panel.index", publiczny_wycinek="test"), "/panel?publiczny_wycinek=test")
        self.assertEqual(self.app.cli.list_commands(None), ["bootstrap-guardian", "init-db", "invite"])
