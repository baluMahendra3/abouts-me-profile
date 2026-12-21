# Initial application foundation

For an updated Release 1 system overview and implementation sequence, see the
[Release 1 application architecture](release-1-architecture.md).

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
  list without storing or reserving names. By default it does not establish
  availability. A separate default-off development setting enables a
  point-in-time database check with live and manual feedback; it is not a
  reservation, complete route-policy check or production abuse control.
  Internal address storage can check point-in-time availability and reserve
  one normalized name per profile using database uniqueness constraints. Its
  reservation operation requires a caller-owned transaction and rechecks the
  name, but it does not authorize or publish a profile or prove that its
  caller's transaction does so. It must not be used for real reservations until
  the complete publication flow, route conflicts, reserved-name policy and
  PostgreSQL behavior in the target environment are verified. An isolated
  PostgreSQL CI suite has passed; this does not verify production. An internal change operation
  requires the expected current name and explicit release confirmation; it
  releases the old name only on transaction commit. It has no customer warning,
  publication-state checks or search-index updates, and retries must recheck
  the current name. Expiry and retention handling are not implemented.
  Rolling back its migration would
  discard reservations and requires a backup and appropriate approval.
- Template examples offer a temporary text preview. Submitted text is rendered
  for that response, not stored by the application, and responses are marked
  non-cacheable and request no indexing. Search engines control their own
  behavior; these directives are not a privacy guarantee. This is not an
  account, saved draft, or published profile. The example's selected section
  slugs can be passed to the temporary editor; both server and browser enforce
  the five-section limit, and hiding Custom text does not discard its input.
  Example sections can be renamed and reordered. JavaScript-disabled selection
  and name changes require form submission; reordering is unavailable.
  About, Services and Achievements have additional temporary text fields; their
  2,000-character limits are provisional and need confirmation. Hiding a
  section does not erase its example text, but none of it is saved.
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
  Drafts can also store About, Services and Achievements text without discarding
  unselected text. Their 2,000-character limit is provisional and requires
  confirmation before customer use.
  The provisional section-name limit is 100 characters, counting spaces; confirm
  this rule before customer use. Existing drafts receive empty selections and
  custom names rather than inferred choices. The selection and public example
  use the same section catalog and limit. A gated development editor now saves
  these draft fields; other per-section content, full customer access and
  publication rules remain open. Rolling back the section-order or
  section-title migrations would discard saved choices or names and requires
  a backup and appropriate approval. Rolling back the section-text migration
  would likewise discard saved text.
- Internal drafts can retain a provisional Economy font/color preset and
  optional search title and description overrides. Without an override, the
  metadata is derived from draft title and description, truncated to 60 and
  200 Python characters respectively. Explicit empty overrides remain empty;
  passing `None` restores the automatic value. Edits use the same owner and
  revision checks as draft content. The temporary example offers preset,
  search and social previews but does not publish, submit indexing requests
  or support social images. Public rendering, escaping, customer review,
  Unicode counting semantics and search-engine behavior remain to be verified.
  Rolling back these migrations would discard saved overrides or presets and
  requires a backup and appropriate approval.
- An internal coupon arithmetic helper calculates a profile-only INR charge
  using integer paise. It accepts at most one fixed or percentage discount and
  caps fixed discounts at the profile price. Percentage discounts are
  provisionally rounded half up to the nearest paise; this rule needs business
  and tax review. A separate precheck evaluates caller-supplied expiry, usage
  and account eligibility facts, treating the expiry instant as exclusive.
  It does not establish coupon existence, trusted time or authoritative usage,
  and requires business confirmation of the expiry rule. Neither helper checks
  tax, other fees or payment authorization.
  Atomic coupon use, checkout, publication and provider integration are not
  implemented; do not use this calculation for customer charges.
