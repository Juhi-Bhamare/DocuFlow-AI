# DocuFlow AI - Authentication Architecture

## 1. Objective

Implement persistent multi-user authentication with
verified email addresses, verified mobile numbers,
secure passwords and revocable authentication sessions.

Replace temporary development authentication before
public deployment.

## 2. Technology Decisions

- Argon2id using argon2-cffi.
- Email validation using email-validator.
- International phone validation using phonenumbers.
- Python secrets for cryptographic random generation.
- HMAC-SHA256 for OTP protection.
- SHA-256 for random authentication token hashing.
- Python smtplib and email for SMTP delivery.
- Configurable SMS provider integration.
- PostgreSQL for persistent authentication records.
- SQLAlchemy for transactional database operations.
- Alembic for database migrations.
- FastAPI for authentication endpoints.

JWT and Redis are not required for the initial MVP.

## 3. Registration Workflow

1. Collect full name, email address and mobile number.
2. Validate and normalize submitted information.
3. Create a temporary registration challenge.
4. Send an email verification OTP.
5. Verify the submitted email OTP.
6. Send a mobile verification OTP.
7. Verify the submitted mobile OTP.
8. Allow the user to set and confirm a password.
9. Recheck contact uniqueness.
10. Create the verified account transactionally.
11. Consume the registration challenge.
12. Allow the user to log in.

Registration must require a securely generated,
short-lived registration credential.

Verified email and phone details must be bound to
the same registration challenge.

Changing a contact destination invalidates its
previous verification.

Incomplete registration must not grant access to
documents or create an active user account.

Existing accounts must not be claimable through
public registration.

## 4. User Account Fields

Preserve existing user UUIDs and document ownership.

Extend the users table with:

- full_name
- password_hash
- phone_number
- email_verified_at
- phone_verified_at
- is_active
- updated_at

Legacy accounts may have missing authentication fields.

Public registration must create accounts with both
contact methods verified.

Legacy accounts without password hashes cannot
authenticate through the new login system.

Inspect existing data before applying migrations.

## 5. Email Normalization

- Validate email syntax.
- Remove surrounding ASCII spaces.
- Use case-insensitive account identities.
- Convert internationalized domains to ASCII.
- Preserve dots and plus-addressing.
- Reject unsupported mailbox formats.
- Enforce case-insensitive database uniqueness.
- Require OTP verification for email ownership.

Syntax validation does not establish ownership.

## 6. Mobile Number Normalization

Use phonenumbers for parsing and validation.

Store normalized mobile numbers in E.164 format.

Examples:

+919876543210
+14155552671
+447911123456

Examples are illustrative, not verified destinations.

Require an explicit country code.

Enforce uniqueness for non-null normalized
mobile numbers.

Phone syntax validation does not establish ownership.

Require successful SMS OTP verification.

## 7. Password Security

Use Argon2id with the following initial parameters:

- Memory cost: 131072 KiB (128 MiB).
- Time cost: 3 iterations.
- Parallelism: 4.
- Salt length: 16 bytes.
- Hash length: 32 bytes.

Measured median hashing duration: 84.701 ms.
Measured median verification duration: 85.242 ms.

These measurements were collected locally using
seven sequential repetitions.

Password policy:

- Minimum length: 15 characters.
- Maximum length: 128 characters.
- Support Unicode and spaces.
- Normalize Unicode using NFC.
- Preserve case and whitespace.
- Never silently truncate passwords.
- Never store plaintext passwords.
- Require password confirmation during registration.
- Use generic invalid-credential responses.
- Bound concurrent password hashing operations.
- Implement login throttling.
- Add compromised-password screening before
  public deployment.

## 8. OTP Security

Generate six-digit codes using a cryptographically
secure random number generator.

Initial policy:

- OTP validity: 5 minutes.
- Maximum incorrect attempts: 5 per challenge.
- Resend cooldown: 60 seconds.
- Registration challenge lifetime: 30 minutes.

Apply additional cumulative rate limits across
challenges, destinations and client IP addresses.

Resending an OTP must not reset cumulative
attempt or delivery quotas.

Store only keyed OTP digests.

Use HMAC-SHA256 with a dedicated server-side
secret and challenge-specific context.

The OTP digest must be bound to its challenge,
destination, purpose and channel.

Never store plaintext OTPs in PostgreSQL.

Never expose OTPs in API responses or logs.

OTP verification must be atomic.

Successful verification consumes the OTP.

Resending invalidates the previous OTP.

Expired, consumed or exhausted challenges
must reject verification.

Invalidate verification when its parent
registration challenge expires.

Keep registration and password recovery
challenges separate.

## 9. OTP Delivery Architecture

Introduce independent delivery interfaces for:

- Email delivery.
- SMS delivery.

Email implementation:

- SMTP-based delivery.
- Configurable email provider.
- Mailpit or equivalent isolated local testing.

SMS implementation:

- Configurable external SMS provider.
- Simulated delivery for automated local tests.
- Real delivery integration after provider selection.

Real email and SMS delivery require external
infrastructure and network connectivity.

SMS delivery may incur provider charges.

Never allow simulated verification to activate
real production accounts.

Test-only OTP capture must not be available
through public API endpoints.

