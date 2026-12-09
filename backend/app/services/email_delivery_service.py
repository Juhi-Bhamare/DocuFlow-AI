# DOCUFLOW AI - SECURE EMAIL OTP DELIVERY SERVICE

import re
import ssl
import smtplib

from dataclasses import dataclass, field
from email.message import EmailMessage

from pydantic import SecretStr

from .email_service import (
    normalize_email,
    EmailValidationError
)

from .otp_service import OTPService


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class EmailDeliveryConfigurationError(ValueError):
    """Invalid email delivery configuration."""


class EmailDeliveryValidationError(ValueError):
    """Invalid email delivery request."""


class EmailDeliveryError(RuntimeError):
    """Email delivery could not be completed."""


# ==========================================
# 2. SMTP CONFIGURATION
# ==========================================

@dataclass(frozen=True)
class EmailDeliverySettings:

    host: str
    port: int
    mode: str
    sender_email: str

    username: str | None = field(
        default=None,
        repr=False
    )

    password: SecretStr | None = field(
        default=None,
        repr=False
    )

    timeout_seconds: int = 15

    def __post_init__(self):

        if (
            not isinstance(self.host, str)
            or not 1 <= len(self.host) <= 253
            or re.fullmatch(
                r"[A-Za-z0-9.:\-]+",
                self.host
            ) is None
        ):

            raise EmailDeliveryConfigurationError(
                "Invalid SMTP hostname."
            )

        if (
            type(self.port) is not int
            or not 1 <= self.port <= 65535
        ):

            raise EmailDeliveryConfigurationError(
                "Invalid SMTP port."
            )

        if self.mode not in (
            "local_plaintext",
            "starttls",
            "implicit_tls"
        ):

            raise EmailDeliveryConfigurationError(
                "Unsupported SMTP connection mode."
            )

        if (
            type(self.timeout_seconds) is not int
            or not 1 <= self.timeout_seconds <= 60
        ):

            raise EmailDeliveryConfigurationError(
                "Invalid SMTP timeout."
            )

        try:

            normalized_sender = normalize_email(
                self.sender_email
            )

        except EmailValidationError:

            raise EmailDeliveryConfigurationError(
                "Invalid sender email address."
            ) from None

        object.__setattr__(
            self,
            "sender_email",
            normalized_sender
        )

        # Credentials must be supplied together.

        if (self.username is None) != (
            self.password is None
        ):

            raise EmailDeliveryConfigurationError(
                "Incomplete SMTP credentials."
            )

        if self.username is not None:

            if (
                not isinstance(self.username, str)
                or not self.username.strip()
                or any(
                    ord(character) < 32
                    or ord(character) == 127

                    for character in self.username
                )
                or not isinstance(
                    self.password,
                    SecretStr
                )
                or not self.password.get_secret_value()
            ):

                raise EmailDeliveryConfigurationError(
                    "Invalid SMTP credentials."
                )

        # Unencrypted SMTP is permitted only for
        # a local development mail server.

        if self.mode == "local_plaintext":

            if self.host not in (
                "127.0.0.1",
                "::1"
            ):

                raise EmailDeliveryConfigurationError(
                    "Plaintext SMTP requires a loopback address."
                )

            if self.username is not None:

                raise EmailDeliveryConfigurationError(
                    "Plaintext SMTP cannot use credentials."
                )


# ==========================================
# 3. EMAIL DELIVERY SERVICE
# ==========================================

