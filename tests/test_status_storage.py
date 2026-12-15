"""Regression tests for SQLite lifecycle records and derived statuses."""
import sqlite3
import unittest

from database import accounts, annotations, invitations, topics
from database.migrate import migrate
from database.statuses import AnnotationPublicationState, InvitationStatus, TopicStatus


class StatusStorageTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        migrate(self.db)
        self.author = accounts.create_user(self.db, "first", "first@gmail.com", "First")
        self.other = accounts.create_user(self.db, "second", "second@gmail.com", "Second")

    def test_expiry_and_revocation_share_the_active_boundary(self):
        for key, expiry in (("expiry", 100), ("revoked", 200), ("used", 200), ("active", 200)):
            invitations.insert(self.db, key, f"{key}@gmail.com", expiry)
            invitations.record_issuer(self.db, key, self.author, 10)
        self.assertIsNone(invitations.find_active(self.db, "expiry", 100))
        self.assertFalse(invitations.revoke_active(self.db, "expiry", self.author, False, 100))
        self.assertFalse(invitations.revoke_active(self.db, "revoked", self.other, False, 100))
        self.assertTrue(invitations.revoke_active(self.db, "revoked", self.author, False, 100))
        self.assertFalse(invitations.revoke_active(self.db, "revoked", self.author, False, 100))
        invitations.mark_used(self.db, "used", self.other, 100)
        rows = invitations.list_visible(self.db, self.author, False, "all", 100, 0)
        self.assertEqual({row["digest"]: row["status"] for row in rows}, {
            "expiry": InvitationStatus.EXPIRED, "revoked": InvitationStatus.REVOKED,
            "used": InvitationStatus.USED, "active": InvitationStatus.ACTIVE,
        })
        self.assertIsNone(invitations.find_active(self.db, "revoked", 100))
        self.assertEqual(self.db.execute("SELECT expires_at FROM invitations WHERE digest='revoked'").fetchone()[0], 100)

    def test_topic_visibility_and_publication_keep_their_own_records(self):
        topic = topics.create_topic(self.db, self.author, "draft", "Topic", "Description", 10)
        topics.hide_topic(self.db, topic)
        self.assertEqual(topics.find_topic(self.db, topic)["state"], TopicStatus.HIDDEN)
        self.assertFalse(topics.list_topics(self.db, self.other, TopicStatus.HIDDEN, False))
        topics.restore_topic(self.db, topic)
        self.assertEqual(len(topics.list_topics(self.db, self.other, TopicStatus.ACTIVE, False)), 1)
        topics.publish_topic(self.db, topic, self.author, 100)
        topics.publish_topic(self.db, topic, self.other, 200)
        publication = self.db.execute("SELECT published_by, published_at FROM meeting_topic_publications").fetchone()
        self.assertEqual(tuple(publication), (self.author, 100))
        self.assertEqual(len(topics.list_topics(self.db, self.other, TopicStatus.PUBLISHED, False)), 1)

    def test_closure_and_publication_retries_preserve_confirmed_records(self):
        annotations.insert_annotation(self.db, self.author, "draft", "faq:home", "brand", "/", "Note", b"png", 10)
        note = annotations.find_by_draft(self.db, self.author, "draft")["id"]
        annotations.close_discussion(self.db, note, self.author, 100)
        annotations.close_discussion(self.db, note, self.other, 200)
        closed = self.db.execute("SELECT closed_by, closed_at FROM annotation_closures").fetchone()
        self.assertEqual(tuple(closed), (self.author, 100))
        annotations.reserve_publication(self.db, "first", 300, note, b"png")
        annotations.finish_publication(self.db, AnnotationPublicationState.CHECKING, None, note, "first")
        annotations.reserve_publication(self.db, "second", 400, note, b"png")
        self.assertEqual(annotations.find_publication(self.db, note)["public_key"], "first")
        annotations.finish_publication(self.db, AnnotationPublicationState.FAILED, None, note, "first")
        annotations.reserve_publication(self.db, "second", 500, note, b"png")
        annotations.finish_publication(self.db, AnnotationPublicationState.PUBLISHED, 90, note, "first")
        self.assertEqual(annotations.publication_status(self.db, note)["state"], AnnotationPublicationState.SENDING)
        annotations.finish_publication(self.db, AnnotationPublicationState.PUBLISHED, 91, note, "second")
        annotations.reserve_publication(self.db, "third", 600, note, b"png")
        annotations.finish_publication(self.db, AnnotationPublicationState.CHECKING, None, note, "second")
        self.assertEqual(tuple(annotations.publication_status(self.db, note)), (AnnotationPublicationState.PUBLISHED, 91))
        self.assertIsNotNone(annotations.find_public_image(self.db, "second"))