- Internal coupon capacity records and transaction-bound reservation operations
  support expiry, usage limits and all-customer or selected-account eligibility.
  Reservation writers lock the profile and then the coupon before counting
  existing reservations; future writers must follow a compatible lock order.
  Retrying an operation returns its original reservation even if the
  coupon is now expired, which is not a new eligibility or payment decision.
  Every reservation continues to count: consumption, release, abandonment
  recovery, coupon codes, discount configuration, authorized administration,
  payment reconciliation and audit are not implemented. Direct database writes
  can bypass these service safeguards. This foundation has no public route and
  must not be used for real coupons. A transaction-bound binding enforces one
  reservation per synthetic logical charge reference and one charge per
  reservation. The reference is not linked to a real charge or payment and
  does not verify its ownership, amount or status; checkout must supply and
  enforce a stable logical-charge identity before use. A combined internal
  operation reserves and binds in one transaction, so a failed binding rolls
  back newly reserved capacity while leaving any earlier reservation intact.
  Rolling back these
  migrations would discard records and requires backup and appropriate approval.
- Internal Economy price records store amounts in paise with effective times.
  A migration seeds the initial INR 999 annual profile price, and a lookup
  selects the latest record effective at a supplied timezone-aware instant.
  An internal breakdown adds explicitly supplied tax and domain, processing
  and agent fees after applying a coupon only to the profile charge. It does
  not calculate tax, establish coupon eligibility or produce a checkout quote.
  A separate helper evaluates a supplied 15-minute window and a supplied
  payment-start time, but neither proves that a payment started nor persists
  or locks a price. Internal no-coupon quote records can retain a price and
  supplied tax/fee snapshot for 15 minutes, with owner-scoped retry and expiry
  checks. The recorded display time is a synthetic creation time, not evidence
  a customer saw or confirmed a quote. Tax and fees are caller-supplied, price
  changes are not coordinated with an authorized administration service, and
  quote rows are not immutable. They do not prove eligibility, start payment or
  authorize publication and must not be used for customer charges. Rolling back
  the quote migration would discard records and requires backup and approval.
  No authorized price-management interface, immutable audit history, quote
  locking, tax, country availability, payment or renewal-price notices exist.
  Do not use these records for customer charges. The seed migration is
  intentionally irreversible; any rollback or data correction needs a backup
  and an approved plan.
- Internal availability bookkeeping can record a synthetic result once per
  journey and five-minute UTC slot. A summary counts expected, successful,
  failed and missing slots and applies the 99% threshold only when no slots
  are missing. A bounded, transactional processor queues an undelivered alert
  after two consecutive failures and waits for missing slots; recovery allows
  a later incident to create another alert. Callers must retry when more checks
  are ready and handle gaps. UTC reporting boundaries are provisional. This
  does not run checks, automatically detect missing schedules, deliver alerts,
  authorize reports or verify payment-provider availability. Results are not
  tamper-proof; do not treat them as operational monitoring. Rolling back its
  migrations would discard observations and alerts and requires a backup and
  appropriate approval.
- An internal LCP helper compares synthetic, prefiltered measurements against
  the three-second/75% rule without rounding fractional milliseconds. Empty
  input yields no verdict. It collects no data and cannot establish that
  samples represent distinct visits or slow-4G users. Measurement setup,
  segmentation, privacy safeguards and owner reporting remain open.
- A disabled-by-default maintenance setting returns a static, non-cacheable
  HTTP 503 message before application routes run. Setting
  `ABOUTS_MAINTENANCE_MODE=1` enables it at application startup; `0` disables
  it and other values fail configuration. It requires the application process
  to be running and does not provide an operator dashboard, automatic outage
  detection or an edge fallback. Planned maintenance still counts against
  the availability target.
- Optional health endpoints are disabled by default. When explicitly enabled,
  `/_health/live/` reports only process liveness, including during maintenance;
  `/_health/database/` executes a simple database query and does not bypass
  maintenance. They do not prove schema, customer journeys or providers are
  ready. Network access restrictions, timeouts, scheduling and alert delivery
  require deployment design and verification.