class EmailDeliveryService:

    SUPPORTED_PURPOSES = (
        "registration",
        "password_reset",
        "email_change"
    )

    def __init__(
        self,
        settings: EmailDeliverySettings
    ):

        if not isinstance(
            settings,
            EmailDeliverySettings
        ):

            raise EmailDeliveryConfigurationError(
                "Invalid email delivery settings."
            )

        self._settings = settings

    # ======================================
    # 4. BUILD OTP EMAIL
    # ======================================

    def build_otp_message(
        self,
        recipient: str,
        code: str,
        purpose: str
    ) -> EmailMessage:

        if purpose not in self.SUPPORTED_PURPOSES:

            raise EmailDeliveryValidationError(
                "Unsupported email verification purpose."
            )

        if not OTPService.is_valid_code(code):

            raise EmailDeliveryValidationError(
                "Invalid verification code."
            )

        try:

            recipient = normalize_email(
                recipient
            )

        except EmailValidationError:

            raise EmailDeliveryValidationError(
                "Invalid recipient email address."
            ) from None

        message = EmailMessage()

        message["From"] = self._settings.sender_email
        message["To"] = recipient

        if purpose == "registration":

            message["Subject"] = (
                "Verify your DocuFlow AI account"
            )

            introduction = (
                "Thank you for registering with DocuFlow AI."
            )

            instruction = (
                "Enter this code to verify your email address."
            )

        elif purpose == "email_change":
            message["Subject"] = "Verify your new DocuFlow AI email"
            introduction = "A change of email address was requested."
            instruction = "Enter this code to confirm your new email address."

        else:

            message["Subject"] = (
                "Reset your DocuFlow AI password"
            )

            introduction = (
                "We received a password reset request "
                "for your DocuFlow AI account."
            )

            instruction = (
                "Enter this code to continue resetting "
                "your password."
            )

        body = (
            "Hello,\n\n"
            f"{introduction}\n\n"
            f"{instruction}\n\n"
            f"Your verification code: {code}\n\n"
            "This code is temporary and can only be used once.\n"
            "Never share this verification code with anyone.\n\n"
            "If you did not request this code, "
            "you can ignore this email.\n\n"
            "Regards,\n"
            "The DocuFlow AI Team\n"
        )

        message.set_content(body)

        return message

    # ======================================
    # 5. VERIFY SMTP GREETING
    # ======================================

    @staticmethod
    def _verify_greeting(client):

        status, _ = client.ehlo()

        if status != 250:

            raise EmailDeliveryError(
                "SMTP server greeting failed."
            )

    # ======================================
    # 6. SEND OTP EMAIL
    # ======================================

    def send_otp(
        self,
        recipient: str,
        code: str,
        purpose: str
    ) -> None:

        # Validate input before opening a connection.

        message = self.build_otp_message(
            recipient,
            code,
            purpose
        )

        settings = self._settings

        client = None

        try:

            if settings.mode == "implicit_tls":

                client = smtplib.SMTP_SSL(
                    host=settings.host,
                    port=settings.port,
                    timeout=settings.timeout_seconds,
                    context=ssl.create_default_context()
                )

                self._verify_greeting(client)

            else:

                client = smtplib.SMTP(
                    host=settings.host,
                    port=settings.port,
                    timeout=settings.timeout_seconds
                )

                self._verify_greeting(client)

                if settings.mode == "starttls":

                    # Never downgrade to plaintext if
                    # encrypted connection setup fails.

                    client.starttls(
                        context=ssl.create_default_context()
                    )

                    self._verify_greeting(client)

            # Authentication takes place only after
            # establishing an encrypted connection.

            if settings.username is not None:

                client.login(
                    settings.username,
                    settings.password.get_secret_value()
                )

            refused = client.send_message(
                message,
                from_addr=settings.sender_email,
                to_addrs=[str(message["To"])]
            )

            if refused:

                raise EmailDeliveryError(
                    "SMTP server rejected the message."
                )

        except (
            smtplib.SMTPException,
            OSError,
            UnicodeError
        ):

            # Do not expose provider responses,
            # recipient details, OTPs or credentials.

            raise EmailDeliveryError(
                "Unable to deliver verification email."
            ) from None

        finally:

            if client is not None:

                try:

                    client.close()

                except (
                    smtplib.SMTPException,
                    OSError
                ):

                    pass


