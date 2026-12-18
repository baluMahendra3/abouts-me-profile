# Initial application foundation

## Decision and scope

On 18 December 2026 the project owner selected Django and PostgreSQL as the
direction for starting development, following the alternatives in the
[feasibility assessment](architecture-feasibility.md#3-decision-record-application-and-deployment).
Technical-team review, provider selection, costs, operating model and release
approval remain open. Django's 5.2 LTS series is the initial dependency;
supported versions and security updates must be maintained.
On 18 December 2026 the owner chose Django-managed accounts with authenticator
MFA. Email/SMS providers, Google integration and specialist review remain open.

The application lives separately in `webapp`; the root static page is a
placeholder. It begins as a single Django project with one
small core module. Accounts, profiles, templates, billing and support will be
separate logical domains as their designs and acceptance criteria mature; no
microservices or speculative data models are introduced here.

## Configuration and boundaries

- SQLite supports local setup; PostgreSQL is configurable through explicit
  environment variables. An isolated PostgreSQL 16 CI job has passed, but a
  separately provisioned or production server has not been verified. Production
  data location, hosting and backup providers are not selected.
- A secret key must be supplied in the environment. The development server and
  debug mode are not production deployment mechanisms.
- The initial page explicitly states that profile creation is unavailable. It
  does not expose customer data, collect inputs, make payments or call providers.
- The public address-format checker validates syntax and an initial reserved-name
  list without storing or reserving names. It does not establish availability.
  Final reservation must be atomic, consider existing and previously published routes, and
  be rechecked at publication; the full reserved-name policy remains open.
- Template examples offer a temporary text preview. Submitted text is rendered
  for that response, not stored by the application, and responses are marked
  non-cacheable. This is not an account, saved draft, or published profile.
- An internal Account record and Draft persistence foundation use a database
  uniqueness constraint for one draft per account and revision-checked writes
  to reject stale saves. Template selection is optional for existing drafts;
  switching within a profile type retains content and increments the revision.
  The internal open-or-create operation returns whether it created a draft; an
  existing draft is returned unchanged. A future interface must explain the
  one-draft limit and offer to open it, not claim new input was saved.
  Internal revision-checked operations store an ordered selection of up to
  five distinct Economy section types and custom section names. Removing a
  selection does not delete draft text or the hidden section's custom name.
  The provisional section-name limit is 100 characters, counting spaces; confirm
  this rule before customer use. Existing drafts receive empty selections and
  custom names rather than inferred choices. The selection and public example
  use the same section catalog and limit. Per-section content, saved-profile UI
  and publication rules remain open. Rolling back the section-order or
  section-title migrations would discard saved choices or names and requires
  a backup and appropriate approval.
- An internal content-only validation checks a draft revision's required
  category fields, text limits, template compatibility and section state. It
  does not authorize or publish a profile or establish contact verification,
  MFA, payment or subscription eligibility. Any future publication operation
  must independently enforce those gates and atomically recheck the draft
  revision so validation cannot be applied to stale content.
  Cross-category switching is blocked until compatible field mapping is defined.
  They have no public routes, login, published-profile
  link or customer-data safeguards. Callers must derive the owner from a future
  authenticated session, never a client-supplied account ID. Protect account
  deletion while a draft exists until retention rules are implemented.
- Internal draft-review helpers identify candidates after three calendar months
  and permit an optimistic-concurrency-checked extension to a later future
  instant without modifying draft content. As a provisional assumption, the
  calculation uses UTC and clamps a missing day to the end of the target month.
  An unset extension derives the date from the existing creation timestamp, so
  no draft data needs backfilling. Confirm these time rules with the owner before
  customer use. Review candidates can become stale and must be rechecked before
  an authorized action. Staff authorization, audit, review UI, seven-day email
  and SMS reminders, delivery reliability and retention policy remain open.
  There is no automatic deletion or customer notification.
  The nullable review-date migration must be assessed against production data
  before deployment; rolling it back would discard stored extensions and
  requires a backup and appropriate approval.
- A custom Django user model can be linked one-to-one to an Account. Existing
  accounts remain unlinked during migration; no identity is inferred from old
  data. This relationship alone is not verification or authorization.
- Internal password provisioning creates an inactive Django user, hashes the
  password and links it to an unlinked Account in one transaction. It applies
  Django's minimum-eight-character, common-password, numeric-only and available
  user-attribute similarity checks, with a 1,024-character maximum. Similarity
  to signup details cannot yet be assessed because those details are not
  collected. This is not a signup, verification, MFA or sign-in flow.
- Internal email verification issues a single-use token valid for five minutes;
  resend replaces the previous token. Only a token digest is stored. The service
  validates international email syntax without DNS and uses a case-folded,
  normalized unique key for verified addresses. It does not activate users,
  automatically link accounts, send email, or expose an endpoint. Its callers
  must be trusted and must not log secrets or customer addresses.
- The initial verification operation requires a linked account and does not
  change an already verified email. Contact changes, recovery, delivery
  reliability, rate limiting, retention, privacy review and SMTPUTF8 provider
  support remain open. No automatic cleanup of verification records occurs.
- An internal setup operation creates an inactive password identity and email
  challenge in one transaction. Invalid input or a challenge write failure
  rolls back the identity link, and pre-existing contact records are not
  overwritten or automatically linked. The returned token is secret. A caller
  can itself be inside a larger transaction, so future delivery must only occur
  after the outermost commit, with durable failure handling; this operation does
  not deliver email, activate an account or expose signup.
- Internal authenticator enrollment stores a Fernet-encrypted TOTP secret using
  the separate environment-provided `ABOUTS_MFA_ENCRYPTION_KEY`. It uses
  six-digit, 30-second codes with a provisional one-step clock-drift window,
  rejects previously used counters and consecutive identical codes, and does
  not activate users. Provisioning URIs and keys are secrets and must not be
  logged. A missing, invalid or wrong key fails explicitly. Losing or changing
  the key makes stored secrets unreadable; key rotation and recovery are not
  implemented. An identical consecutive code can be rejected until it changes.
  No public route, MFA-enforced sign-in, attempt throttling, lockout or
  support-assisted reset exists. Do not use this foundation with real customer
  data before those controls, secure key operations and independent security
  review. Rolling back its migration would discard enrolled authenticator
  records and requires a backup and appropriate approval.
- Internal sign-in lockout operations record linked-account failures and create
  a 30-minute restriction after five failures in a 15-minute window, including
  the boundary. Attempts during a restriction do not extend it; clock rollback
  fails closed. Each new lockout creates one undelivered notice event in the
  same transaction; an event write failure rolls back and raises an error.
  Historical lockouts are not backfilled. A future flow must fail closed on
  these errors and implement durable, idempotent delivery and retry to a
  verified contact. An
  internal password-plus-authenticator check can resolve a verified email,
  lock and recheck its ownership, then check both factors and record failures.
  Unknown or invalid emails and locked or inactive identities perform dummy
  password work, as do malformed password inputs. For standalone calls this
  work occurs after the service's own transactions; a caller's enclosing
  transaction may still hold locks. This alone does not establish timing or
  enumeration resistance. The check does not issue a session or authorize
  publication. A future public flow must verify anti-enumeration behavior, add
  global/IP throttling, enforce independent factors for every method, manage
  sessions and deliver the required alerts.
  Future contact changes must use a consistent account-then-contact lock order.
  Failure and lockout records currently have no automatic cleanup or tamper-proof
  audit controls. Retention, privacy, notifications, integration and independent
  security review remain open; do not use real customer data. Rolling back the
  migration would discard records and requires backup and appropriate approval.
- No login, signup, session or MFA flow is exposed. Before enabling customer
  access, design and verify contact ownership, independent authenticator
  challenges, recovery, lockout, and server-side binding to the linked account.
  Do not expose default login or admin routes as a substitute for these gates.
- Authentication, customer-data safeguards, production settings, operational
  health checks, observability and deployment need further design and verification.

## Verification and next work

The initial Economy profile content form checks the recorded text limits in
both incomplete and complete modes. Complete mode checks the initial
professional, business and general required fields; incomplete mode permits
empty content. A profile type is needed to choose the initial rules. The
temporary preview and internal draft store use incomplete mode; this is not an
authorization or publication gate:
administrator-configurable categories, field rules, section limits, storage
and revalidation at publication remain to be designed and implemented. The
draft store currently supports only the initial text fields, ordered section
selection, section renaming and same-category template selection; it rejects unknown
fields rather than silently discarding them. Saves must include every supported
field, even when empty, so a partial request cannot erase omitted content. Apart
from the internal review-date helpers above, it does not yet support editing
published profiles, retention decisions, reminders, media, or a customer save interface.
Python character counts are used, including leading and trailing spaces; confirm
user-facing Unicode counting semantics before defining a UI counter.

The foundation's focused tests cover its initial response, unknown routes, and
database configuration including missing and unsupported values. See
[developer setup](../webapp/README.md) for commands and limitations.
Next, review the account and profile models, define a testable first user
journey, verify production PostgreSQL and upgrade procedures, and establish
environment safeguards before implementing sensitive workflows. Provider,
legal, privacy, accessibility, budget and launch gates remain open.
