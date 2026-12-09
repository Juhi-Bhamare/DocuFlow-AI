# DOCUFLOW AI - SMS OTP DELIVERY SERVICE

from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Protocol

from .phone_service import (
    normalize_phone_number,
    PhoneValidationError
)

from .otp_service import OTPService


# ==========================================
# 1. SECURITY CONFIGURATION
# ==========================================

MAX_LOCAL_MESSAGES = 100

SUPPORTED_SMS_PURPOSES = (
    "registration",
    "phone_change",
)


# ==========================================
# 2. CUSTOM EXCEPTIONS
# ==========================================

class SMSDeliveryConfigurationError(ValueError):
    """Invalid SMS delivery configuration."""


class SMSDeliveryValidationError(ValueError):
    """Invalid SMS delivery request."""


class SMSDeliveryError(RuntimeError):
    """SMS delivery could not be completed."""


# ==========================================
# 3. SMS DELIVERY INTERFACE
# ==========================================

class SMSDeliveryService(Protocol):

    def send_otp(
        self,
        recipient: str,
        code: str,
        purpose: str
    ) -> None:
        ...


# ==========================================
# 4. LOCAL SMS MESSAGE STRUCTURE
# ==========================================

@dataclass(frozen=True)
class LocalSMSMessage:

    recipient: str = field(repr=False)

    body: str = field(repr=False)

    purpose: str


# ==========================================
# 5. SMS MESSAGE VALIDATION
# ==========================================

def build_sms_message(
    recipient: str,
    code: str,
    purpose: str
) -> LocalSMSMessage:

    if purpose not in SUPPORTED_SMS_PURPOSES:

        raise SMSDeliveryValidationError(
            "Unsupported SMS verification purpose."
        )

    if not OTPService.is_valid_code(code):

        raise SMSDeliveryValidationError(
            "Invalid SMS verification code."
        )

    try:

        normalized_recipient = (
            normalize_phone_number(recipient)
        )

    except PhoneValidationError:

        raise SMSDeliveryValidationError(
            "Invalid SMS recipient."
        ) from None

    body = (
        f"DocuFlow AI: Your verification code is {code}. "
        "Use it to verify your mobile number. "
        "Never share this code."
    )

    return LocalSMSMessage(
        recipient=normalized_recipient,
        body=body,
        purpose=purpose
    )


# ==========================================
# 6. LOCAL SMS DELIVERY ADAPTER
# ==========================================

class LocalSMSDeliveryService:

    def __init__(
        self,
        app_env: str
    ):

        # Simulated SMS delivery must never
        # be enabled in production.

        if app_env not in (
            "development",
            "test"
        ):

            raise SMSDeliveryConfigurationError(
                "Local SMS delivery is restricted "
                "to development and testing."
            )

        self._messages = deque(
            maxlen=MAX_LOCAL_MESSAGES
        )

        self._lock = Lock()

    # ======================================
    # 7. SIMULATED SMS DELIVERY
    # ======================================

    def send_otp(
        self,
        recipient: str,
        code: str,
        purpose: str
    ) -> None:

        message = build_sms_message(
            recipient,
            code,
            purpose
        )

        with self._lock:

            self._messages.append(message)

        # No real SMS is sent.
        # No OTP or recipient is logged.

    # ======================================
    # 8. LOCAL TEST INBOX
    # ======================================

    def drain_messages(
        self
    ) -> tuple[LocalSMSMessage, ...]:

        """Retrieve and remove simulated test messages."""

        with self._lock:

            messages = tuple(self._messages)

            self._messages.clear()

        return messages

    def message_count(self) -> int:

        with self._lock:

            return len(self._messages)


