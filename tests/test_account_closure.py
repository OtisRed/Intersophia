"""Account closure on isolated member and content fixtures."""
import json
import sqlite3
from contextlib import closing

from tests.membership_support import MembershipTestCase


class AccountClosureTests(MembershipTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.other = self.access_accounts()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("INSERT INTO member_profiles(user_id, bio, photo) VALUES (1,'Private bio',X'00')")
            conn.execute("INSERT INTO declarations VALUES (1,'Private declaration',100)")
            conn.execute("INSERT INTO meeting_topics VALUES (10,1,'topic-keep','Private title','Private topic',100)")
            conn.execute("INSERT INTO meeting_topics VALUES (11,1,'topic-drop','Private title','Private topic',100)")
            conn.execute("INSERT INTO meeting_topic_attachments(topic_id,kind,url) VALUES (10,'reading','https://private.example/')")
            conn.execute("INSERT INTO meeting_topic_likes VALUES (10,1)")
            conn.execute("INSERT INTO meeting_topic_publications VALUES (10,1,100)")
            conn.execute("INSERT INTO annotations VALUES (20,1,'annotation-keep','faq','section','/','Private note',X'00',100)")
            conn.execute("INSERT INTO annotations VALUES (21,2,'other-thread','faq','section','/','Unreviewed discussion',X'00',100)")
            conn.execute("INSERT INTO annotation_replies VALUES (30,20,1,'my-reply','Private reply',101)")
            conn.execute("INSERT INTO annotation_replies VALUES (31,20,2,'other-reply','Quotation',102)")
            conn.execute("INSERT INTO annotation_replies VALUES (32,21,1,'third-reply','Private reply',102)")
            conn.execute("INSERT INTO annotation_publications VALUES (20,?,X'00',100,'published',317)", ("a" * 43,))
        self.manifest = {
            "topics": {"10": {"title": "Temat spotkania", "description": "Opis po przeglądzie"}},
            "annotations": {"20": {"comment": "Pomysł po przeglądzie", "replies": {"30": "Odpowiedź po przeglądzie"}}},
            "reviewed_public_issues": [317],
        }

    def invoke_closure(self, manifest=None, extra=("--confirmed",)):
        return self.app.test_cli_runner().invoke(
            args=["close-account", "1", "--reviewed-materials", "-", *extra],
            input=json.dumps(self.manifest if manifest is None else manifest),
        )

    def test_removes_identity_and_preserves_only_reviewed_discussion(self):
        result = self.invoke_closure()
        self.assertEqual(result.exit_code, 0, (result.output, result.exception))
        self.assertEqual(json.loads(result.output)["github_issues_reviewed"], [317])
        self.assertEqual(self.owner.get("/panel", base_url=self.base).location, "/logowanie")
        self.assertEqual(self.other.get("/panel?widok=profil&czlonek=1", base_url=self.base).status_code, 404)
        public = "/panel?publiczny_wycinek=" + "a" * 43
        self.assertEqual(self.app.test_client().get(public, base_url=self.base).status_code, 404)
        self.assertEqual(self.bootstrap("second@gmail.com").exit_code, 0)
        self.client = self.other
        self.assertNotIn("@invalid.example", self.response("/panel?widok=czlonkowie&czlonkowie=usunieci").text)
        self.client = self.app.test_client()
        self.assertEqual(self.callback(email="tester@gmail.com", sub="one").status_code, 403)
        self.response(self.invite())
        self.assertEqual(self.callback(email="tester@gmail.com", sub="one", name="Ania Nowak").location, "/panel")
        replay = self.invoke_closure()
        self.assertEqual(replay.exit_code, 0, replay.output)
        self.assertTrue(json.loads(replay.output)["already_closed"])
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT id,name FROM users WHERE email='tester@gmail.com'").fetchall(),
                             [(4, "Ania Nowak")])
            self.assertEqual(conn.execute("SELECT count(*) FROM member_profiles WHERE user_id=1").fetchone(), (0,))
            self.assertEqual(conn.execute("SELECT count(*) FROM declarations WHERE user_id=1").fetchone(), (0,))
            self.assertEqual(conn.execute("SELECT id,author_id,title FROM meeting_topics").fetchall(),
                             [(10, 3, "Temat spotkania")])
            self.assertEqual(conn.execute("SELECT count(*) FROM meeting_topic_attachments").fetchone(), (0,))
            self.assertEqual(conn.execute("SELECT count(*) FROM meeting_topic_likes").fetchone(), (0,))
            self.assertEqual(conn.execute("SELECT id,author_id,comment FROM annotations").fetchall(),
                             [(20, 3, "Pomysł po przeglądzie")])
            self.assertEqual(conn.execute("SELECT id,author_id,comment FROM annotation_replies").fetchall(),
                             [(30, 3, "Odpowiedź po przeglądzie")])
            self.assertEqual(conn.execute("SELECT annotation_id FROM reviewed_account_annotations").fetchall(), [(20,)])
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_rejects_unconfirmed_external_review_and_identifying_text_without_changes(self):
        self.assertNotEqual(self.invoke_closure(extra=()).exit_code, 0)
        self.assertNotEqual(self.invoke_closure(self.manifest | {"reviewed_public_issues": []}).exit_code, 0)
        self.manifest["topics"]["10"]["title"] = "Dane testowe: tester@gmail.com"
        self.assertNotEqual(self.invoke_closure().exit_code, 0)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            self.assertEqual(conn.execute("SELECT email FROM users WHERE id=1").fetchone(), ("tester@gmail.com",))
            self.assertEqual(conn.execute("SELECT count(*) FROM closed_accounts").fetchone(), (0,))
            conn.execute("UPDATE annotation_publications SET state='checking' WHERE annotation_id=20")
        self.manifest["topics"]["10"]["title"] = "Temat bez danych"
        self.assertIn("pending GitHub export", self.invoke_closure().output)
