"""Local integration test using synthetic verified accounts and local delivery."""
import unittest
from unittest.mock import patch
from uuid import uuid4

from scripts import test_login_integration as login
from scripts.test_contact_change_integration import ContactIntegrationTests


class SessionManagementIntegrationTests(login.LoginIntegrationTests):
    def test_session_management_workflow(self):
        codes = {}
        self.addCleanup(codes.clear)
        def create(fixture):
            with ContactIntegrationTests.capture_email(fixture, codes):
                with patch("builtins.input", side_effect=lambda *_: codes[(fixture.email, "registration")]):
                    fixture.create_verified_account()
        create(self)
        first = self.perform_login(remember_me=False)
        second = self.perform_login(remember_me=True)
        third = self.perform_login(remember_me=False)
        other = login.LoginIntegrationTests("test_complete_login_workflow")
        self.addCleanup(other.doCleanups)
        other.setUp()
        create(other)
        other_session = other.perform_login(remember_me=True)
        path = self.prefix + "/auth/sessions"
        def headers(credentials):
            return {**self.headers, "Authorization": "Bearer " + credentials["access_token"]}
        def call(method, suffix, credentials, expected, **kwargs):
            response = self.client.request(method, path + suffix, headers=headers(credentials), **kwargs)
            self.assert_status(response, expected)
            self.assert_no_store(response)
            return response
        def profile(credentials, expected):
            response = self.client.get(self.prefix + "/auth/me", headers=headers(credentials))
            self.assert_status(response, expected)
        data = call("GET", "", third, 200).json()
        self.assertEqual({row["session_id"] for row in data["items"]}, {str(x["session_id"]) for x in (first,second,third)})
        self.assertEqual([row["session_id"] for row in data["items"] if row["is_current"]], [str(third["session_id"])])
        for row in data["items"]:
            self.assertEqual(set(row), {"session_id", "created_at", "expires_at", "remember_me", "is_current"})
        page = call("GET", "", third, 200, params={"limit": 1}).json()
        self.assertEqual(len(page["items"]), 1)
        self.assertTrue(page["has_more"])
        call("GET", "", third, 422, params={"limit": 101})
        call("DELETE", "/" + str(other_session["session_id"]), third, 404)
        call("DELETE", "/" + str(uuid4()), third, 404)
        response = call("DELETE", "/" + str(first["session_id"]), third, 200)
        self.assertNotIn("set-cookie", response.headers)
        profile(first, 401)
        profile(second, 200)
        profile(third, 200)
        profile(other_session, 200)
        call("POST", "/revoke-others", third, 200)
        profile(second, 401)
        profile(third, 200)
        profile(other_session, 200)
        self.assertEqual(len(call("GET", "", third, 200).json()["items"]), 1)
        response = call("DELETE", "/" + str(third["session_id"]), third, 200)
        self.assertIn("set-cookie", response.headers)
        profile(third, 401)
        call("GET", "", third, 401)
        profile(other_session, 200)
        print("PASS: Session listing, pagination, selected revocation, other-session logout and account isolation.")


if __name__ == "__main__":
    suite = unittest.TestSuite([SessionManagementIntegrationTests("test_session_management_workflow")])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
