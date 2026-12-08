# DOCUFLOW AI - PROFILE UPDATE INTEGRATION TEST

import secrets
import unittest

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text

from backend.app.db.model_registry import (
    User,
    PendingRegistration
)

from backend.app.services.auth_browser_security import (
    REFRESH_COOKIE_NAME
)

from scripts import test_login_integration as login


# ==========================================
# 1. PROFILE UPDATE INTEGRATION TEST
# ==========================================

class ProfileUpdateIntegrationTests(unittest.TestCase):

    def setUp(self):

        self.primary = self.create_login_fixture()

        self.original_name = (
            self.primary.registration.full_name
        )

        self.updated_name = (
            "Updated Synthetic Profile "
            f"{self.primary.run_id}"
        )

        self.raw_name = (
            "  Updated   Synthetic   Profile   "
            f"{self.primary.run_id}  "
        )

        # Register restoration after the fixture
        # cleanup so restoration executes first.

        self.addCleanup(
            self.restore_original_name
        )


    # ======================================
    # 2. REUSE EXISTING LOGIN FIXTURE
    # ======================================

    def create_login_fixture(self):

        fixture = login.LoginIntegrationTests(
            methodName="test_complete_login_workflow"
        )

        self.addCleanup(
            fixture.doCleanups
        )

        fixture.setUp()

        return fixture


    # ======================================
    # 3. PROFILE REQUEST HELPERS
    # ======================================

    @staticmethod
    def profile_path(fixture):

        return f"{fixture.prefix}/auth/me"


    @staticmethod
    def authorization_headers(
        fixture,
        access_token
    ):

        return {
            **fixture.headers,
            "Authorization": (
                f"Bearer {access_token}"
            )
        }


    def get_profile(
        self,
        fixture,
        access_token
    ):

        response = fixture.client.get(
            self.profile_path(fixture),
            headers=self.authorization_headers(
                fixture,
                access_token
            )
        )

        fixture.assert_status(response, 200)

        fixture.assert_no_store(response)

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        data = response.json()

        self.assertEqual(
            set(data),
            {
                "user_id",
                "full_name",
                "email",
                "phone_number",
                "email_verified",
                "phone_verified",
                "is_active",
                "created_at",
                "updated_at"
            }
        )

        self.assertEqual(
            UUID(data["user_id"]),
            fixture.user_id
        )

        return data


    def patch_profile(
        self,
        fixture,
        access_token,
        payload,
        expected_status=200,
        extra_headers=None
    ):

        headers = (
            self.authorization_headers(
                fixture,
                access_token
            )
        )

        if extra_headers:

            headers.update(extra_headers)

        response = fixture.client.patch(
            self.profile_path(fixture),
            headers=headers,
            json=payload
        )

        fixture.assert_status(
            response,
            expected_status
        )

        fixture.assert_no_store(response)

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        self.assertNotIn(
            access_token,
            response.text
        )

        return response.json()


    # ======================================
    # 4. DATABASE PROFILE SNAPSHOT
    # ======================================

    def database_profile(self, fixture):

        with fixture.database.session_factory() as session:

            user = session.get(
                User,
                fixture.user_id
            )

            self.assertIsNotNone(user)

            return {
                "user_id": user.id,
                "full_name": user.full_name,
                "email": user.email,
                "phone_number": user.phone_number,
                "password_hash": user.password_hash,
                "email_verified_at": (
                    user.email_verified_at
                ),
                "phone_verified_at": (
                    user.phone_verified_at
                ),
                "is_active": user.is_active,
                "created_at": user.created_at,
                "updated_at": user.updated_at
            }


    @staticmethod
    def parse_timestamp(value):

        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )


    # ======================================
    # 5. VERIFY PROFILE DATABASE UPDATE
    # ======================================

    def verify_database_update(
        self,
        before,
        response
    ):

        after = self.database_profile(
            self.primary
        )

        self.assertEqual(
            after["full_name"],
            self.updated_name
        )

        self.assertEqual(
            response["full_name"],
            self.updated_name
        )

        self.assertEqual(
            UUID(response["user_id"]),
            self.primary.user_id
        )

        self.assertGreater(
            after["updated_at"],
            before["updated_at"]
        )

        self.assertEqual(
            self.parse_timestamp(
                response["updated_at"]
            ),
            after["updated_at"]
        )

        self.assertEqual(
            self.parse_timestamp(
                response["created_at"]
            ),
            before["created_at"]
        )

        # All fields other than name and updated_at
        # must remain unchanged.

        for key in before:

            if key in (
                "full_name",
                "updated_at"
            ):

                continue

            with self.subTest(field=key):

                self.assertTrue(
                    before[key] == after[key],
                    f"Unexpected modification: {key}"
                )

        self.assertTrue(
            response["email_verified"]
        )

        self.assertTrue(
            response["phone_verified"]
        )

        self.assertTrue(
            response["is_active"]
        )

        self.assertNotIn(
            "password_hash",
            response
        )

        print(
            "PASS: Normalized profile name "
            "persisted in PostgreSQL."
        )

        print(
            "PASS: Updated timestamp advanced."
        )

        print(
            "PASS: Protected account fields "
            "remained unchanged."
        )

        return after


    # ======================================
    # 6. VERIFY IDEMPOTENT PROFILE UPDATE
    # ======================================

    def verify_idempotent_update(
        self,
        access_token
    ):

        before = self.database_profile(
            self.primary
        )

        response = self.patch_profile(
            self.primary,
            access_token,
            {
                "full_name": self.raw_name
            }
        )

        after = self.database_profile(
            self.primary
        )

        self.assertEqual(
            response["full_name"],
            self.updated_name
        )

        self.assertEqual(
            after["updated_at"],
            before["updated_at"]
        )

        self.assertEqual(
            self.parse_timestamp(
                response["updated_at"]
            ),
            before["updated_at"]
        )

        self.assertTrue(
            before == after,
            "Idempotent update modified database."
        )

        print(
            "PASS: Idempotent profile update "
            "preserved audit timestamp."
        )


    # ======================================
    # 7. REJECT INVALID PROFILE NAMES
    # ======================================

    def verify_invalid_names(
        self,
        access_token
    ):

        before = self.database_profile(
            self.primary
        )

        invalid_names = (
            "",
            "   ",
            "123456789",
            "Invalid\x00Name",
            None,
            12345
        )

        for name in invalid_names:

            with self.subTest(
                invalid_type=type(name).__name__
            ):

                data = self.patch_profile(
                    self.primary,
                    access_token,
                    {
                        "full_name": name
                    },
                    expected_status=422
                )

                self.assertEqual(
                    data["error"]["code"],
                    "VALIDATION_ERROR"
                )

        self.assertTrue(
            before == self.database_profile(
                self.primary
            ),
            "Invalid name modified database."
        )

        print(
            "PASS: Invalid profile names rejected "
            "without database modifications."
        )


    # ======================================
    # 8. REJECT PROTECTED FIELD UPDATES
    # ======================================

    def verify_protected_fields(
        self,
        access_token
    ):

        before = self.database_profile(
            self.primary
        )

        protected_fields = {
            "email": "replacement@example.com",
            "phone_number": "+918765432109",
            "is_active": False,
            "email_verified": False,
            "phone_verified": False,
            "password_hash": "synthetic-invalid-hash",
            "is_admin": True
        }

        for field, value in protected_fields.items():

            with self.subTest(field=field):

                data = self.patch_profile(
                    self.primary,
                    access_token,
                    {
                        "full_name": (
                            self.updated_name
                        ),
                        field: value
                    },
                    expected_status=422
                )

                self.assertEqual(
                    data["error"]["code"],
                    "VALIDATION_ERROR"
                )

        self.assertTrue(
            before == self.database_profile(
                self.primary
            ),
            "Protected account data changed."
        )

        print(
            "PASS: Protected account field "
            "modifications rejected."
        )


    # ======================================
    # 9. VERIFY AUTHENTICATION SECURITY
    # ======================================

    def verify_authentication_security(
        self,
        login_result
    ):

        before = self.database_profile(
            self.primary
        )

        payload = {
            "full_name": "Unauthorized Modification"
        }

        response = self.primary.client.patch(
            self.profile_path(self.primary),
            headers=self.primary.headers,
            json=payload
        )

        self.primary.assert_status(
            response,
            401
        )

        self.primary.assert_no_store(
            response
        )

        self.assertEqual(
            response.headers.get(
                "www-authenticate"
            ),
            "Bearer"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        unknown_token = secrets.token_hex(32)

        for invalid_token in (
            unknown_token,
            login_result["refresh_token"]
        ):

            data = self.patch_profile(
                self.primary,
                invalid_token,
                payload,
                expected_status=401
            )

            self.assertEqual(
                data["error"]["code"],
                "UNAUTHORIZED"
            )

        data = self.patch_profile(
            self.primary,
            login_result["access_token"],
            payload,
            expected_status=403,
            extra_headers={
                "Origin": "https://untrusted.example"
            }
        )

        self.assertEqual(
            data["error"]["code"],
            "FORBIDDEN"
        )

        self.assertTrue(
            before == self.database_profile(
                self.primary
            ),
            "Unauthorized request modified profile."
        )

        print(
            "PASS: Missing and invalid access "
            "tokens rejected."
        )

        print(
            "PASS: Refresh token cannot authorize "
            "profile modifications."
        )

        print(
            "PASS: Untrusted browser origin rejected."
        )


    # ======================================
    # 10. VERIFY CROSS-ACCOUNT ISOLATION
    # ======================================

    def verify_cross_account_isolation(
        self,
        secondary,
        primary_login,
        secondary_login
    ):

        primary_before = self.database_profile(
            self.primary
        )

        secondary_before = self.database_profile(
            secondary
        )

        self.assertNotEqual(
            self.primary.user_id,
            secondary.user_id
        )

        # Attempt to target the second account
        # using the first account's access token.

        data = self.patch_profile(
            self.primary,
            primary_login["access_token"],
            {
                "full_name": "Unauthorized Target",
                "user_id": str(secondary.user_id)
            },
            expected_status=422
        )

        self.assertEqual(
            data["error"]["code"],
            "VALIDATION_ERROR"
        )

        # Attempt the reverse account injection.

        data = self.patch_profile(
            secondary,
            secondary_login["access_token"],
            {
                "full_name": "Unauthorized Target",
                "user_id": str(self.primary.user_id)
            },
            expected_status=422
        )

        self.assertEqual(
            data["error"]["code"],
            "VALIDATION_ERROR"
        )

        # Supplying another account's ID in the
        # query string must not redirect the update.
        # Use an idempotent name to avoid changing
        # the secondary fixture's cleanup identity.

        response = secondary.client.patch(
            self.profile_path(secondary),
            params={
                "user_id": str(self.primary.user_id)
            },
            headers=self.authorization_headers(
                secondary,
                secondary_login["access_token"]
            ),
            json={
                "full_name": (
                    secondary.registration.full_name
                )
            }
        )

        secondary.assert_status(
            response,
            200
        )

        secondary.assert_no_store(response)

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        self.assertEqual(
            UUID(response.json()["user_id"]),
            secondary.user_id
        )

        self.assertTrue(
            primary_before == self.database_profile(
                self.primary
            ),
            "Primary account was modified."
        )

        self.assertTrue(
            secondary_before == self.database_profile(
                secondary
            ),
            "Secondary account was modified."
        )

        secondary_profile = self.get_profile(
            secondary,
            secondary_login["access_token"]
        )

        self.assertEqual(
            secondary_profile["full_name"],
            secondary.registration.full_name
        )

        print(
            "PASS: Cross-account profile "
            "modification attempts rejected."
        )

        print(
            "PASS: Query-string identity cannot "
            "override authenticated account."
        )


    # ======================================
    # 11. VERIFY SESSION PRESERVATION
    # ======================================

    def verify_session_preservation(
        self,
        standard,
        remembered
    ):

        self.primary.verify_session_persistence(
            standard
        )

        self.primary.verify_session_persistence(
            remembered
        )

        self.primary.verify_independent_sessions(
            standard,
            remembered
        )

        for result in (
            standard,
            remembered
        ):

            profile = self.get_profile(
                self.primary,
                result["access_token"]
            )

            self.assertEqual(
                profile["full_name"],
                self.updated_name
            )

        self.assertTrue(
            self.primary.client.cookies.get(
                REFRESH_COOKIE_NAME
            ) == remembered["refresh_token"],
            "Remember Me refresh cookie changed."
        )

        print(
            "PASS: Existing access tokens "
            "remain authenticated."
        )

        print(
            "PASS: Standard and Remember Me "
            "sessions preserved."
        )

        print(
            "PASS: Refresh credentials and "
            "session expiration unchanged."
        )


    # ======================================
    # 12. CONTROLLED NAME RESTORATION
    # ======================================

    def restore_original_name(self):

        fixture = self.primary

        user_id = (
            fixture.user_id
            or fixture.registration.user_id
        )

        registration_id = (
            fixture.registration_id
            or fixture.registration.registration_id
        )

        if user_id is None:

            return

        self.assertIsNotNone(
            registration_id
        )

        expected_email = (
            f"docuflow.integration."
            f"{fixture.run_id}@example.com"
        )

        self.assertEqual(
            fixture.email,
            expected_email
        )

        with fixture.database.transaction() as session:

            session.execute(
                text(
                    "SET LOCAL lock_timeout = '5s'"
                )
            )

            session.execute(
                text(
                    "SET LOCAL statement_timeout = '15s'"
                )
            )

            pending = session.execute(
                select(PendingRegistration)
                .where(
                    PendingRegistration.id
                    == registration_id
                )
                .with_for_update()
            ).scalar_one_or_none()

            self.assertIsNotNone(
                pending,
                "Synthetic registration missing."
            )

            self.assertEqual(
                pending.email,
                expected_email
            )

            self.assertEqual(
                pending.phone_number,
                fixture.registration.phone_number
            )

            self.assertEqual(
                pending.full_name,
                self.original_name
            )

            user = session.execute(
                select(User)
                .where(
                    User.id == user_id
                )
                .with_for_update()
            ).scalar_one_or_none()

            self.assertIsNotNone(
                user,
                "Synthetic profile user missing."
            )

            self.assertEqual(
                user.email,
                expected_email
            )

            self.assertEqual(
                user.phone_number,
                fixture.registration.phone_number
            )

            allowed_names = (
                self.original_name,
                self.updated_name
            )

            self.assertIn(
                user.full_name,
                allowed_names,
                "Unexpected profile name. "
                "Automatic restoration aborted."
            )

            if user.full_name != self.original_name:

                user.full_name = (
                    self.original_name
                )

                session.flush()

        print(
            "PASS: Original synthetic account "
            "name restored before cleanup."
        )


    # ======================================
    # 13. COMPLETE INTEGRATION WORKFLOW
    # ======================================

    def test_complete_profile_update_workflow(self):

        print()

        print(
            "Starting real PostgreSQL "
            "profile update integration..."
        )

        print()

        self.primary.create_verified_account()

        standard = self.primary.perform_login(
            remember_me=False
        )

        remembered = self.primary.perform_login(
            remember_me=True
        )

        self.primary.verify_independent_sessions(
            standard,
            remembered
        )

        self.primary.verify_session_persistence(
            standard
        )

        self.primary.verify_session_persistence(
            remembered
        )

        before = self.database_profile(
            self.primary
        )

        original_profile = self.get_profile(
            self.primary,
            standard["access_token"]
        )

        self.assertEqual(
            original_profile["full_name"],
            self.original_name
        )

        print(
            "PASS: Original authenticated "
            "profile retrieved."
        )

        updated_profile = self.patch_profile(
            self.primary,
            remembered["access_token"],
            {
                "full_name": self.raw_name
            }
        )

        self.verify_database_update(
            before,
            updated_profile
        )

        retrieved_profile = self.get_profile(
            self.primary,
            standard["access_token"]
        )

        self.assertEqual(
            retrieved_profile,
            updated_profile
        )

        print(
            "PASS: Updated profile retrieved "
            "using an independent session."
        )

        self.verify_idempotent_update(
            remembered["access_token"]
        )

        self.verify_invalid_names(
            remembered["access_token"]
        )

        self.verify_protected_fields(
            remembered["access_token"]
        )

        self.verify_authentication_security(
            remembered
        )

        self.verify_session_preservation(
            standard,
            remembered
        )

        # Create an independently verified account
        # for cross-account isolation checks.

        secondary = self.create_login_fixture()

        secondary.create_verified_account()

        secondary_login = secondary.perform_login(
            remember_me=True
        )

        self.verify_cross_account_isolation(
            secondary,
            remembered,
            secondary_login
        )

        secondary.verify_session_persistence(
            secondary_login
        )

        self.verify_session_preservation(
            standard,
            remembered
        )

        print()
        print("=" * 65)
        print("PROFILE UPDATE INTEGRATION SUMMARY")
        print("=" * 65)

        print("PostgreSQL connectivity: VERIFIED")
        print("Verified account creation: VERIFIED")
        print("Original profile retrieval: VERIFIED")
        print("Name normalization: VERIFIED")
        print("Profile persistence: VERIFIED")
        print("Updated timestamp: VERIFIED")
        print("Idempotent update: VERIFIED")
        print("Invalid names: REJECTED")
        print("Protected account fields: PRESERVED")
        print("Invalid authentication: REJECTED")
        print("Untrusted origins: REJECTED")
        print("Cross-account isolation: VERIFIED")
        print("Standard session: PRESERVED")
        print("Remember Me session: PRESERVED")
        print("Refresh credentials: PRESERVED")
        print("Automatic cleanup: RUNS DURING TEARDOWN")

        print("=" * 65)


# ==========================================
# 14. EXECUTE INTEGRATION TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - PROFILE UPDATE "
        "INTEGRATION TEST"
    )

    print("=" * 65)

    unittest.main(verbosity=2)