- Internal support-ticket records support synthetic account or guest requests,
  account-owned profile links, and operation-ID retry detection. Trusted
  callers can read only an account's own tickets, close them and reopen
  resolved tickets with revision checks. A requester can choose or change a
  provisional Low, Normal, High or Urgent priority; creation retries retain
  the initial choice independently of later changes. Creation, status and
  priority writes atomically queue undelivered notification events containing
  the corresponding status and priority; historical tickets are not
  backfilled. A trusted caller can list an account's tickets and read its own
  events in bounded pages. Events do not establish recipient verification, ordering,
  delivery, authorization or retention. Guest profile links and
  guest access are not implemented. Priority choices and category and
  description limits of 100 and 10,000 characters are provisional.
  A default-off development account UI can create and view owner-scoped test
  tickets using an account-verified email, rechecked transactionally, and can
  change their provisional priority and view bounded recorded updates. It does
  not deliver tickets to support or send notifications. Production-ready
  authentication, guest access, staff actions, attachments, audit, delivery,
  retention and privacy controls remain open; do not use real customer data.
  Rolling back its migration
  would discard ticket or notification data and requires a backup and appropriate approval.
- Internal contact-request records support synthetic visitor name, email and
  message storage, operation-ID retries and revision-checked read/unread state.
  Owner-scoped lookup and bounded inbox listings do not grant access merely for
  staff status. List summaries omit the visitor's email and message. Creating a
  request atomically queues undelivered owner-notification and visitor-
  confirmation events. An owner-scoped revision-checked form setting defaults
  off, including for existing profiles; disabling it blocks new requests but
  preserves already-saved requests and their idempotent retries. No-op setting
  and read-state updates atomically recheck the expected revision. A caller-supplied
  disclosure acknowledgement is not proof that an approved privacy notice was
  shown. A default-off development account UI now offers owner-scoped inbox
  and setting pages, but there is no public submission, publication check,
  reply, delivery, abuse protection or retention implementation. Profile ownership transfer
  remains prohibited pending a privacy design. Use synthetic data only; rolling
  back these migrations would discard messages, events or settings and requires
  a backup and appropriate approval.
- A separate internal support-hours helper calculates a provisional two-day
  response target as 18 staffed hours, Monday to Friday, 09:00–18:00 India
  time, using an explicitly supplied holiday-date collection. This
  interpretation and the complete holiday calendar require owner and
  operational confirmation. It is not connected to tickets, alerts or customer
  promises.
- An internal content-only validation checks a draft revision's required
  category fields, text limits, template compatibility and section state. It
  does not authorize or publish a profile or establish contact verification,
  MFA, payment or subscription eligibility. Any future publication operation
  must independently enforce those gates and atomically recheck the draft
  revision so validation cannot be applied to stale content.
  The gated development editor can switch the current common fields across
  categories without deleting them; category-specific media and future-field
  compatibility still require definition. Content-only validation itself does
  not authenticate its caller. The development editor derives its owner from
  the session; production customer-data safeguards and publication remain open.
  Protect account
  deletion while a draft exists until retention rules are implemented.
- Internal profile records support multiple profiles per account. A trusted
  caller can capture a revision-checked snapshot of validated draft content
  without altering the draft or publishing a profile. Profile and draft rows
  are locked while capturing, and snapshot sequence numbers are unique per
  profile. A trusted caller may restore a specifically selected versioned
  snapshot to a draft bound to its profile; an existing draft is returned
  unchanged. Automatic search values and explicit overrides remain distinct.
  The service validates snapshot structure and content before creating a draft;
  schema versions 1, 2 and 3 are supported. Version 1 restores empty section
  text; versions 1 and 2 restore no desired address. Version 3 retains the
  unreserved draft address choice, which may be incomplete and must be
  independently validated before any future publication.
  Snapshot capture uses a caller-supplied
  operation UUID: retrying the same profile, draft and revision returns the
  original snapshot, while reuse for different inputs is rejected. Legacy
  snapshots without an operation ID cannot be retried this way. This does not
  make publication or payment idempotent. Snapshots can contain hidden or
  unselected draft text and must never be served directly. An internal
  owner-scoped preview validates the snapshot and returns only selected
  sections; it excludes a general profile's role and unselected section text.
  This projection is not a public route, authorization decision or publication.
  Snapshots are not database-immutable and have no publication pointer,
  payment or identity authorization, public route, media support or
  customer-data safeguards.
  Profile ownership transfer is not implemented and must not be enabled
  without a specific privacy and authorization design. Those controls,
  retention and independent review remain open; use synthetic data only.
  Rolling back these migrations would discard profile, snapshot, draft
  association or retry-identifier data and requires backup and appropriate
  approval.
