"""Local end-to-end contact changes using the existing login fixture."""
import re
import secrets
import unittest
from unittest.mock import patch
from uuid import UUID

from sqlalchemy import select, text
from backend.app.db.model_registry import User, AuthSession, OTPChallenge
from backend.app.services.auth_browser_security import REFRESH_COOKIE_NAME
from scripts import test_login_integration as login


class ContactIntegrationTests(login.LoginIntegrationTests):
    def setUp(self):
        super().setUp()
        self.new_email = f"docuflow.contact.{self.run_id}@example.com"
        self.new_phone = "+919" + str(secrets.randbelow(10**9)).zfill(9)
        self.assertNotEqual(self.new_phone, self.registration.phone_number)

    def cleanup_test_records(self):
        # Restore only this fixture's known synthetic identity before using
        # the original guarded cleanup. Never modify another user's records.
        user_id = self.user_id or self.registration.user_id
        if user_id is not None:
            with self.database.transaction() as session:
                session.execute(text("SET LOCAL lock_timeout = '5s'"))
                session.execute(text("SET LOCAL statement_timeout = '15s'"))
                user = session.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one()
                self.assertEqual(user.full_name, self.registration.full_name)
                self.assertIn(user.email, (self.email, getattr(self, 'new_email', self.email)))
                self.assertIn(user.phone_number, (self.registration.phone_number, getattr(self, 'new_phone', self.registration.phone_number)))
                self.assertEqual(self.email, f"docuflow.integration.{self.run_id}@example.com")
                user.email = self.email
                user.phone_number = self.registration.phone_number
                session.flush()
        super().cleanup_test_records()

    @staticmethod
    def capture_email(fixture, codes):
        delivery = fixture.services.email_delivery
        if delivery._settings.mode != 'local_plaintext' or delivery._settings.host not in ('localhost', '127.0.0.1', '::1'):
            raise RuntimeError('Integration test requires local SMTP.')
        original = delivery.send_otp
        def send(recipient, code, purpose):
            original(recipient, code, purpose)
            codes[(recipient, purpose)] = code
        return patch.object(delivery, 'send_otp', side_effect=send)

    def create_account_automatically(self, fixture, codes):
        with patch('builtins.input', side_effect=lambda *_: codes[(fixture.email, 'registration')]):
            fixture.create_verified_account()

    def auth_headers(self, session):
        return {**self.headers, 'Authorization': 'Bearer ' + session['access_token']}

    def contact(self, step, credentials, payload, expected):
        response = self.client.post(f'{self.prefix}/auth/contact/{step}', headers=self.auth_headers(credentials), json=payload)
        self.assert_status(response, expected)
        self.assert_no_store(response)
        return response

    def profile(self, credentials, expected=200):
        response = self.client.get(f'{self.prefix}/auth/me', headers=self.auth_headers(credentials))
        self.assert_status(response, expected)
        return response.json()

    def login_with_email(self, email):
        # Keep the original fixture email intact for cleanup.
        response = self.client.post(self.login_path, headers=self.headers, json={'email': email, 'password': self.password, 'remember_me': False})
        self.assert_status(response, 200)
        self.assert_no_store(response)
        data = response.json()
        self.created_session_ids.add(UUID(data['session_id']))
        self.assertEqual(UUID(data['user_id']), self.user_id)
        return data

    def assert_revoked(self, *credentials):
        for credential in credentials:
            self.profile(credential, 401)
            with self.database.session_factory() as session:
                row = session.get(AuthSession, UUID(str(credential['session_id'])))
                self.assertIsNotNone(row.revoked_at)

    def test_complete_contact_workflow(self):
        codes = {}
        self.addCleanup(codes.clear)
        email_patch = self.capture_email(self, codes)
        email_patch.start()
        self.addCleanup(email_patch.stop)
        self.create_account_automatically(self, codes)
        first = self.perform_login(remember_me=False)
        second = self.perform_login(remember_me=True)

        # Independent account uses its own fixture and guarded teardown.
        other = login.LoginIntegrationTests('test_complete_login_workflow')
        self.addCleanup(other.doCleanups)
        other.setUp()
        with self.capture_email(other, codes):
            self.create_account_automatically(other, codes)
        other_session = other.perform_login(remember_me=False)

        payload = {'kind': 'email', 'destination': self.new_email, 'current_password': self.password}
        issued = self.contact('request', first, payload, 200).json()
        self.assertEqual(set(issued), {'challenge_id', 'expires_at', 'channel'})
        self.assertEqual(issued['channel'], 'email')
        email_code = codes[(self.new_email, 'email_change')]
        self.assertEqual(self.profile(first)['email'], self.email)
        verify = {**payload, 'challenge_id': issued['challenge_id'], 'code': email_code}
        self.contact('verify', other_session, {**verify, 'current_password': other.password}, 400)
        self.assertEqual(self.profile(other_session)['email'], other.email)
        self.contact('verify', first, verify, 200)
        self.assertIsNone(self.client.cookies.get(REFRESH_COOKIE_NAME))
        self.assert_revoked(first, second)
        self.assertEqual(self.profile(other_session)['email'], other.email)
        old_login = self.client.post(self.login_path, headers=self.headers, json={'email': self.email, 'password': self.password, 'remember_me': False})
        self.assert_status(old_login, 401)
        current = self.login_with_email(self.new_email)
        self.assertEqual(self.profile(current)['email'], self.new_email)
        print('PASS: Email change, cross-account rejection, old login rejection and session revocation.')

        self.services.sms_delivery.drain_messages()
        payload = {'kind': 'phone', 'destination': self.new_phone, 'current_password': self.password}
        issued = self.contact('request', current, payload, 200).json()
        self.assertEqual(issued['channel'], 'sms')
        messages = self.services.sms_delivery.drain_messages()
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].purpose, 'phone_change')
        self.assertTrue(messages[0].recipient == self.new_phone)
        matches = re.findall(r'(?<![0-9])[0-9]{6}(?![0-9])', messages[0].body)
        self.assertEqual(len(matches), 1)
        code = matches[0]
        wrong = '000000' if code != '000000' else '111111'
        verify = {**payload, 'challenge_id': issued['challenge_id'], 'code': code}
        self.contact('verify', current, {**verify, 'code': wrong}, 400)
        with self.database.session_factory() as session:
            challenge = session.get(OTPChallenge, UUID(issued['challenge_id']))
            self.assertEqual(challenge.failed_attempts, 1)
            self.assertIsNone(challenge.consumed_at)
        self.assertEqual(self.profile(current)['phone_number'], self.registration.phone_number)
        self.contact('verify', current, verify, 200)
        self.assert_revoked(current)
        final = self.login_with_email(self.new_email)
        profile = self.profile(final)
        self.assertTrue(profile['phone_number'] == self.new_phone)
        self.assertEqual(profile['email'], self.new_email)
        self.assertTrue(profile['email_verified'] and profile['phone_verified'])
        with self.database.session_factory() as session:
            challenge = session.get(OTPChallenge, UUID(issued['challenge_id']))
            self.assertIsNotNone(challenge.consumed_at)
            user = session.get(User, self.user_id)
            self.assertTrue(user.phone_number == self.new_phone and user.email == self.new_email)
        self.assertEqual(self.profile(other_session)['email'], other.email)
        print('PASS: Phone change, incorrect OTP persistence, session revocation, and account isolation.')


if __name__ == '__main__':
    # Run only the new workflow; the inherited login test is not repeated.
    suite = unittest.TestSuite([ContactIntegrationTests('test_complete_contact_workflow')])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
