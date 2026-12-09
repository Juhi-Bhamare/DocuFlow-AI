import unittest
from unittest.mock import MagicMock
from uuid import uuid4
from backend.app.schemas.contact_change import ContactChangeRequest, ContactChangeVerify
from backend.app.services.contact_change_service import ContactChangeService, ContactValidationError, ContactRateLimitError
from backend.app.services.email_delivery_service import EmailDeliveryService
from backend.app.services.sms_delivery_service import build_sms_message
from pydantic import ValidationError

class ContactBatchTests(unittest.TestCase):
    def test_email_context(self):
        p,c,d,_ = ContactChangeService._context("email", "NEW@example.com")
        self.assertEqual((p,c,d), ("email_change", "email", "new@example.com"))
    def test_phone_context(self):
        p,c,d,_ = ContactChangeService._context("phone", "+918123456789")
        self.assertEqual((p,c,d), ("phone_change", "sms", "+918123456789"))
    def test_invalid_destination(self):
        with self.assertRaises(ContactValidationError):
            ContactChangeService._context("email", "invalid")
    def test_invalid_kind(self):
        with self.assertRaises(ContactValidationError):
            ContactChangeService._context("other", "new@example.com")
    def test_password_required(self):
        with self.assertRaises(ValidationError):
            ContactChangeRequest(kind="email", destination="new@example.com")
    def test_owner_injection_rejected(self):
        with self.assertRaises(ValidationError):
            ContactChangeRequest(kind="email", destination="new@example.com", current_password="test", user_id=str(uuid4()))
    def test_otp_format(self):
        with self.assertRaises(ValidationError):
            ContactChangeVerify(kind="email", destination="new@example.com", current_password="test", challenge_id=uuid4(), code="123")
    def test_delivery_purposes(self):
        self.assertIn("email_change", EmailDeliveryService.SUPPORTED_PURPOSES)
        self.assertEqual(build_sms_message("+918123456789", "012345", "phone_change").purpose, "phone_change")
    def test_rate_limit_before_authentication(self):
        args = [MagicMock() for _ in range(7)]
        service = ContactChangeService(*args)
        service.limiter.reserve.return_value.allowed = False
        service.limiter.reserve.return_value.retry_after_seconds = 30
        with self.assertRaises(ContactRateLimitError):
            service.request(kind="email", destination="new@example.com", current_password="test", access_token="invalid", client_ip="192.0.2.1")
        service.access.authenticate.assert_not_called()

if __name__ == "__main__":
    unittest.main(verbosity=2)
