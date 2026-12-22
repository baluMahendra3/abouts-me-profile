# Release 1 application architecture

**Updated:** 21 December 2026

**Status:** working implementation design, not release approval

## What has already been decided?

Yes. The owner selected **Django and PostgreSQL**, with Django-managed accounts
and authenticator MFA, on 18 December 2026. Start with one modular application,
not independent microservices. The [foundation architecture](foundation-architecture.md)
records that decision and the existing building blocks; the earlier
[feasibility assessment](architecture-feasibility.md) describes alternatives,
journeys, risks and cost questions. This document connects those decisions to
the current code and the remaining Release 1 implementation.

The [business context](business-context.md#first-release-scope) remains the
source of product requirements. Recommendations below are not evidence of
implementation, provider selection, legal approval or launch readiness.

## System overview

```text
 Visitors, customers, staff
             |
        HTTPS / browser
             |
   Django server-rendered web application
   +------------------------------------------------------------+
   | Public examples and profiles | Accounts, sessions and MFA  |
   | Draft editor and preview    | Support, moderation, admin  |
   | Publication and addresses  | Billing and subscriptions   |
   +------------------------------------------------------------+
        |                     |                        |
    PostgreSQL          Private media store     Worker / scheduler
  system of record      validated uploads       reminders, outbox,
  and constraints       and attachments         reconciliation
                                                       |
                                        Email / SMS / payment provider
```

Only the Django foundation and parts of its database services currently exist.
Public profiles, media storage, background workers, delivery and payment
providers are **target components**, not deployed services. India-region
hosting and storage are required by the business scope; providers, costs and
actual data flows are not yet verified.

### Current implementation

| Area | Evidence and limits |
| --- | --- |
| Public pages | [URLs](../webapp/config/urls.py) expose a home page, five example templates, a temporary preview and an address-format checker. A development-only availability check is default-off and never reserves a name. The preview is not a saved or published profile. |
| Identity | [Identity services](../webapp/identity/) provision inactive users, verify email tokens, confirm an authenticator and internally activate eligible newly provisioned identities. The development sign-in/session flow is default-off. Signup, email delivery, mobile OTP, Google and recovery are not implemented. |
| Profiles | A default-off [draft editor and private preview](../webapp/core/draft_views.py) identify the owner from the signed-in session and support draft saves and an in-browser live preview. [Draft services](../webapp/core/drafts.py) provide revision checks; [snapshot services](../webapp/core/profile_snapshots.py) support internal recovery. These services neither publish nor independently authenticate callers. |
| Money | [Pricing](../webapp/core/pricing.py), synthetic [quotes](../webapp/core/checkout_quotes.py), [coupon codes and discounts](../webapp/core/coupon_codes.py) and [coupon reservations](../webapp/core/coupon_reservations.py) are internal foundations only. Code-based reservation locks the owned profile and current coupon, then checks and binds synthetic capacity atomically; it does not snapshot a price or authorize a charge. |
| Contact and support | [Contact requests](../webapp/core/contact_requests.py) and [tickets](../webapp/core/support_tickets.py) support synthetic records and undelivered events. Default-off [contact](../webapp/core/contact_views.py) and account [support](../webapp/core/support_views.py) pages expose only the signed-in owner's synthetic records; resolved test tickets can be reopened with a revision check. A separately gated guest form records unlinked test tickets using reserved example email domains, without delivery or tracking. A separate default-off [test-feedback flow](../webapp/core/feedback_views.py) records synthetic entries and limits review to active staff with an explicit permission; it is not production staff authorization or delivery. Internal [test-report intake](../webapp/core/profile_reports.py) and separately gated [test review](../webapp/core/profile_report_views.py) provide no public submission, notification or moderation; production role, privacy and audit controls remain open. Public contact submission, replies, production guest support and delivery remain open. |
| Operations | SQLite is the local default; an isolated PostgreSQL CI job has previously passed, not for every subsequent change. Default-off process-liveness and database-connectivity endpoints are narrow checks, not release readiness. The static maintenance response and synthetic monitoring helpers are not a production hosting or monitoring solution. |

Use synthetic data only. See the [application README](../webapp/README.md) for
setup, feature flags, tests and current limitations.

## Architecture principles

The owner prefers a **modular monolith with lightweight domain-driven design,
clean separation and hexagonal boundaries**. Apply these as practical design
constraints, not as a requirement to add layers or services everywhere.

| Principle | How we apply it | Current status / constraint |
| --- | --- | --- |
| Modular, cohesive domains | Group identity, profiles, billing, support and operations by business capability; expose narrow operations instead of accessing another domain's internals freely. | Logical domains exist, but much implementation still lives in `core`; stronger boundaries are incremental work, not a completed separation. |
| Clean / hexagonal design | Keep business decisions and invariants in testable application/domain services. Isolate HTTP, database and real external-provider details at their boundaries; inject or adapt external services where a real integration needs it. | Existing services still use Django ORM directly. They are not database-independent; separate them only where the change provides a clear testing or integration benefit. |
| API-first contracts | Define inputs, authorization, errors, idempotency, versioning and ownership for each cross-boundary operation before connecting a consumer. Use HTTP APIs where independently needed, and typed service contracts inside the monolith. | Existing HTML routes and internal functions are not a complete public API. Do not introduce a REST endpoint or separate deployment solely to satisfy the label. |
| Event-driven where useful | Record business changes and an outbox event atomically, then deliver notifications and provider work asynchronously with retry and deduplication. | Existing event rows are undelivered groundwork, not a worker, message broker or delivery guarantee. Use direct calls for simple in-process work. |
| Stateless application processes | Keep durable data and sessions in shared, protected storage so application instances do not rely on local process memory; test concurrent requests and recovery. | The development implementation uses Django database-backed sessions. This is shared **stateful session storage**, not stateless authentication; production store and session policy remain open. |
| Cloud-agnostic and cost-aware | Prefer portable interfaces and supported standards, avoid unnecessary provider lock-in, and compare total operating cost and India-region requirements. | Hosting and providers are not selected or verified. Portability must not weaken security, residency, reliability or a required provider capability. |
| Security and privacy by design | Enforce ownership and least privilege at boundaries, independent MFA, CSRF, secure transport, protected secrets, validation and privacy-aware data handling. | Current authentication and draft routes are default-off development work. Legal/privacy decisions, recovery, production hardening and independent review remain launch gates. |
| Observability by design | Record useful metrics, sanitized structured events, correlation IDs, failures and delivery outcomes; define alerts and ownership without logging personal content or secrets. | Synthetic helpers and error logs are not production observability. Retention, access, live monitoring and incident procedures remain open. |
| Configuration-driven, resilient | Validate environment-specific settings, default risky features off, use timeouts and explicit errors, and design safe retry, conflict handling and recovery. Sensitive business changes require authorization and audit. | Configuration does not replace business rules or approvals. Autosave, provider retry and recovery behavior must be tested rather than assumed. |
| SOLID, KISS and YAGNI | Prefer cohesive responsibilities, small explicit interfaces, dependency direction, automated tests and measured performance. Add indirection or infrastructure only when an actual need justifies it. | Avoid speculative frameworks, premature microservices, generic event buses or abstractions that obscure behavior. |

These are architectural directions for future increments. A design statement
does not prove an invariant is implemented, independently reviewed or suitable
for production.

## Application boundaries

Organize by responsibility inside one repository and deployment. Existing code
is currently concentrated in `core` and `identity`; the names below describe
logical boundaries, not completed modules or a requirement to reorganize now.

| Boundary | Responsibility | Important invariant |
| --- | --- | --- |
| Identity and authorization | Signup, verified contacts, sign-in, MFA, sessions, recovery and staff roles. | Resolve the account from the authenticated session; never trust an account ID supplied by the browser. Each sign-in method needs an independent factor. |
| Profiles and drafts | Category content, template choices, private draft editing and snapshots. | At most one draft per account; revision-check writes and preserve unsaved input on conflicts. Multiple owned profiles remain possible. |
| Publication and addresses | Validate, reserve an available name, capture a public snapshot and control visibility. | Public rendering reads only an explicitly published projection, never a draft or private identity data. Payment/entitlement, verified contacts, moderation and address checks must all succeed. |
| Billing and renewal | Quotes, coupons, gateway attempts, subscription terms and renewal choices. | A browser redirect is not payment confirmation. An unresolved attempt must not trigger a second charge. A zero-cost activation is not a payment. |
| Contacts, support and moderation | Private owner inbox; tickets, reports and authorized decisions. | Profile contact messages belong only to the owner; staff roles do not automatically grant inbox access. Reports do not automatically suspend a profile. |
| Notifications and operations | Schedule reminders and deliver security notices, support updates and operational alerts. | Commit business state and an outbox event together; delivery is asynchronous, retried safely and recorded separately from successful storage. |

Service functions validate domain inputs and transaction boundaries. Views
enforce session authentication, object ownership, CSRF and safe HTTP methods
before calling them. Database constraints remain the final guard against
concurrent writes; tests must exercise the production database as well as
SQLite. External providers are untrusted boundaries and their availability,
idempotency and event-verification capabilities must be established.

### Example interface: private draft editing

The [draft application service](../webapp/core/draft_editing.py) accepts
explicit `DraftEdits` and an account supplied by a trusted caller. It
orchestrates content, section, template and presentation writes in one
transaction and rejects stale revisions. The [web adapter](../webapp/core/draft_views.py)
resolves the account from the session and validates form input before calling
that service. The service currently uses Django and PostgreSQL/SQLite-backed
helpers; it is not a storage-independent domain model.

For that internal contract, an omitted (`None`) section selection leaves the
selection unchanged; an empty selection hides every section without deleting
its content. An omitted order preserves the prior relative order of selected
sections. An omitted template keeps the current template, which must still
match the selected category. Omitted section details or presentation settings
leave those values unchanged. Within supplied presentation settings, a `None` search override
restores the automatic value. A stale revision or invalid combined change
fails without partially applying the other edits.
An address update can save an incomplete, unreserved draft choice; omitting
the update preserves the existing choice. Publication must separately validate
and reserve the name. Current literal top-level routes, including `account`,
are reserved from new profile-address choices; other route patterns and future
public routing require review. Existing reservations are not changed and any
conflict must be reconciled before deployment. Snapshot schema versions 3 through 5 retain that choice
privately; versions 1 and 2 restore none. Version 4 is used for Contact section
text, and version 5 retains contact actions. Older application versions cannot
read newer snapshots or drafts containing the new Contact data, so code
rollback requires data compatibility and backup review.

The development editor supports one optional phone, email, website and social
profile action. It validates link targets and shows them only when Contact is
selected in a private preview; stored actions remain private when hidden.
Temporary examples can preview the same actions without saving them. These are
not a public profile or a contact-request form. The added draft field has only
been migrated in a synthetic in-memory database; rollback would discard stored
actions and requires backup and approval.

The default-off, owner-scoped draft review reads the last saved revision and
reports implemented content checks and address format. When the separate
default-off availability setting is enabled, it also performs a point-in-time
reservation check; it recognizes a reservation for the owner's target profile
without disclosing the owner of other reservations. It links field errors back
to the editor, but does not reserve an address, verify contacts or MFA, authorize
payment, or publish. Its result can become stale and must never replace fresh,
atomic publication checks.

The default-off development editor uses a CSRF-protected POST to
`/account/draft/`. For its internal autosave request, a successful response
contains `status: "saved"`, a decimal-string `revision` greater than the
submitted revision and a next save-operation ID. Validation, conflict, expired
authentication and database-write errors return distinct statuses. A revision
mismatch never overwrites newer data. An uncertain autosave pauses until an
explicit retry of the original in-memory request; newer edits are saved
afterward. The server stores only the latest operation ID, resulting revision
and keyed fingerprint on the draft. New forms also carry the original draft
reference; the service checks it against the authenticated owner. A matching
retry returns that revision without another write; changed inputs, a replaced
draft, a newer revision or an unavailable prior secret result in a conflict.
Legacy requests omitting the reference still target the owner's current draft
and need a compatibility transition before production. Initial draft creation is
not covered. The additive migration has only been checked in isolated SQLite;
rollback discards receipts, and mixed application versions can
leave a save uncertain. These routes are not a stable public API, and pending
edits do not survive every browser closure or device failure.

## Main data relationships

```text
User --0..1-- Account --0..1-- Draft
                    |
                    +--0..*-- Profile --0..*-- ProfileSnapshot
                    |             |
                    |             +--0..1-- ProfileAddress
                    |             +--0..*-- ContactRequest --0..*-- event
                    +--0..*-- verified email / support ticket / quote
                    +--0..1-- authenticator

Target, not yet implemented: Profile -> subscription -> payment attempts;
publication state and entitlement; private media; delivery jobs and audit.
```

The database owns uniqueness and foreign-key constraints. Snapshot records
currently include draft content and **must not be served directly**; only an
authorized, explicitly public projection of a published snapshot is suitable
for visitors. Separate private signup data from profile content. Encrypt and
control access to sensitive data and backups, and determine deletion/retention
rules with legal review before handling real customer data.

## End-to-end implementation design

### 1. Account setup and sign-in

1. Present the required privacy notice and collect only approved signup data.
   Verify email and mobile, enroll an authenticator, and activate the account
   only after the required setup steps succeed.
2. Authenticate each supported method with its independent factor. Create a
   secure session only after both checks; use generic failure responses,
   rate-limits and the recorded lockout/notification rules.
3. Implement contact changes, recovery, staff access and authenticator reset
   with verification, authorization and audit. Establish secure session,
   transport, key rotation and provider configurations before deployment.

The current gated sign-in is only a development slice; it does not provide
signup, verified mobile, email/SMS delivery, anti-enumeration guarantees or a
reviewed recovery flow.

### 2. Draft to public profile

1. Browse examples without an account. After sign-in, identify the account
   from the session and open or create its single draft without replacing an
   existing one. Show the user which draft is open.
2. Validate content and tier limits while editing. Send an expected revision
   with each save; a stale save must not overwrite a newer revision. Keep
   unsaved input available for recovery, and show saving, saved and failed
   states. Manual save, autosave, conflict resolution and accessibility all
   need end-to-end testing.
3. Preview private draft content separately from the public profile. Before
   publication, revalidate content, verified contacts, entitlement, current
   revision, moderation restrictions and address availability. Atomically
   reserve the address and capture the public version; publish only if all
   checks pass.
4. Later edits remain private until an explicit republish. Voluntary
   unpublication and expiry must preserve the correct subscription and
   retention state; neither may override a suspension or deletion safeguard.

The development editor supports manual saves, in-page autosave, basic content,
section selection/naming/ordering, category/template choices, appearance and search
overrides, plus a live in-browser preview and a private preview of the last
saved draft. The live preview may contain unsaved or invalid input. Conflicts
and failed requests leave entered text in the open form; recovery after
closing the browser is not implemented. Complete recovery remains open.
Category and template are validated and saved together; current common fields
and hidden section text are retained. General previews omit a retained role or
business category without deleting it. Category-specific media and future
fields still need compatibility rules before customer use.
Existing draft/snapshot helpers satisfy only part of this design. No payment,
entitlement, public visibility or publication flow is currently connected.

### 3. Payment and renewal

After provider and tax requirements are verified, present an itemized,
confirmed quote. Persist a unique payment attempt before contacting the
gateway; treat timeouts as unknown and reconcile with verified provider status
before allowing another attempt. Process duplicate/out-of-order events
idempotently, validate merchant/reference/amount/currency, and apply an
entitlement at most once. Keep receipts, audit and delivery separate from
diagnostic logs. Never store payment-card details.

The synthetic coupon-code reservation locks the owned profile before the
coupon. Future changes to coupon configuration or eligibility must use a
compatible locking discipline, and checkout must capture confirmed price and
discount facts separately. An existing reservation retry is not a fresh
eligibility or payment decision.

Internal synthetic coupon quotes snapshot code and discount facts after a
point-in-time eligibility check without reserving capacity. A retry preserves
the original snapshot, not current eligibility. The 15-minute state is only a
time calculation; it is not proof of display, confirmation or permission to
charge. The migration has only been tested on an in-memory synthetic database.

Model zero-cost activation separately, and implement renewal consent,
reminders, expiry and the pending-payment grace period according to the
[business rules](business-context.md#renewal-and-expiry). Do not implement
provider-specific behavior based on unverified assumptions.

### 4. Contact, support and moderation

Only a published profile with an owner-enabled contact form may accept
submissions. Present the approved use disclosure, validate and rate-limit,
save the request and its notification events atomically, and confirm storage
without claiming email delivery. Failed saves must retain visitor input.
Owner-only inbox access, replies, retention and abuse controls are required.

Support tickets, guest email-OTP actions and content reports have distinct
authorization and privacy boundaries. Staff need role-specific access, MFA
and audited administrative actions. Attachments need type/size checks,
malware scanning and private storage before enabling uploads.

## Deployment and operations target

Use separate development, test and production environments, with secrets
provided by a managed secret store and never committed. Run supported Django
and PostgreSQL versions behind HTTPS; configure secure cookies, allowed hosts,
production error handling and an appropriate application server. A worker
and scheduler may initially run from the same codebase, but must be monitored
independently. Exact hosting, storage, email, SMS and payment providers remain
unselected or unverified.

Implement India-region data residency checks, daily backups with 14-day
retention, monthly restore exercises and a 48-hour restoration target. Plan
and test migrations and rollback before deployment; backups and deletion
requirements must be reconciled so restoring data cannot silently reintroduce
deleted records. Monitor real customer journeys and delivery outcomes, protect
logs from unnecessary personal information, and define incident response.
The existing in-process maintenance page is not an edge fallback.

## Implementation order and release gates

Django's deployment check currently fails explicitly because signup, payment
and publication are incomplete; it also flags enabled development-only customer,
address and guest-ticket features. This is a safeguard only when the check is
run, not a substitute for deployment controls or independent release approval.

| Order | Work | Evidence needed before claiming completion |
| --- | --- | --- |
| 1 | Secure account setup, contact verification and MFA | Signup/sign-in/recovery tests, authorization, security/privacy review and verified delivery. |
| 2 | Owner-scoped saved editor, preview and publication foundation | Browser and PostgreSQL concurrency tests; no data loss on validation, retries or competing edits. |
| 3 | Checkout, entitlement and profile publication | Provider capability and tax decisions, payment/zero-cost/reconciliation tests, atomic address and publication checks. |
| 4 | Contact, support, moderation and administration | Owner isolation, staff-role/audit tests, disclosure and retention review, delivery and upload safeguards. |
| 5 | Renewal, operations and launch | Expiry/grace tests, restore evidence, monitoring, accessibility and performance verification, independent high-risk review and owner/technical sign-off. |

These slices overlap and may proceed independently when prerequisites allow.
They do **not** waive any of the 40 Release 1 requirement groups. The
[release tracker](release-progress.md#release-1-economy-launch) records
current evidence and blockers; no date or budget feasibility has been proven.
Legal/privacy review, payment-provider eligibility, production hosting,
security and accessibility checks are outstanding external or specialist
gates. Do not mark the release complete while they remain unresolved.
