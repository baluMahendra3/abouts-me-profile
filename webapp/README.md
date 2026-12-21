# abouts.me application foundation

This separate Django application is an initial development foundation, not a
released profile platform. The repository's static root page is a placeholder.
The local Django home page links to five preliminary public template examples. Each has a
temporary, unsaved text preview; do not enter personal or sensitive information.
With JavaScript, example pages also let visitors try choosing up to five of six
sample sections and carry that choice to the temporary editor. The choice is
not saved. The editor can rename example sections; without JavaScript, the
original five sample sections remain visible and selection/name changes in the
editor require submitting the form. Reordering example sections requires
JavaScript.
About, Services and Achievements also accept temporary example text, with a
provisional 2,000-character limit for each; this limit requires confirmation
before customer use. Hidden section text is retained while switching examples.
With JavaScript enabled, the example updates while typing and offers Edit and
Preview controls on small screens. Users can view the preview at approximate
mobile or desktop widths, scrolling horizontally where necessary; this is not
a full device simulation. Without JavaScript, the Update preview button submits
to the server and the preview fits the available width. Users can switch
between examples in the same category without losing entered text;
cross-category switching is not yet available in that temporary preview.
On a validation error, the
preview lists links to the affected
fields and retains a compatible template choice for retry. The public pages
also have shared navigation and a keyboard skip link. Nothing in this demo is
saved; accessibility has not yet been comprehensively assessed.
The temporary preview also offers provisional font/color presets and
approximate search and social-sharing examples. It has no image support and
does not publish or submit anything to search engines. Preview responses ask
search engines not to index them; this is not a privacy guarantee.
Signup, payments, production deployment and other launch features are not
implemented. Customer sign-in and the basic saved-draft editor are disabled by
default and remain development groundwork. An internal draft-storage
foundation validates initial Economy text, returns an existing draft without
overwriting it, supports category/template changes and prevents stale saves.
It also stores an ordered selection of up to five Economy sections and
their custom names without deleting existing draft text or hidden names.
Section names use a provisional 100-character limit. Existing drafts start
with no selected sections or custom names; the development editor supports
section selection, renaming and reordering. Drafts can store About, Services
and Achievements text, including hidden text, with a provisional 2,000-character
limit per section. The temporary example does not save to these drafts.
Internal drafts can retain a preset and custom search title/description.
Without custom values, search metadata is derived from profile text and
limited to 60 and 200 characters respectively. The development editor can
change these settings; they are not connected to publication.
An internal coupon calculation helper handles one fixed or percentage discount
against a profile charge, using integer paise and a provisional half-up rule
for percentage discounts. A separate precheck evaluates supplied expiry, usage
and account eligibility facts; it does not reserve coupon uses or verify those
facts. The exclusive expiry boundary needs confirmation. Tax, other fees,
payment and publication are not checked; do not use this for customer charges.
An internal synthetic coupon-capacity reservation serializes usage-limit checks
and supports selected-account eligibility. Reservations never automatically
release or become consumed; retries are not fresh eligibility decisions. Coupon
codes, discount configuration, payment reconciliation and administration are
not implemented. An internal transaction-bound binding prevents two synthetic
reservations sharing one logical charge reference, but it does not verify a
real payment or charge. Reservation and binding can run atomically so a failed
binding does not strand newly reserved capacity. Do not use this foundation for
real coupons.
Internal Economy price records have effective times and start with INR 999 per
year. An internal breakdown adds explicitly supplied tax and other fees without
discounting them. It does not calculate tax or verify coupons. A separate
helper evaluates synthetic 15-minute price windows but does not persist a
payment start. Internal no-coupon quote records retain supplied amounts for a
15-minute window but do not prove customer confirmation, verified tax, coupon
eligibility or payment. No authorized price management, audit, production price
lock or checkout exists; these helpers must not be used for customer charges.
Internal journey-check bookkeeping can summarize synthetic five-minute UTC
slots against the 99% target, without claiming a result when checks are missing.
It can queue an undelivered event after two consecutive failures, processing
results in order and waiting for gaps. It does not run live checks, deliver
alerts or provide authorized reports.
An internal helper can calculate the three-second/75% LCP target for synthetic
prefiltered samples; it collects no visitor data and does not establish that
samples represent distinct slow-4G visits.
A disabled-by-default outage page returns HTTP 503 without accessing the
database. Set `ABOUTS_MAINTENANCE_MODE=1` before startup to enable it, or `0`
to disable it; restart the application after changing the setting. Other
values fail startup. It cannot display if the application itself is down and
is not an automatic outage detector.
Optional health endpoints are disabled by default. Set
`ABOUTS_HEALTH_ENDPOINTS_ENABLED=1` before startup to enable
`/_health/live/` and `/_health/database/`; other values fail startup.
Liveness checks only that the process can respond, including during maintenance.
The database endpoint checks only a simple database query and returns 503 on
failure or while maintenance mode is enabled. Neither endpoint proves that
migrations, customer journeys, payments or external providers work. Restrict
access at the deployment boundary and define timeouts and monitoring before use.
Internal support-ticket storage supports synthetic account or guest requests,
retry IDs, requester priority and limited account-owned status changes. The
priority choices are provisional. Relevant writes queue undelivered notification
events, and trusted callers can list account-owned tickets and events in bounded pages;
older tickets are not backfilled. The default-off development account area can
create and view its own test tickets using a verified account email and
idempotent retry ID, change their provisional priority and view recorded
updates in bounded pages. Historical tickets may have incomplete updates.
These records do not prove notification delivery; tickets are not sent to a support team. Guest access,
production-ready authentication, staff actions, notifications, attachments,
retention and privacy safeguards remain open. Use synthetic data only.
An internal support-hours helper treats two business days as 18 staffed hours
and requires a supplied holiday calendar. This interpretation and the calendar
need confirmation; it is not connected to customer response targets.
Internal contact-request storage supports synthetic requests, owner-scoped
lookup, bounded inbox listings, read/unread changes and undelivered notification
events. A revision-checked owner setting defaults the form off and preserves
saved requests when disabled. The default-off development account area now
includes an owner-scoped inbox and profile settings, with UTC timestamps and
revision-checked changes. These screens use profile IDs because customer profile
management is not complete. They do not enable a public form or deliver
messages. Verified disclosure, publication checks, delivery, replies, abuse
controls and retention remain open; use synthetic data only.
An internal content-only check revalidates required fields, template and
sections against a draft revision. It does not publish, authorize access or
check contact verification, MFA or payment.
This foundation is not connected to the preview,
authentication, or publication.
Internal profile records can capture revision-checked draft snapshots without
publishing or changing the draft. A selected snapshot can restore a draft if
the account has none; an existing draft is returned unchanged. Snapshot capture
accepts an operation ID for safe retries; this does not make publication or
payment idempotent. Version 1 snapshots restore empty section text; versions 2
and 3 retain it. Version 3 also retains the unreserved draft address choice;
versions 1 and 2 restore no address choice. Snapshots can contain unselected
draft text and an address choice and must not be
served directly. An internal owner-scoped preview projects only selected
sections, but is not a public profile. Publication authorization, payment,
visibility and customer-data safeguards are not implemented.
A separate internal review helper identifies drafts due for review and stores
later review-date extensions without deleting content. It assumes three calendar
months in UTC, clamping dates at month end; this assumption requires approval
before real customer use. No administrator interface, reminder delivery,
authorization or audit trail is implemented. Internal reminder candidates and
events cover the seven-day window and can be checked for stale review dates;
they do not send notifications or guarantee delivery seven days before review.
A custom Django user model and optional account link are internal groundwork.
A development sign-in flow can create a session only when explicitly enabled.
The account page links to an owner-scoped editor for creating a draft and
saving text, sections, category/template choices, appearance and search
settings. Category changes retain stored common fields and hidden section text;
a selected template must match the new category. With JavaScript, the editor
has a live in-browser preview, mobile Edit/Preview controls and approximate
mobile/desktop widths. It can also retain an incomplete, unreserved address
choice; saving it does not change an existing reservation. It can show
unsaved or invalid input and is not publication. Existing drafts autosave
while the page is open; manual saving remains available without JavaScript.
A separate private preview shows only the last saved draft and selected
sections. Both show search and social examples without images. Validation,
conflicts and handled write or network errors keep input in the open form; an interrupted
response may have committed, so check the saved draft before retrying.
Browser-closure recovery, media and publication are not implemented. Use
synthetic data only; signup remains unavailable.
Internal password provisioning creates inactive identities with Django password
validation and hashing; it does not verify contact ownership or enable access.
Internal email-verification operations support five-minute single-use tokens
and international addresses. They do not send email. Verified identities can
use the gated sign-in flow, but this is not customer signup and must not be used
with real customer data until provider and privacy safeguards are implemented.
An internal setup operation creates the inactive identity and verification
challenge atomically. Newly provisioned identities receive a bound activation
marker. A trusted internal operation activates only a non-staff password
identity with a verified email and confirmed, readable authenticator; a later
disabled identity is not automatically reactivated. This is not a public
signup flow, mobile verification, a session or publication authorization.
Pre-existing identities receive no marker automatically and need a separately
reviewed reconciliation. The new activation migration creates a table;
rolling it back would discard activation history and requires backup and
approval. No existing database was migrated by these development changes.
Use Python 3.12 for the documented setup.
Internal authenticator enrollment encrypts its secret using a separate
`ABOUTS_MFA_ENCRYPTION_KEY` and checks time-based codes. Enrollment, recovery,
key rotation and customer setup UI are not exposed; sign-in is gated and does
not make the system production-ready. Do not use it with real customer data.
The key must be a securely managed Fernet key,
separate from the Django secret, and must never be committed or logged. Losing
or changing it makes existing secrets unreadable; rotation and recovery
procedures remain undesigned.
An internal lockout service records failures and models the five-attempt,
30-minute restriction. It creates an undelivered notice event for each new
lockout. An internal check can resolve a verified email and combine password,
authenticator and lockout checks in one transaction. A gated development
sign-in route can create a session after those checks; it does not send alerts.
Records have no automatic retention cleanup; do not use this with real customer
data before privacy, notification, anti-enumeration and public authentication
safeguards are designed.
The address-format checker normalizes case and checks basic name rules and
reserved names. By default it does not check availability or reserve an address.
For synthetic development testing only, set
`ABOUTS_ADDRESS_AVAILABILITY_ENABLED=1` before startup to add a point-in-time
database check, with live feedback when JavaScript is available and a manual
fallback. A result is not a reservation or guarantee. Route conflicts,
complete reserved-name policy and abuse controls remain open; keep this
setting disabled for real customer use.
Draft address choices may be incomplete or invalid and are never reservations.
Publication must independently validate and reserve a name. The draft-address
migration adds a nullable field; rollback would discard stored choices and
requires backup and approval. No existing database was migrated by this work.
Separate internal address storage supports a point-in-time availability check
and transaction-bound reservation and confirmed address changes for synthetic
profiles. It is not connected to the public checker or publication and does not
authorize access. Customer warnings, publication-state checks, route conflicts,
retention and production PostgreSQL verification remain open; do not use it for real
reservations.

