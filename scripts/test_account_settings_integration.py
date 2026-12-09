"""End-to-end preference persistence and protected deletion with synthetic accounts."""
import unittest
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy import select, delete
from backend.app.db.model_registry import User, Document, UserPreferences, AuthSession, AuthRefreshToken
from scripts import test_login_integration as login
from scripts.test_contact_change_integration import ContactIntegrationTests

class AccountSettingsIntegrationTests(login.LoginIntegrationTests):
    def cleanup_test_records(self):
        # Original cleanup expects the user to exist. Only clear its ID if the
        # deletion workflow actually removed the known synthetic user.
        user_id = self.user_id or self.registration.user_id
        if getattr(self, "deletion_attempted", False) and user_id is not None:
            with self.database.session_factory() as session:
                if session.get(User, user_id) is None:
                    self.user_id = None
                    self.registration.user_id = None
        super().cleanup_test_records()

    def test_account_settings_workflow(self):
        codes = {}
        self.addCleanup(codes.clear)
        def create(fixture):
            with ContactIntegrationTests.capture_email(fixture, codes):
                with patch("builtins.input", side_effect=lambda *_: codes[(fixture.email, "registration")]):
                    fixture.create_verified_account()
        create(self)
        first = self.perform_login(remember_me=True)
        other = login.LoginIntegrationTests("test_complete_login_workflow")
        self.addCleanup(other.doCleanups)
        other.setUp()
        create(other)
        independent = other.perform_login(remember_me=False)
        path = self.prefix + "/auth"
        def call(method, suffix, credential, expected, **kwargs):
            response = self.client.request(method, path + suffix,
                headers={**self.headers, "Authorization": "Bearer " + credential["access_token"]}, **kwargs)
            self.assert_status(response, expected)
            self.assert_no_store(response)
            return response
        initial = call("GET", "/preferences", first, 200).json()
        self.assertEqual(initial, dict(theme="system", answer_language="auto", updated_at=None))
        prefs = dict(theme="dark", answer_language="hi")
        call("PUT", "/preferences", first, 422, json={**prefs, "user_id": str(other.user_id)})
        call("PUT", "/preferences", first, 422, json={**prefs, "theme": "invalid"})
        saved = call("PUT", "/preferences", first, 200, json=prefs).json()
        self.assertEqual(saved["theme"], "dark")
        self.assertEqual(saved["answer_language"], "hi")
        self.assertIsNotNone(saved["updated_at"])
        self.assertEqual(call("PUT", "/preferences", first, 200, json=prefs).json(), saved)
        second = self.perform_login(remember_me=False)
        self.assertEqual(call("GET", "/preferences", second, 200).json(), saved)
        self.assertEqual(call("GET", "/preferences", independent, 200).json(), initial)
        confirmation = dict(current_password=self.password, confirmation="DELETE MY ACCOUNT")
        call("DELETE", "/me", second, 422, json={**confirmation, "confirmation": "no"})
        call("DELETE", "/me", second, 401, json={**confirmation, "current_password": "Wrong-password!"})
        call("GET", "/me", second, 200)
        # A synthetic metadata row without a physical file exercises the FK guard.
        doc_id = uuid4()
        with self.database.transaction() as session:
            session.add(Document(id=doc_id, user_id=self.user_id, original_filename="synthetic.pdf",
                storage_key="synthetic-test/" + str(doc_id), file_size_bytes=100))
        try:
            call("DELETE", "/me", second, 409, json=confirmation)
            call("GET", "/me", second, 200)
        finally:
            with self.database.transaction() as session:
                session.execute(delete(Document).where(Document.id == doc_id, Document.user_id == self.user_id))
        self.deletion_attempted = True
        owner = self.user_id
        response = call("DELETE", "/me", second, 200, json=confirmation)
        self.assertIn("set-cookie", response.headers)
        call("GET", "/me", first, 401)
        call("GET", "/me", second, 401)
        call("GET", "/me", independent, 200)
        with self.database.session_factory() as session:
            self.assertIsNone(session.get(User, owner))
            self.assertIsNone(session.get(UserPreferences, owner))
            self.assertEqual(session.execute(select(AuthSession.id).where(AuthSession.user_id == owner)).scalars().all(), [])
            self.assertEqual(session.execute(select(AuthRefreshToken.id).where(AuthRefreshToken.session_id.in_(self.created_session_ids))).scalars().all(), [])
        print("PASS: Preferences persist across sessions; deletion requires confirmation and password; documents block deletion; sessions and preferences cascade; independent account unaffected.")

if __name__ == "__main__":
    suite = unittest.TestSuite([AccountSettingsIntegrationTests("test_account_settings_workflow")])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