- Internal draft-review helpers identify candidates after three calendar months
  and permit an optimistic-concurrency-checked extension to a later future
  instant without modifying draft content. As a provisional assumption, the
  calculation uses UTC and clamps a missing day to the end of the target month.
  An unset extension derives the date from the existing creation timestamp, so
  no draft data needs backfilling. Confirm these time rules with the owner before
  customer use. Review candidates can become stale and must be rechecked before
  an authorized action. Internal candidate discovery and reminder events cover
  the interval between seven days before review and the review time; an event
  may be queued once per review date. Candidate discovery can scan older due
  drafts and needs scaling review before production. It does not
  send email or SMS, and a late queue is not evidence of a seven-day delivery.
  A point-in-time check detects an extended or expired review date but cannot
  guarantee that the date won't change before delivery. Staff authorization,
  audit, review UI, reliable reminder delivery and retention policy remain open.
  There is no automatic deletion or customer notification.
  The nullable review-date migration must be assessed against production data
  before deployment; rolling it back would discard stored extensions and
  requires a backup and appropriate approval. Rolling back the reminder
  migration would discard events and likewise requires backup and approval.
- A custom Django user model can be linked one-to-one to an Account. Existing
  accounts remain unlinked during migration; no identity is inferred from old
  data. This relationship alone is not verification or authorization.
- Internal password provisioning creates an inactive Django user, hashes the
  password and links it to an unlinked Account with an activation marker in
  one transaction. Accounts with existing identity evidence are rejected;
  verified identity linking requires a separate design. It applies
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
- A trusted internal activation operation requires a marker bound to the same
  account and user, a verified email, a confirmed authenticator whose secret
  can be read with the configured key, a usable password and a non-staff user.
  It activates the identity and completes the marker in one transaction.
  Retrying a completed active identity is idempotent; a subsequently disabled
  identity or an unmanaged legacy identity is not activated. Existing
  identities are not backfilled and need separately reviewed reconciliation.
  This does not verify mobile, collect signup data, send notices, issue a
  session or authorize publication. The new marker migration requires an
  upgrade review; rollback would discard activation history and requires a
  backup and approval. A synthetic in-memory forward migration preserved
  existing identity data; PostgreSQL and target environments remain unverified.
- Internal authenticator enrollment stores a Fernet-encrypted TOTP secret using
  the separate environment-provided `ABOUTS_MFA_ENCRYPTION_KEY`. It uses
  six-digit, 30-second codes with a provisional one-step clock-drift window,
  rejects previously used counters and consecutive identical codes, and does
  not activate users. Provisioning URIs and keys are secrets and must not be
  logged. A missing, invalid or wrong key fails explicitly. Losing or changing
  the key makes stored secrets unreadable; key rotation and recovery are not
  implemented. An identical consecutive code can be rejected until it changes.
  No public enrollment route, production-ready sign-in, global throttling or
  support-assisted reset exists. A default-off development sign-in combines
  the password, authenticator and account lockout checks. Do not use this foundation with real customer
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
- A development sign-in/session and draft editor are disabled by default.
  Signup, delivery and customer-ready account setup are not exposed. Before
  enabling customer access, design and verify contact ownership, independent
  authenticator challenges, recovery, lockout, and server-side binding to the
  linked account. Do not expose default login or admin routes as a substitute
  for these gates.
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
draft store supports the initial text fields, ordered section selection,
section renaming and three section-text fields. A gated development editor
also supports category/template changes while retaining these fields; it rejects
unknown content fields rather than silently discarding them. Saves must include
every supported content field, even when empty, so a partial request cannot
erase omitted content. Apart from the internal review-date helpers above, it
does not yet support publication of edits, retention decisions, reminder
delivery, media, or production-ready customer access.
Python character counts are used, including leading and trailing spaces; confirm
user-facing Unicode counting semantics before defining a UI counter.

The foundation's focused tests cover its initial response, unknown routes, and
database configuration including missing and unsupported values. See
[developer setup](../webapp/README.md) for commands and limitations.
Next, review the account and profile models, define a testable first user
journey, verify production PostgreSQL and upgrade procedures, and establish
environment safeguards before implementing sensitive workflows. Provider,
legal, privacy, accessibility, budget and launch gates remain open.