## Local setup (PowerShell)

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r webapp\requirements.txt
$env:ABOUTS_SECRET_KEY = .\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(50))"
$env:ABOUTS_DEBUG = "1"
.\.venv\Scripts\python webapp\manage.py check
.\.venv\Scripts\python webapp\manage.py test core
.\.venv\Scripts\python webapp\manage.py runserver
```

Open `http://127.0.0.1:8000/` and follow "Browse example templates".
Environment variables set in PowerShell last only
for that shell. Generate a new development key for another shell; never commit
keys or credentials. SQLite is the local default, and its database file is
ignored by Git. Application migrations exist but are not applied
automatically. Use synthetic data only until privacy and operational safeguards
are implemented; no existing database is migrated by these setup steps.

## PostgreSQL configuration

For a separately provisioned PostgreSQL database, set `ABOUTS_DB_ENGINE` to
`postgresql` and provide `ABOUTS_DB_NAME`, `ABOUTS_DB_USER`,
`ABOUTS_DB_PASSWORD`, and `ABOUTS_DB_HOST` through environment variables.
`ABOUTS_DB_PORT` defaults to `5432`. The app fails explicitly if required
settings are missing. A separately provisioned PostgreSQL server has not been
verified.

This setup is for local development only. Production secrets, allowed hosts,
HTTPS, database provisioning, backups, deployment and operational controls
must be designed and verified before deployment. `ABOUTS_DEBUG=1` enables
Django's development debug mode and must not be used in production.

