"""Membership tests for annotations."""
import base64
import io
import re
import sqlite3
import time
import unittest
from contextlib import closing
from unittest.mock import Mock, patch

from itsdangerous import BadData, URLSafeTimedSerializer

from backend.github_annotations import API, ISSUES, GitHubPublisher

from tests.membership_support import MembershipTestCase


class AnnotationTests(MembershipTestCase):
    def test_annotation_session_requires_an_active_member(self):
        path = "/panel?widok=sesja-adnotacji"
        guest = self.response(path)
        self.assertEqual(guest.status_code, 401)
        self.assertEqual(guest.get_json(), {"annotations": False})
        self.member_ready()
        active = self.response(path)
        self.assertIs(active.get_json()["annotations"], True)
        self.assertEqual(active.get_json()["csrf"], self.csrf("/panel"))
        self.assertEqual(active.headers["Cache-Control"], "no-store")
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("insert into user_access values (1, 'member', ?)", (int(time.time()),))
        self.assertEqual(self.response(path).status_code, 401)

    def test_annotation_save_filters_and_private_image(self):
        author, reader = self.access_accounts()
        self.client = author
        csrf = self.csrf("/panel")
        api = "/panel?widok=adnotacje"
        image = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg=="
        )

        def save(**overrides):
            form = {"view": "faq:kim-jestesmy", "target": "faq:kim-jestesmy:answer", "comment": "Próba zapisu",
                    "draft": "00000000-0000-4000-8000-000000000001", "csrf": csrf, "image": (io.BytesIO(image), "test.png")}
            return self.client.post(api, data=form | overrides, base_url=self.base)

        self.assertEqual(save(csrf="wrong").status_code, 400)
        self.assertEqual(save(image=(io.BytesIO(b"<svg>"), "test.png")).status_code, 400)
        self.assertEqual(save(view="panel:access", target="access-title").status_code, 403)
        created = save()
        self.assertEqual(created.status_code, 201)
        annotation_id = created.get_json()["id"]
        self.assertEqual(save().get_json()["id"], annotation_id)
        own = self.response(api + "&zakres=faq&filtr=moje").get_json()["items"]
        self.assertEqual([entry["id"] for entry in own], [annotation_id])
        self.assertEqual(own[0]["path"], "/#kim-jestesmy")
        self.assertEqual(own[0]["comment"], "Próba zapisu")
        self.assertNotIn("image", own[0])
        self.client = reader
        self.assertEqual(self.response(api + "&zakres=faq&filtr=moje").get_json()["items"], [])
        shared = self.response(api + "&zakres=faq").get_json()["items"]
        self.assertEqual([entry["id"] for entry in shared], [annotation_id])
        self.assertEqual(shared[0]["mine"], 0)
        self.assertEqual(self.response(api + "&zakres=panel:invites").get_json()["items"], [])
        self.client = author
        legacy_invite = save(view="panel:invites", target="invitation-list",
                             draft="00000000-0000-4000-8000-000000000099").get_json()["id"]
        self.client = reader
        relocated = self.response(api + "&zakres=panel:members").get_json()["items"]
        self.assertEqual([entry["id"] for entry in relocated], [legacy_invite])
        image_url = f"{api}&obraz={annotation_id}"
        fetched = self.response(image_url)
        self.assertEqual(fetched.mimetype, "image/png")
        self.assertEqual(fetched.data, image)
        self.assertEqual(fetched.headers["Cache-Control"], "no-store")
        self.client = author
        self.assertEqual(save(target="page-discord").status_code, 400)
        self.assertEqual(save(view="faq:home", target="page-discord",
                              draft="00000000-0000-4000-8000-000000000002").status_code, 201)
        self.assertEqual(save(view="faq:o-czym-rozmawiacie", target="faq:o-czym-rozmawiacie:question",
                              draft="00000000-0000-4000-8000-000000000003").status_code, 201)
        region = "region|faq:home/page-discord|faq:o-czym-rozmawiacie/faq:o-czym-rozmawiacie:question"
        self.assertEqual(save(target=region,
                              draft="00000000-0000-4000-8000-000000000004").status_code, 201)
        original_region = "region|@desktop/main/180,200,9900,8150|" + region.removeprefix("region|")
        self.assertEqual(save(target=original_region,
                              draft="00000000-0000-4000-8000-000000000006").status_code, 201)
        self.assertEqual(save(target="region|@desktop/main/0,0,10001,10000|faq:home/page-discord").status_code, 400)
        self.assertEqual(save(target="region|@desktop/main/0,0,10000,10000").status_code, 400)
        self.assertEqual(save(target="region|faq:home/unknown").status_code, 400)
        self.assertEqual(save(target="region|panel:access/access-title").status_code, 400)
        self.assertEqual(save(target="region|faq:home/page-discord|faq:home/page-discord").status_code, 400)
        self.assertEqual(save(view="panel:access", target="region|panel:access/access-title").status_code, 403)
        space = "space|main|4000,5500,8000,8700"
        self.assertEqual(save(target=space, draft="00000000-0000-4000-8000-000000000005").status_code, 201)
        self.assertEqual(save(target="space|main|8000,5500,4000,8700").status_code, 400)
        self.assertEqual(save(target="space|page|0,0,10001,10000").status_code, 400)
        self.assertEqual(save(target="space|other|0,0,10000,10000").status_code, 400)
        self.assertEqual(save(view="panel:access", target=space).status_code, 403)
        paths = {entry["target"]: entry["path"] for entry in self.response(api + "&zakres=faq").get_json()["items"]}
        self.assertEqual(paths["page-discord"], "/")
        self.assertEqual(paths["faq:o-czym-rozmawiacie:question"], "/#o-czym-rozmawiacie")
        self.assertEqual(paths[region], "/#kim-jestesmy")
        self.assertEqual(paths[original_region], "/#kim-jestesmy")
        self.assertEqual(paths[space], "/#kim-jestesmy")
        self.client = self.app.test_client()
        self.assertEqual(self.response(api + "&zakres=faq").status_code, 401)
        self.assertEqual(self.response(image_url).status_code, 401)

    def test_annotation_discussion_replies_and_role_checked_closure(self):
        author, reader = self.access_accounts()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("UPDATE users SET name='Inny członek' WHERE id=2")
            connection.executemany(
                "INSERT INTO annotations (author_id,draft_key,view,target,path,comment,image,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                [(1, "first", "faq:home", "brand", "/", "Uwaga", b"fixture", 1),
                 (2, "second", "faq:home", "brand", "/", "Druga uwaga", b"fixture", 1)],
            )
        first = "/panel?widok=adnotacje&watek=1"
        second = "/panel?widok=adnotacje&watek=2"

        def change(client, path, action, **data):
            self.client = client
            form = {"csrf": self.csrf("/panel"), "action": action} | data
            return client.post(path, data=form, base_url=self.base)

        first_draft = "00000000-0000-4000-8000-000000000001"
        second_draft = "00000000-0000-4000-8000-000000000002"
        fresh = author.get(first, base_url=self.base).get_json()
        self.assertFalse(fresh["has_replies"])
        self.assertTrue(fresh["can_close"])
        own = change(author, first, "reply", comment="Własna odpowiedź", draft=first_draft).get_json()
        self.assertTrue(own["has_replies"])
        self.assertEqual(change(reader, first, "close").status_code, 403)
        self.assertEqual(change(reader, first, "reply", comment="Odpowiedź członka",
                                draft=second_draft, csrf="bad").status_code, 400)
        other = change(reader, first, "reply", comment="Odpowiedź członka", draft=second_draft).get_json()
        self.assertEqual([row["author"] for row in other["replies"]], ["Ania Nowak", "Inny członek"])
        self.assertEqual([row["comment"] for row in other["replies"]], ["Własna odpowiedź", "Odpowiedź członka"])
        self.assertLess(other["replies"][0]["id"], other["replies"][1]["id"])
        self.assertGreater(other["replies"][0]["created_at"], 0)
        closed = change(author, first, "close").get_json()
        self.assertTrue(closed["closed"])
        self.assertTrue(closed["has_replies"])
        self.assertFalse(closed["can_close"])
        annotations = "/panel?widok=adnotacje&zakres=faq"
        for client in (author, reader):
            items = client.get(annotations, base_url=self.base).get_json()["items"]
            self.assertEqual([item["id"] for item in items], [2])
        self.assertEqual(author.get(annotations + "&filtr=moje", base_url=self.base).get_json()["items"], [])
        self.assertEqual(change(reader, first, "reply", comment="Spóźniona",
                                draft="00000000-0000-4000-8000-000000000003").status_code, 409)
        retry = change(reader, first, "reply", comment="Odpowiedź członka", draft=second_draft)
        self.assertEqual(retry.get_json()["replies"], closed["replies"])
        self.assertEqual(reader.get(first, base_url=self.base).get_json()["replies"], closed["replies"])
        self.assertEqual(change(author, second, "close").status_code, 403)
        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        self.assertTrue(change(author, second, "close").get_json()["closed"])
        self.assertEqual(self.app.test_client().get(first, base_url=self.base).status_code, 401)

    def test_annotation_export_preview_permissions_and_ambiguous_retry(self):
        author, reader = self.access_accounts()
        expected_image = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg=="
        )
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                "INSERT INTO annotations (author_id,draft_key,view,target,path,comment,image,created_at) "
                "VALUES (1,'preview','faq:home','brand','/','Uwaga',?,1)",
                (expected_image,),
            )
        base = "/panel?widok=adnotacje&watek=1"

        def export(client, action, **fields):
            self.client = client
            return client.post(base + f"&publikacja={action}", base_url=self.base,
                               data={"csrf": self.csrf("/panel")} | fields)

        fields = {"title": "Tytuł", "summary": "Prywatny namiar test@gmail.com z <div> i @tester"}
        self.assertEqual(export(author, "preview", **fields).status_code, 409)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                "INSERT INTO annotation_replies (annotation_id,author_id,draft_key,comment,created_at) "
                "VALUES (1,1,'draft','Wybrana odpowiedź',2), (1,2,'other','Pominięta odpowiedź help@gmail.com',3)"
            )
            connection.execute("INSERT INTO annotation_closures VALUES (1,1,4)")
        self.assertEqual(export(reader, "preview", **fields).status_code, 403)
        self.assertEqual(export(author, "preview", **fields, reply=[999]).status_code, 400)
        preview = export(author, "preview", **fields, reply=[1], image_mode="include").get_json()
        self.assertIn(self.base + "/", preview["body"])
        self.assertEqual(preview["image_mode"], "include")
        self.assertEqual(base64.b64decode(preview["image"]), expected_image)
        self.assertTrue(preview["proof"])
        self.assertNotIn("test@gmail.com", preview["body"])
        self.assertNotIn("@tester", preview["body"])
        self.assertNotIn("<div>", preview["body"])
        self.assertIn("Wybrana odpowiedź", preview["body"])
        self.assertNotIn("Pominięta odpowiedź", preview["body"])
        self.assertEqual(preview["draft"]["summary"], "Prywatny namiar [ukryto] z <div> i @tester")
        self.assertIsNone(preview["draft"]["title"])
        self.assertEqual(preview["draft"]["replies"][1]["comment"], "Pominięta odpowiedź [ukryto]")
        self.assertEqual(export(author, "send", proof=preview["proof"], image_mode="include").status_code, 503)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM annotation_publications").fetchone()[0], 0)

        publisher = Mock()
        publisher.create.side_effect = TimeoutError
        publisher.find.side_effect = [None, 55]
        self.app.extensions["annotation_github"] = publisher
        self.assertEqual(export(author, "send", proof="tampered").status_code, 400)
        self.assertEqual(export(author, "send", proof=preview["proof"], image_mode="omit").status_code, 409)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("UPDATE annotations SET image=? WHERE id=1", (expected_image + b"changed",))
        self.assertEqual(export(author, "send", proof=preview["proof"], image_mode="include").status_code, 409)
        publisher.create.assert_not_called()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("UPDATE annotations SET image=? WHERE id=1", (expected_image,))
        self.assertEqual(export(author, "send", proof=preview["proof"], image_mode="include").get_json()["state"], "checking")
        title, sent_body = publisher.create.call_args.args
        self.assertEqual(title, "Tytuł")
        self.assertTrue(sent_body.startswith(preview["body"]))
        slug = re.search(r"publiczny_wycinek=([A-Za-z0-9_-]{43})", sent_body)[1]
        image_path = f"/panel?publiczny_wycinek={slug}"
        guest = self.app.test_client()
        self.assertEqual(guest.get(image_path, base_url=self.base).status_code, 404)
        self.assertEqual(export(author, "send", proof=preview["proof"], image_mode="include").get_json()["state"], "checking")
        result = export(author, "check").get_json()
        self.assertEqual(result, {"state": "published", "url": "https://github.com/OtisRed/Intersophia/issues/55"})
        self.assertEqual(export(author, "send", proof=preview["proof"], image_mode="include").get_json(), result)
        publisher.create.assert_called_once()
        self.assertEqual(reader.get(base, base_url=self.base).get_json()["publication"], result)
        public = guest.get(image_path, base_url=self.base)
        self.assertEqual(public.mimetype, "image/png")
        self.assertEqual(public.data, base64.b64decode(preview["image"]))
        private = guest.get("/panel?widok=adnotacje&obraz=1", base_url=self.base)
        self.assertEqual(private.status_code, 401)


    def test_annotation_export_without_image_keeps_original_private_on_retry(self):
        author, _ = self.access_accounts()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                "INSERT INTO annotations (author_id,draft_key,view,target,path,comment,image,created_at) "
                "VALUES (1,'no-image','faq:home','brand','/','Uwaga',?,1)",
                (b"private-image",),
            )
            connection.execute(
                "INSERT INTO annotation_replies (annotation_id,author_id,draft_key,comment,created_at) "
                "VALUES (1,1,'draft','Odpowiedź',2)"
            )
        self.client = author
        base = "/panel?widok=adnotacje&watek=1"
        csrf = self.csrf("/panel")

        def export(action, **fields):
            return author.post(base + f"&publikacja={action}", base_url=self.base, data={"csrf": csrf} | fields)

        preview = export("preview", title="Tytuł", summary="Treść", image_mode="omit").get_json()
        self.assertEqual(preview["image_mode"], "omit")
        self.assertIsNone(preview["image"])
        legacy_signer = URLSafeTimedSerializer(self.app.secret_key, salt="annotation-publication-preview")
        with self.assertRaises(BadData):
            legacy_signer.loads(preview["proof"])
        legacy_proof = legacy_signer.dumps({"annotation_id": 1, "actor_id": 1, "title": "Tytuł", "body": "Treść"})
        self.assertEqual(export("send", proof=legacy_proof, image_mode="omit").status_code, 400)
        publisher = Mock()
        publisher.create.side_effect = TimeoutError
        publisher.find.side_effect = [None, 56]
        self.app.extensions["annotation_github"] = publisher
        self.assertEqual(export("send", proof=preview["proof"], image_mode="include").status_code, 409)
        for _ in range(2):
            self.assertEqual(export("send", proof=preview["proof"], image_mode="omit").get_json()["state"],
                             "checking")
        result = export("check").get_json()
        self.assertEqual(result["state"], "published")
        self.assertEqual(export("send", proof=preview["proof"], image_mode="omit").get_json(), result)
        publisher.create.assert_called_once()
        body = publisher.create.call_args.args[1]
        self.assertNotIn("publiczny_wycinek", body)
        self.assertTrue(body.startswith(preview["body"]))
        key = re.search(r"intersophia-publication:(no-image:[A-Za-z0-9_-]{43})", body)[1]
        guest = self.app.test_client()
        self.assertEqual(guest.get(f"/panel?publiczny_wycinek={key}", base_url=self.base).status_code, 404)
        image = "/panel?widok=adnotacje&obraz=1"
        self.assertEqual(guest.get(image, base_url=self.base).status_code, 401)
        self.assertEqual(author.get(image, base_url=self.base).data, b"private-image")


