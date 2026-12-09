"""Live API document ownership tests with temporary private storage."""
import unittest
from tempfile import TemporaryDirectory
from ipaddress import IPv6Address
from uuid import UUID, uuid4
from unittest.mock import patch
from sqlalchemy import delete, select
from backend.app.db.model_registry import Document
from backend.app.services.file_storage import FileStorageService
from backend.app.services.document_management import reconcile_marker
from scripts import test_login_integration as login, test_registration_integration as registration
from scripts.test_contact_change_integration import ContactIntegrationTests

# Minimal PDF accepted by upload signature validator; no AI processing of it.
PDF = b'%PDF-1.4\n% synthetic document\n%%EOF\n'


class DocumentManagementIntegrationTests(login.LoginIntegrationTests):
    def test_document_management(self):
        codes = {}
        self.addCleanup(codes.clear)
        def create(fixture):
            with ContactIntegrationTests.capture_email(fixture, codes):
                with patch('builtins.input', side_effect=lambda *_: codes[(fixture.email, 'registration')]):
                    fixture.create_verified_account()
        create(self)
        first = self.perform_login(remember_me=True)
        other = login.LoginIntegrationTests('test_complete_login_workflow')
        self.addCleanup(other.doCleanups)
        other.setUp()
        create(other)
        second = other.perform_login(remember_me=False)
        tmp = TemporaryDirectory(prefix='docuflow-document-test-')
        self.addCleanup(tmp.cleanup)
        storage = FileStorageService(tmp.name)
        original = self.application.state.storage
        self.application.state.storage = storage
        self.addCleanup(setattr, self.application.state, 'storage', original)
        # Guard cleanup to these two exact synthetic users, even if assertions fail.
        def cleanup_docs():
            with self.database.transaction() as session:
                session.execute(delete(Document).where(Document.user_id.in_([self.user_id, other.user_id])))
        self.addCleanup(cleanup_docs)
        path = self.prefix + '/documents'
        def call(method, suffix, credential, expected, **kwargs):
            headers = dict(self.headers)
            if credential is not None:
                headers['Authorization'] = 'Bearer ' + credential['access_token']
            response = self.client.request(method, path + suffix, headers=headers, **kwargs)
            self.assert_status(response, expected)
            self.assert_no_store(response)
            return response
        def upload(credential, name):
            return UUID(call('POST', '/upload', credential, 201,
                files={'file': (name, PDF, 'application/pdf')}).json()['document_id'])
        call('GET', '', None, 401)
        call('POST', '/upload', None, 401, files={'file': ('private.pdf', PDF, 'application/pdf')})
        a = upload(first, 'private-a.pdf')
        b = upload(second, 'private-b.pdf')
        self.assertEqual([x['document_id'] for x in call('GET', '', first, 200).json()['items']], [str(a)])
        self.assertEqual([x['document_id'] for x in call('GET', '', second, 200).json()['items']], [str(b)])
        for suffix in ['', '/download', '/financial', '/history']:
            call('GET', '/' + str(a) + suffix, second, 404)
            call('GET', '/' + str(a) + suffix, None, 401)
        call('POST', '/' + str(a) + '/process', second, 404)
        call('DELETE', '/' + str(a), second, 404)
        call('GET', '/' + str(a), first, 200)
        downloaded = call('GET', '/' + str(a) + '/download', first, 200)
        self.assertEqual(downloaded.content, PDF)
        self.assertIn('attachment', downloaded.headers['content-disposition'])
        self.assertEqual(downloaded.headers['content-type'], 'application/pdf')
        # Simulate a crash before DB commit, then recover the original file.
        original_path = storage.build_path(self.user_id, a)
        marker = original_path.with_suffix('.pdf.deleting')
        original_path.rename(marker)
        call('GET', '/' + str(a) + '/download', first, 503)
        self.assertEqual(reconcile_marker(self.database, storage, self.user_id, a), 'restore')
        self.assertTrue(marker.exists())
        self.assertEqual(reconcile_marker(self.database, storage, self.user_id, a, apply=True), 'restore')
        self.assertEqual(original_path.read_bytes(), PDF)
        # Block account deletion while a PDF remains, as in previous batch.
        response = self.client.request('DELETE', self.prefix + '/auth/me',
            headers={**self.headers, 'Authorization': 'Bearer ' + first['access_token']},
            json={'current_password': self.password, 'confirmation': 'DELETE MY ACCOUNT'})
        self.assert_status(response, 409)
        result = call('DELETE', '/' + str(a), first, 200).json()
        self.assertEqual(result, {'deleted': True, 'cleanup_pending': False})
        self.assertFalse(original_path.exists())
        self.assertFalse(marker.exists())
        call('GET', '/' + str(a), first, 404)
        call('DELETE', '/' + str(a), first, 404)
        with self.database.session_factory() as session:
            self.assertIsNone(session.get(Document, a))
            self.assertIsNotNone(session.get(Document, b))
        # Simulate leftover marker after a confirmed commit.
        marker.write_bytes(PDF)
        self.assertEqual(reconcile_marker(self.database, storage, self.user_id, a, apply=True), 'purge')
        self.assertFalse(marker.exists())
        self.assertEqual(call('GET', '/' + str(b) + '/download', second, 200).content, PDF)
        call('DELETE', '/' + str(b), second, 200)
        print('PASS: Authenticated document upload, listing, ownership isolation, download, deletion and interrupted deletion reconciliation.')

if __name__ == '__main__':
    ip = str(IPv6Address(int(IPv6Address('2001:db8::')) | (uuid4().int & ((1 << 96) - 1))))
    with patch.object(registration, 'TEST_CLIENT_IP', ip):
        suite = unittest.TestSuite([DocumentManagementIntegrationTests('test_document_management')])
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