The customer sign-in and account-session slice is disabled unless
`ABOUTS_CUSTOMER_SIGN_IN_ENABLED=1` is set before startup. It requires a verified
email, password and enrolled authenticator; sign-out is POST-only. This is
development groundwork, including the draft editor, not production-ready authentication: email delivery,
signup, account recovery, anti-enumeration, session policy and independent
security/privacy review remain open. Keep it disabled outside controlled
synthetic testing. Django database sessions are enabled; run
`.\.venv\Scripts\python webapp\manage.py migrate` before testing this feature.

The [Release 1 architecture](../docs/release-1-architecture.md) describes the
current application, the target design and outstanding launch gates.

## Automated checks

The GitHub Actions workflow runs Django checks and tests on pushes to `main`
or the current release-development branch and pull requests targeting `main`,
and can be started manually. It configures
Windows/SQLite and Linux/PostgreSQL 16 jobs with Python 3.12 and synthetic
test credentials. The PostgreSQL job uses an isolated service container; it
does not deploy or connect to an external database. If the PostgreSQL suite
fails, selected test modules rerun as separately named diagnostic steps.
Check the latest workflow
run for actual results. Runner usage may be subject to repository billing
limits. Python 3.12 dependencies are version-pinned but not hash-verified;
review security updates and retest both CI environments before changing them.
A successful run does not establish production readiness.