class GitHubPublisherTests(unittest.TestCase):
    @patch("backend.github_annotations.requests.get")
    def test_find_checks_authenticated_app_when_issue_only_has_bot_author(self, get):
        marker = "<!-- intersophia-publication:test-marker -->"
        publisher = GitHubPublisher("123", "456", "unused.pem")
        publisher.headers = Mock(return_value={"Authorization": "installation"})
        publisher.app_headers = Mock(return_value={"Authorization": "app"})
        bot = {"type": "Bot", "login": "intersophia-dev-annotations[bot]"}

        def issue(number, **fields):
            return {"number": number, "body": marker, "user": bot} | fields

        page = Mock(links={})
        page.json.return_value = [
            issue(1, user={"type": "User", "login": bot["login"]}),
            issue(2, user={"type": "Bot", "login": "other[bot]"}),
            issue(3, performed_via_github_app={"id": 789}),
            issue(4, body=f"Copied marker: {marker}"),
            issue(5, pull_request={}),
            issue(6, body=f"Synthetic description\n\n{marker}"),
        ]
        app = Mock()
        app.json.return_value = {"id": 123, "slug": "intersophia-dev-annotations"}
        get.side_effect = [page, app]

        self.assertEqual(publisher.find(marker, 1_700_000_000), 6)
        self.assertEqual([call.args[0] for call in get.call_args_list], [ISSUES, f"{API}/app"])
        self.assertEqual(get.call_args.kwargs["headers"], {"Authorization": "app"})

    @patch("backend.github_annotations.requests.get")
    def test_find_accepts_explicit_matching_app_without_bot_lookup(self, get):
        marker = "<!-- intersophia-publication:test-marker -->"
        publisher = GitHubPublisher("123", "456", "unused.pem")
        publisher.headers = Mock(return_value={})
        publisher.app_headers = Mock()
        get.return_value.json.return_value = [
            {"number": 7, "body": marker, "performed_via_github_app": {"id": 123}},
        ]

        self.assertEqual(publisher.find(marker, 1_700_000_000), 7)
        publisher.app_headers.assert_not_called()