# ==========================================
# 9. AUTOMATED SMS DELIVERY TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from concurrent.futures import ThreadPoolExecutor


    class SMSDeliveryServiceTests(unittest.TestCase):

        def setUp(self):

            self.service = LocalSMSDeliveryService(
                app_env="test"
            )

            self.recipient = "+918123456789"

            self.code = "012345"

        def test_registration_sms_delivery(self):

            self.service.send_otp(
                self.recipient,
                self.code,
                "registration"
            )

            self.assertEqual(
                self.service.message_count(),
                1
            )

            messages = self.service.drain_messages()

            self.assertEqual(len(messages), 1)

            message = messages[0]

            self.assertEqual(
                message.recipient,
                self.recipient
            )

            self.assertEqual(
                message.purpose,
                "registration"
            )

            self.assertIn(
                self.code,
                message.body
            )

        def test_phone_number_normalization(self):

            message = build_sms_message(
                "+91 81234 56789",
                self.code,
                "registration"
            )

            self.assertEqual(
                message.recipient,
                self.recipient
            )

        def test_otp_leading_zeros_preserved(self):

            message = build_sms_message(
                self.recipient,
                "000123",
                "registration"
            )

            self.assertIn(
                "000123",
                message.body
            )

        def test_invalid_recipient_rejected(self):

            for recipient in (
                "",
                "invalid",
                "12345",
                "8123456789"
            ):

                with self.assertRaises(
                    SMSDeliveryValidationError
                ):

                    self.service.send_otp(
                        recipient,
                        self.code,
                        "registration"
                    )

            self.assertEqual(
                self.service.message_count(),
                0
            )

        def test_invalid_otp_rejected(self):

            for code in (
                "",
                "12345",
                "1234567",
                "abcdef",
                "１２３４５６"
            ):

                with self.assertRaises(
                    SMSDeliveryValidationError
                ):

                    self.service.send_otp(
                        self.recipient,
                        code,
                        "registration"
                    )

            self.assertEqual(
                self.service.message_count(),
                0
            )

        def test_unsupported_purpose_rejected(self):

            for purpose in (
                "password_reset",
                "login",
                "unsupported"
            ):

                with self.assertRaises(
                    SMSDeliveryValidationError
                ):

                    self.service.send_otp(
                        self.recipient,
                        self.code,
                        purpose
                    )

        def test_production_simulation_rejected(self):

            for environment in (
                "production",
                "staging",
                "",
                "unsupported"
            ):

                with self.assertRaises(
                    SMSDeliveryConfigurationError
                ):

                    LocalSMSDeliveryService(
                        app_env=environment
                    )

        def test_development_mode_allowed(self):

            service = LocalSMSDeliveryService(
                app_env="development"
            )

            self.assertEqual(
                service.message_count(),
                0
            )

        def test_sensitive_message_representation(self):

            message = build_sms_message(
                self.recipient,
                self.code,
                "registration"
            )

            self.assertNotIn(
                self.recipient,
                repr(message)
            )

            self.assertNotIn(
                self.code,
                repr(message)
            )

        def test_inbox_drain_removes_messages(self):

            self.service.send_otp(
                self.recipient,
                self.code,
                "registration"
            )

            messages = self.service.drain_messages()

            self.assertEqual(len(messages), 1)

            self.assertEqual(
                self.service.message_count(),
                0
            )

            self.assertEqual(
                self.service.drain_messages(),
                ()
            )

        def test_bounded_message_storage(self):

            for number in range(
                MAX_LOCAL_MESSAGES + 5
            ):

                self.service.send_otp(
                    self.recipient,
                    f"{number:06d}",
                    "registration"
                )

            self.assertEqual(
                self.service.message_count(),
                MAX_LOCAL_MESSAGES
            )

            messages = self.service.drain_messages()

            self.assertIn(
                "000005",
                messages[0].body
            )

        def test_concurrent_message_delivery(self):

            def deliver(number):

                self.service.send_otp(
                    self.recipient,
                    f"{number:06d}",
                    "registration"
                )

            with ThreadPoolExecutor(
                max_workers=8
            ) as executor:

                list(
                    executor.map(
                        deliver,
                        range(20)
                    )
                )

            self.assertEqual(
                self.service.message_count(),
                20
            )

            messages = self.service.drain_messages()

            self.assertEqual(
                len({
                    message.body
                    for message in messages
                }),
                20
            )


    unittest.main(verbosity=2)