Store delivery credentials in private environment
configuration excluded from Git.

Implement delivery quotas and failure handling
to prevent abuse and unexpected provider costs.

## 10. Authentication Sessions

Use PostgreSQL-backed opaque random tokens.

- Generate tokens using 256 bits of randomness.
- Store only token hashes in PostgreSQL.
- Access token lifetime: 15 minutes.
- Standard session lifetime: 24 hours.
- Remember-me session lifetime: 7 days.
- Refresh tokens cannot outlive their session.
- Rotate refresh tokens after successful use.
- Retain consumed refresh-token hashes.
- Detect refresh token replay.
- Revoke affected sessions when replay is detected.
- Perform refresh rotation atomically.
- Revoke sessions during logout.
- Reject expired and revoked sessions.
- Reject inactive or unverified accounts.
- Never include tokens in logs.

## 11. Login Workflow

1. Normalize the submitted email.
2. Retrieve the corresponding user.
3. Verify the submitted password.
4. Confirm the account is active.
5. Confirm email and mobile verification.
6. Create an authentication session.
7. Issue access and refresh tokens.

Use generic failure responses and reduce
account-enumeration timing differences.

Apply login throttling before expensive password
verification.

Registration OTP verification is not equivalent
to multi-factor authentication at every login.

## 12. Password Recovery

1. Accept a password recovery request.
2. Return a generic response.
3. Send an OTP to the existing verified email.
4. Verify the OTP.
5. Issue a short-lived, single-use reset credential.
6. Accept and validate the replacement password.
7. Update the password hash transactionally.
8. Consume the reset credential.
9. Revoke all existing authentication sessions.
10. Require a new login.

Do not disclose whether an account exists.

Do not allow password recovery to modify
the account's verified contact information.

## 13. Password Change

Require an authenticated session and the
current password.

Validate the replacement password and
confirmation.

Update the stored password hash.

Revoke existing sessions and require
fresh authentication.

## 14. Database Architecture

Extend the existing users table.

Introduce tables for:

1. Authentication sessions.
2. Refresh token history.
3. Pending registrations.
4. OTP verification challenges.
5. Password reset credentials.

Introduce persistent rate-limit tracking as needed.

Finalize exact table definitions before migration.

Use foreign keys, unique constraints, indexes
and transactional updates.

Preserve existing documents, financial records
and document ownership relationships.

## 15. Planned Authentication Endpoints

POST /api/v1/auth/register/start
POST /api/v1/auth/register/verify-email
POST /api/v1/auth/register/send-phone-otp
POST /api/v1/auth/register/verify-phone
POST /api/v1/auth/register/resend-otp
POST /api/v1/auth/register/complete

POST /api/v1/auth/login
POST /api/v1/auth/refresh
POST /api/v1/auth/logout

POST /api/v1/auth/password/forgot
POST /api/v1/auth/password/verify-otp
POST /api/v1/auth/password/reset
POST /api/v1/auth/password/change

GET /api/v1/auth/me

Endpoint contracts may be refined during
implementation.

Replace development authentication on all six
existing document management endpoints.

Derive account identity from validated
authentication sessions.

Never trust client-supplied ownership identifiers.

## 16. Frontend Security

- Keep access tokens in application memory.
- Use HttpOnly refresh-token cookies.
- Apply appropriate SameSite and Secure attributes.
- Implement CSRF protection.
- Do not store tokens in localStorage.
- Mask contact destinations where appropriate.
- Do not expose passwords or OTPs in browser logs.
- Configure HTTPS before public deployment.

## 17. Testing Requirements

- Password hashing and verification.
- Email normalization.
- International phone normalization.
- Duplicate contact prevention.
- Email OTP verification.
- Mobile OTP verification.
- OTP expiration.
- Incorrect OTP attempt limits.
- Resend cooldown and cumulative quotas.
- OTP replay prevention.
- Cross-purpose challenge rejection.
- Registration challenge expiration.
- Incomplete registration protection.
- Concurrent verification protection.
- Secure password recovery.
- Password reset credential consumption.
- Login throttling.
- Token expiration.
- Refresh rotation and replay detection.
- Concurrent refresh protection.
- Logout and session revocation.
- Inactive and unverified account rejection.
- Cross-account document isolation.
- Existing document ownership preservation.
- Database migration verification.
- End-to-end authentication regression testing.

## 18. Current Limitations

This document describes planned architecture.

Real SMS delivery may require paid infrastructure.

Email and phone verification establish access
to contact methods, not legal identity.

SMS verification is vulnerable to SIM swapping,
phishing and other telecom-related risks.

Registration verification does not constitute
ongoing login MFA.

Future authentication improvements may include
passkeys or authenticator-app verification.

Production deployment requires additional security,
privacy, abuse-prevention and operational controls.

## 19. Security References

OWASP Password Storage Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html

OWASP Authentication Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html

OWASP Session Management Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html

OWASP Multifactor Authentication Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html

OWASP Email Validation and Verification Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Email_Validation_and_Verification_Cheat_Sheet.html

OWASP Forgot Password Cheat Sheet:
https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html

RFC 9700 - OAuth 2.0 Security Best Current Practice:
https://www.rfc-editor.org/rfc/rfc9700.html