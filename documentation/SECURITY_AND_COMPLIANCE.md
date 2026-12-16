# Security, Privacy, and Clinical Governance

## 1. Authentication & Access Control
- **Password Security**: Argon2id hashing via `argon2-cffi`.
- **Token Lifecycle**: Short-lived JWT access tokens + database-tracked refresh tokens (`UserSession`) supporting rotation and explicit revocation on logout.
- **Account Lockout**: Temporary lockout after 5 consecutive failed password attempts.
- **Multi-Factor Authentication (MFA)**: RFC 6238 TOTP setup and verification (`/api/v1/auth/mfa/setup`, `/mfa/verify`).
- **Multi-Tenant Isolation**: Every domain model carries `organization_id` and queries route through `TenantScopedRepository` or `assert_same_tenant()`. Cross-tenant access returns `403 TENANT_ISOLATION_VIOLATION`.

## 2. Role-Based Authorization Matrix (Implemented)

| Role | Key Permissions | Restricted Boundaries |
|---|---|---|
| `patient` | `patient:read_self`, `appointment:book_self`, `consent:manage_self` | Cannot read other patients, prescribe, or access hospital ops |
| `doctor` | `patient:*`, `ehr:*`, `prescription:prescribe`, `lab:order`, `telemedicine:conduct`, `break_glass:request` | Cannot perform admin org mutations or pharmacist dispensing |
| `nurse` | `patient:read`, `ehr:read`, `vitals:write`, `nursing:write`, `emergency:triage`, `lab:sample_collect` | Cannot prescribe medications (`403`) or approve discharges |
| `pharmacist` | `prescription:read`, `pharmacy:read/write/dispense` | Cannot issue prescriptions or edit EHR notes |
| `lab_tech` | `lab:read`, `lab:sample_collect`, `lab:result_enter`, `lab:result_verify` | Cannot prescribe medications or modify billing |
| `billing_staff` | `billing:read/write/refund`, `insurance:read/write` | Cannot read unrestricted clinical EHR charts (`403`) |
| `hospital_admin` | `org:*`, `staff:*`, `bed:*`, `audit:read`, `analytics:read` | Scoped to own organization |

## 3. Emergency Break-Glass Access & Audit Integrity
Clinicians with `break_glass:request` can obtain time-limited emergency access (`POST /api/v1/auth/break-glass`) by supplying an explicit clinical justification. Every grant writes an immutable `AuditEvent` (`is_break_glass=True`) visible to administrators for post-access review. Administrators can query tenant action summaries and deterministic SHA-256 chain digests via `GET /api/v1/organizations/audit-events/summary`.

## 4. Phase 17 Platform Hardening Controls
- **Password Policy & Token Diagnostics**: `validate_password_policy()` enforces enterprise complexity rules (minimum length, upper/lower/digit/symbol checks, whitespace rejection), while `inspect_token_metadata()` exposes non-sensitive JWT expiration diagnostics.
- **HTTP Transport & Middleware Hardening**: `RequestContextMiddleware` emits `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `X-Permitted-Cross-Domain-Policies: none`, `Cache-Control: no-store` on `/api/*`, correlation IDs (`X-Request-ID`), sliding-window rate limits, and slow-request warning logs (`slow_request_ms`).
- **Automated Verification**: `tests/security/test_security_and_isolation.py` exercises SQLi resistance, lockout thresholds, forged JWT rejection, RBAC denials, cross-tenant `403` isolation, and isolated audit chain verification.

## 5. Regulatory & Compliance Notice
CareConnect implements privacy-by-design controls (audit trails, consent records, channel PHI redaction, tenant isolation). **No regulatory certification (HIPAA, India DPDP Act, GDPR, or ABDM production accreditation) is claimed**; production operators must complete deployment-specific legal, infrastructure encryption, and compliance audits.
