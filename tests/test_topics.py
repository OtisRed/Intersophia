"""Membership tests for topics."""
import io
import re
import sqlite3
from contextlib import closing

from PIL import Image

from backend.topic_attachments import TOPIC_FILE_LIMIT

from tests.membership_support import MembershipTestCase


class TopicTests(MembershipTestCase):
    def test_member_topics_creation_voting_and_order(self):
        path = "/panel?widok=tematy"
        self.assertEqual(self.response(path).location, "/logowanie")
        self.assertEqual(self.client.post(path, data={"action": "like-topic"}, base_url=self.base).location,
                         "/logowanie")
        author, reader = self.access_accounts()
        self.client = author
        self.assertIn('aria-current="page">Tematy', self.response(path).get_data(as_text=True))
        self.assertIn("Brak zgłoszonych tematów.", self.response(path).get_data(as_text=True))

        def change(client, action, **fields):
            self.client = client
            return client.post(path, data={"csrf": self.csrf(path), "action": action} | fields, base_url=self.base)

        def draft():
            return re.search(r'name="draft" value="([^"]+)"', self.response(path).get_data(as_text=True))[1]

        first = {"draft": draft(), "title": "Pierwszy temat", "description": "Krótki opis"}
        self.assertEqual(change(author, "create-topic", **(first | {"title": "  "})).status_code, 400)
        self.assertEqual(change(author, "create-topic", **(first | {"description": "x" * 1201})).status_code, 400)
        for _ in range(2):
            self.assertEqual(change(author, "create-topic", **first).location, path)
        second = first | {"draft": draft(), "title": "Nowszy temat"}
        self.assertEqual(change(author, "create-topic", **second).location, path)
        page = self.response(path).get_data(as_text=True)
        self.assertLess(page.index("<h3>Nowszy temat</h3>"), page.index("<h3>Pierwszy temat</h3>"))
        self.assertEqual(page.count("<h3>Pierwszy temat</h3>"), 1)
        self.assertIn('Zgłasza <a href="/panel?widok=profil&amp;czlonek=1">Ania Nowak</a>', page)

        self.assertEqual(change(reader, "like-topic", topic_id=1, csrf="wrong").status_code, 400)
        self.assertEqual(change(reader, "like-topic", topic_id=99).status_code, 404)
        for voter in (reader, reader, author):
            self.assertEqual(change(voter, "like-topic", topic_id=1).location, path)
        page = self.response(path).get_data(as_text=True)
        self.assertLess(page.index("<h3>Pierwszy temat</h3>"), page.index("<h3>Nowszy temat</h3>"))
        self.assertIn("Polubienia: 2", page)
        self.assertIn("Cofnij polubienie: Pierwszy temat", page)
        for _ in range(2):
            self.assertEqual(change(reader, "unlike-topic", topic_id=1).location, path)
        page = self.response(path).get_data(as_text=True)
        self.assertIn("Polubienia: 1", page)
        self.assertIn('aria-label="Polub: Pierwszy temat"', page)
        self.assertEqual(change(author, "unlike-topic", topic_id=1).location, path)
        page = self.response(path).get_data(as_text=True)
        self.assertLess(page.index("<h3>Nowszy temat</h3>"), page.index("<h3>Pierwszy temat</h3>"))

    def test_topic_owner_and_moderation_permissions(self):
        guardian, author = self.access_accounts()
        path = "/panel?widok=tematy"
        hidden_path = path + "&stan=ukryte"

        def post(client, action, endpoint=path, **fields):
            self.client = client
            return client.post(endpoint, data={"csrf": self.csrf(endpoint), "action": action} | fields,
                               base_url=self.base)

        def page(client, endpoint=path):
            return client.get(endpoint, base_url=self.base).get_data(as_text=True)

        draft = re.search(r'name="draft" value="([^"]+)"', page(author))[1]
        fields = {"title": "Temat autora", "description": "Krótki opis"}
        self.assertEqual(post(author, "create-topic", draft=draft, **fields).status_code, 303)
        self.assertEqual(post(guardian, "hide-topic", topic_id=1).status_code, 403)
        changes = {"topic_id": 1, "title": "Po edycji", "description": "Nowy opis"}
        self.assertEqual(post(guardian, "edit-topic", **changes).status_code, 403)
        self.assertEqual(post(guardian, "delete-topic", topic_id=1).status_code, 403)
        rejected_edit = post(author, "edit-topic", **(changes | {"title": ""}))
        self.assertEqual(rejected_edit.status_code, 400)
        self.assertIn('<details class="topic-owner-action" open>', rejected_edit.get_data(as_text=True))
        self.assertEqual(post(author, "edit-topic", **changes).status_code, 303)
        self.assertEqual(post(guardian, "like-topic", topic_id=1).status_code, 303)

        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        self.assertEqual(post(guardian, "hide-topic", topic_id=1).status_code, 303)
        self.assertNotIn("Po edycji", page(author))
        self.assertIn("Po edycji", page(author, hidden_path))
        self.assertEqual(post(author, "like-topic", topic_id=1).status_code, 404)
        self.assertEqual(post(author, "show-topic", hidden_path, topic_id=1).status_code, 403)
        self.assertEqual(post(guardian, "show-topic", hidden_path, topic_id=1).status_code, 303)
        self.assertIn("Polubienia: 1", page(author))

        self.assertEqual(self.change_access(guardian, "grant-board", target=2).status_code, 303)
        other_draft = re.search(r'name="draft" value="([^"]+)"', page(guardian))[1]
        self.assertEqual(post(guardian, "create-topic", draft=other_draft, title="Temat Opiekuna",
                              description="Opis").status_code, 303)
        self.assertEqual(post(author, "hide-topic", topic_id=2).status_code, 303)
        self.assertIn("Temat Opiekuna", page(author, hidden_path))
        self.assertEqual(post(author, "delete-topic", hidden_path, topic_id=2).status_code, 403)
        self.assertEqual(post(author, "edit-topic", hidden_path, **(changes | {"topic_id": 2})).status_code, 403)
        self.assertEqual(post(author, "delete-topic", topic_id=1).status_code, 303)
        self.assertNotIn("Po edycji", page(guardian))
        self.assertNotIn("Po edycji", page(guardian, hidden_path))
        self.assertEqual(post(author, "show-topic", hidden_path, topic_id=1).status_code, 404)
        self.assertEqual(post(author, "create-topic", draft=draft, **fields).status_code, 303)
        self.assertNotIn("Temat autora", page(author))

    def test_topic_attachments_replace_download_and_validate(self):
        author, reader = self.access_accounts()
        path = "/panel?widok=tematy"
        reading_path = path + "&temat=1&zalacznik=reading"
        photo_path = path + "&temat=1&zalacznik=photo"
        draft = re.search(r'name="draft" value="([^"]+)"',
                          author.get(path, base_url=self.base).get_data(as_text=True))[1]
        text = {"title": "Temat z materiałem", "description": "Opis tematu"}
        photo = io.BytesIO()
        Image.new("RGB", (40, 30), "red").save(photo, "PNG")
        photo.seek(0)

        def post(client, action, **fields):
            self.client = client
            return client.post(path, base_url=self.base, content_type="multipart/form-data",
                               data={"csrf": self.csrf(path), "action": action} | text | fields)

        self.assertEqual(post(author, "create-topic", draft=draft, reading_url="javascript:alert(1)").status_code, 400)
        wrong = post(author, "create-topic", draft=draft, reading_url="https://example.org/lektura",
                     reading_file=(io.BytesIO(b"tekst"), "material.txt"))
        self.assertEqual(wrong.status_code, 400)
        self.assertEqual(post(author, "create-topic", draft=draft,
                              photo=(io.BytesIO(b"not an image"), "photo.png")).status_code, 400)
        self.assertEqual(post(author, "create-topic", draft=draft, reading_url="https://example.org/lektura",
                              photo=(photo, "zapowiedz.png")).status_code, 303)
        self.assertEqual(post(author, "create-topic", draft=draft,
                              reading_url="https://example.org/replay").status_code, 303)
        page = reader.get(path, base_url=self.base).get_data(as_text=True)
        self.assertIn("https://example.org/lektura", page)
        self.assertNotIn("https://example.org/replay", page)
        self.assertEqual(page.count("<h3>Temat z materiałem</h3>"), 1)
        public = self.app.test_client().get(photo_path, base_url=self.base)
        self.assertEqual(public.location, "/logowanie")
        image_response = reader.get(photo_path, base_url=self.base)
        self.assertEqual(image_response.mimetype, "image/jpeg")
        self.assertEqual(image_response.headers["Cache-Control"], "no-store")
        with Image.open(io.BytesIO(image_response.data)) as image:
            self.assertEqual(image.size, (40, 30))
        self.assertEqual(post(reader, "edit-topic", topic_id=1, remove_photo="1").status_code, 403)

        too_large = post(author, "edit-topic", topic_id=1,
                         reading_file=(io.BytesIO(b"x" * (TOPIC_FILE_LIMIT + 1)), "material.txt"))
        self.assertEqual(too_large.status_code, 400)
        pdf = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
        self.assertEqual(post(author, "edit-topic", topic_id=1,
                              reading_file=(io.BytesIO(pdf), "material.pdf")).status_code, 303)
        material = reader.get(reading_path, base_url=self.base)
        self.assertEqual(material.data, pdf)
        self.assertEqual(material.mimetype, "application/pdf")
        self.assertIn("attachment; filename=material.pdf", material.headers["Content-Disposition"])
        self.assertEqual(reader.get(photo_path, base_url=self.base).status_code, 200)

        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        self.assertEqual(post(author, "hide-topic", topic_id=1).status_code, 303)
        self.assertEqual(reader.get(reading_path, base_url=self.base).status_code, 404)
        self.assertEqual(author.get(reading_path, base_url=self.base).status_code, 200)
        self.assertEqual(post(author, "edit-topic", topic_id=1, remove_reading="1", remove_photo="1").status_code, 303)
        self.assertEqual(author.get(reading_path, base_url=self.base).status_code, 404)
        self.assertEqual(author.get(photo_path, base_url=self.base).status_code, 404)

    def test_topic_publication_archives_and_freezes_voting(self):
        guardian, author = self.access_accounts()
        path = "/panel?widok=tematy"
        archive_path = path + "&stan=opublikowane"

        def page(client, endpoint=path):
            return client.get(endpoint, base_url=self.base).get_data(as_text=True)

        def post(client, action, **fields):
            self.client = client
            return client.post(path, base_url=self.base, data={"csrf": self.csrf(path), "action": action} | fields)

        for title in ("Pierwszy temat", "Drugi temat"):
            draft = re.search(r'name="draft" value="([^"]+)"', page(author))[1]
            self.assertEqual(post(author, "create-topic", draft=draft, title=title, description="Opis",
                                  reading_url="https://example.org/tekst").status_code, 303)
        self.assertNotIn('value="publish-topic"', page(author))
        self.assertEqual(post(author, "like-topic", topic_id=1).status_code, 303)
        self.assertEqual(post(author, "publish-topic", topic_id=1).status_code, 403)
        self.assertIn("<h3>Pierwszy temat</h3>", page(author))
        self.assertEqual(self.bootstrap("tester@gmail.com").exit_code, 0)
        self.assertIn('value="publish-topic"', page(guardian))
        self.assertEqual(post(guardian, "hide-topic", topic_id=1).status_code, 303)
        self.assertEqual(post(guardian, "publish-topic", topic_id=1).status_code, 409)
        self.assertEqual(post(guardian, "show-topic", topic_id=1).status_code, 303)
        self.assertEqual(post(guardian, "publish-topic", topic_id=1, csrf="wrong").status_code, 400)
        self.assertEqual(post(guardian, "publish-topic", topic_id=1).location, archive_path)
        self.assertEqual(post(guardian, "publish-topic", topic_id=1).location, archive_path)

        self.assertNotIn("<h3>Pierwszy temat</h3>", page(author))
        self.assertIn("<h3>Drugi temat</h3>", page(author))
        archive = page(author, archive_path)
        self.assertIn("<h3>Pierwszy temat</h3>", archive)
        self.assertIn("Polubienia: 1", archive)
        self.assertIn("https://example.org/tekst", archive)
        for action in ("like-topic", "unlike-topic", "edit-topic", "delete-topic"):
            self.assertNotIn(f'value="{action}"', archive)
            self.assertEqual(post(author, action, topic_id=1, title="Edycja", description="Zmiana").status_code, 409)
        self.assertEqual(post(guardian, "hide-topic", topic_id=1).status_code, 409)
        self.assertEqual(self.change_access(guardian, "grant-board", target=2).status_code, 303)
        self.assertEqual(post(author, "publish-topic", topic_id=2).location, archive_path)
        self.assertIn("<h3>Drugi temat</h3>", page(guardian, archive_path))
        with closing(sqlite3.connect(self.path)) as connection:
            publications = connection.execute(
                "SELECT topic_id,published_by FROM meeting_topic_publications ORDER BY topic_id"
            ).fetchall()
            self.assertEqual(publications, [(1, 1), (2, 2)])