# ==========================================
# 7. AUTOMATED EMAIL DELIVERY TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from unittest.mock import patch


    class EmailDeliveryServiceTests(unittest.TestCase):

        def setUp(self):

            self.settings = EmailDeliverySettings(
                host="127.0.0.1",
                port=1025,
                mode="local_plaintext",
                sender_email="security@example.com"
            )

            self.service = EmailDeliveryService(
                self.settings
            )

            self.recipient = "customer@example.com"
            self.code = "012345"

        def secure_settings(
            self,
            mode="starttls"
        ):

            return EmailDeliverySettings(
                host="smtp.example.com",
                port=587 if mode == "starttls" else 465,
                mode=mode,
                sender_email="security@example.com",
                username="smtp-user@example.com",
                password=SecretStr(
                    "synthetic-smtp-password"
                )
            )

        @staticmethod
        def prepare_client(factory):

            client = factory.return_value

            client.ehlo.return_value = (
                250,
                b"OK"
            )

            client.send_message.return_value = {}

            return client

        def test_valid_settings_and_secret_masking(self):

            settings = self.secure_settings()

            self.assertNotIn(
                "synthetic-smtp-password",
                repr(settings)
            )

            self.assertNotIn(
                "smtp-user@example.com",
                repr(settings)
            )

            self.assertEqual(
                settings.port,
                587
            )

        def test_invalid_connection_settings(self):

            invalid_options = (
                {"host": "https://example.com"},
                {"host": "smtp.example.com"},
                {"port": 0},
                {"port": 65536},
                {"mode": "unsupported"},
                {"timeout_seconds": 0},
                {"timeout_seconds": 61}
            )

            for overrides in invalid_options:

                options = {
                    "host": "127.0.0.1",
                    "port": 1025,
                    "mode": "local_plaintext",
                    "sender_email": "security@example.com"
                }

                options.update(overrides)

                with self.assertRaises(
                    EmailDeliveryConfigurationError
                ):

                    EmailDeliverySettings(**options)

        def test_invalid_sender_and_credentials(self):

            invalid_options = (
                {"sender_email": "invalid-email"},
                {"username": "user"},
                {"password": SecretStr("password")},
                {
                    "username": "user",
                    "password": SecretStr("password")
                }
            )

            for overrides in invalid_options:

                options = {
                    "host": "127.0.0.1",
                    "port": 1025,
                    "mode": "local_plaintext",
                    "sender_email": "security@example.com"
                }

                options.update(overrides)

                with self.assertRaises(
                    EmailDeliveryConfigurationError
                ):

                    EmailDeliverySettings(**options)

        def test_registration_email_content(self):

            message = self.service.build_otp_message(
                self.recipient,
                self.code,
                "registration"
            )

            self.assertEqual(
                str(message["Subject"]),
                "Verify your DocuFlow AI account"
            )

            self.assertIn(
                self.code,
                message.get_content()
            )

            self.assertNotIn(
                self.code,
                str(message["Subject"])
            )

            self.assertEqual(
                str(message["To"]),
                self.recipient
            )

        def test_password_reset_email_content(self):

            message = self.service.build_otp_message(
                self.recipient,
                self.code,
                "password_reset"
            )

            self.assertEqual(
                str(message["Subject"]),
                "Reset your DocuFlow AI password"
            )

            self.assertIn(
                self.code,
                message.get_content()
            )

        def test_invalid_requests_do_not_connect(self):

            invalid_requests = (
                ("invalid-email", self.code, "registration"),
                (self.recipient, "12345", "registration"),
                (self.recipient, "abcdef", "registration"),
                (self.recipient, self.code, "unsupported"),
                (
                    "user@example.com\nBcc: other@example.com",
                    self.code,
                    "registration"
                )
            )

            with patch.object(
                smtplib,
                "SMTP"
            ) as smtp:

                for arguments in invalid_requests:

                    with self.assertRaises(
                        EmailDeliveryValidationError
                    ):

                        self.service.send_otp(*arguments)

                smtp.assert_not_called()

        def test_local_smtp_delivery(self):

            with patch.object(
                smtplib,
                "SMTP"
            ) as smtp:

                client = self.prepare_client(smtp)

                self.service.send_otp(
                    self.recipient,
                    self.code,
                    "registration"
                )

                smtp.assert_called_once_with(
                    host="127.0.0.1",
                    port=1025,
                    timeout=15
                )

                client.send_message.assert_called_once()
                client.starttls.assert_not_called()
                client.login.assert_not_called()
                client.close.assert_called_once()

        def test_starttls_before_authentication(self):

            service = EmailDeliveryService(
                self.secure_settings()
            )

            with patch.object(
                smtplib,
                "SMTP"
            ) as smtp:

                client = self.prepare_client(smtp)

                service.send_otp(
                    self.recipient,
                    self.code,
                    "registration"
                )

                operations = [
                    call[0]
                    for call in client.method_calls
                ]

                self.assertEqual(
                    operations,
                    [
                        "ehlo",
                        "starttls",
                        "ehlo",
                        "login",
                        "send_message",
                        "close"
                    ]
                )

                tls_context = (
                    client.starttls.call_args
                    .kwargs["context"]
                )

                self.assertTrue(
                    tls_context.check_hostname
                )

                self.assertEqual(
                    tls_context.verify_mode,
                    ssl.CERT_REQUIRED
                )

        def test_implicit_tls_delivery(self):

            service = EmailDeliveryService(
                self.secure_settings("implicit_tls")
            )

            with patch.object(
                smtplib,
                "SMTP_SSL"
            ) as smtp:

                client = self.prepare_client(smtp)

                service.send_otp(
                    self.recipient,
                    self.code,
                    "registration"
                )

                smtp.assert_called_once()

                self.assertEqual(
                    smtp.call_args.kwargs["port"],
                    465
                )

                client.login.assert_called_once()
                client.starttls.assert_not_called()
                client.send_message.assert_called_once()
                client.close.assert_called_once()

        def test_rejected_recipient(self):

            with patch.object(
                smtplib,
                "SMTP"
            ) as smtp:

                client = self.prepare_client(smtp)

                client.send_message.return_value = {
                    self.recipient: (
                        550,
                        b"Recipient rejected"
                    )
                }

                with self.assertRaises(
                    EmailDeliveryError
                ):

                    self.service.send_otp(
                        self.recipient,
                        self.code,
                        "registration"
                    )

                client.close.assert_called_once()

        def test_safe_transport_errors(self):

            with patch.object(
                smtplib,
                "SMTP"
            ) as smtp:

                client = self.prepare_client(smtp)

                client.send_message.side_effect = (
                    smtplib.SMTPException(
                        "PRIVATE_PROVIDER_RESPONSE"
                    )
                )

                with self.assertRaises(
                    EmailDeliveryError
                ) as captured:

                    self.service.send_otp(
                        self.recipient,
                        self.code,
                        "registration"
                    )

                self.assertNotIn(
                    "PRIVATE_PROVIDER_RESPONSE",
                    str(captured.exception)
                )

                self.assertNotIn(
                    self.code,
                    str(captured.exception)
                )

                client.close.assert_called_once()

        def test_tls_failure_prevents_delivery(self):

            service = EmailDeliveryService(
                self.secure_settings()
            )

            with patch.object(
                smtplib,
                "SMTP"
            ) as smtp:

                client = self.prepare_client(smtp)

                client.starttls.side_effect = (
                    smtplib.SMTPNotSupportedError(
                        "TLS unavailable"
                    )
                )

                with self.assertRaises(
                    EmailDeliveryError
                ):

                    service.send_otp(
                        self.recipient,
                        self.code,
                        "registration"
                    )

                client.login.assert_not_called()
                client.send_message.assert_not_called()
                client.close.assert_called_once()


    unittest.main(verbosity=2)
