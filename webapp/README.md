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
About, Services, Achievements and Contact also accept temporary example text, with a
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
saved. Implemented pages share an original responsive visual theme in
`core/templates/core/base.html`; the static holding page and two database-independent
outage pages carry their own styles. The illustrations use CSS rather than
external images or fonts. Example, temporary and saved profile previews use a
decorative title initial, a cover and section cards; the initial is not an
uploaded profile photo, and the cards do not add a portfolio feature.
Professional Classic has a charcoal-and-pale-blue default design,
Professional Modern has a cream-and-gold default, and Business Classic has a
navy-and-amber default. Business Modern uses blush, lilac and soft-blue
accents, while General Simple uses dark teal and warm gold. The existing Forest
and Warm appearance presets remain available.

A limited synthetic mobile audit with axe-core 4.10.3 found no automated
WCAG-tagged violations across ten initial pages and a sign-in error state;
a subsequent check of five profile screens also found none. Contrast checks
were inconclusive for some textareas, decorative initials and layered
backgrounds. This is not a WCAG conformance assessment, and comprehensive
keyboard, contrast and assistive-technology testing remains open.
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
section selection, renaming and reordering. Drafts can store About, Services,
Achievements and Contact text, including hidden text, with a provisional 2,000-character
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
Internal synthetic coupon-code creation and lookup use provisional
case-insensitive ASCII codes of 1-64 letters, digits and interior hyphens.
Lookup can become stale and does not establish eligibility, reserve a use or
authorize a charge. Creation retries using the same operation ID and details
return the existing synthetic coupon; mismatched retries are rejected.
Existing internal coupons receive no code automatically. The coupon-code
migration was tested only in memory; rollback would discard stored codes and
operation references and requires backup and approval. Do not use this
foundation for real coupons.
Synthetic coupons can also store either a fixed paise amount or a percentage,
not both. Percentage precision of four decimal places and half-up paise rounding
are provisional. An unconfigured coupon cannot be calculated; calculation
does not check eligibility, reserve a use, calculate tax or authorize payment.
The discount migration was tested only in memory; rollback would discard stored
discounts and requires backup and approval.
Internal synthetic coupon-capacity reservation serializes usage-limit checks
and supports selected-account eligibility. Reservations never automatically
release or become consumed; retries are not fresh eligibility decisions.
Public redemption, authorized discount administration, payment reconciliation
and checkout are not implemented. An internal transaction-bound binding prevents two synthetic
reservations sharing one logical charge reference, but it does not verify a
real payment or charge. Reservation and binding can run atomically so a failed
binding does not strand newly reserved capacity. A code-based internal operation
locks the owned profile and current coupon, checks configured discount and
eligibility, then reserves and binds atomically. A matching retry can return a
prior reservation even after expiry; it is not a fresh eligibility decision.
If the code changes, an old-code retry fails rather than creating a duplicate.
None of this snapshots a checkout price or starts a payment. Do not use this
foundation for real coupons.
Internal Economy price records have effective times and start with INR 999 per
year. An internal breakdown adds explicitly supplied tax and other fees without
discounting them. It does not calculate tax or verify coupons. A separate
helper evaluates synthetic 15-minute price windows but does not persist a
payment start. Internal quotes can snapshot a coupon's code and discount after a
point-in-time eligibility check; they do not reserve a coupon use. Retries keep
the original snapshot and do not recheck eligibility. These records do not
prove customer display or confirmation, verified tax, current eligibility or
payment. The coupon-quote migration was tested only in memory; rollback would
discard coupon snapshot details and requires backup and approval. No existing
database was migrated. No authorized price management, audit, production price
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
idempotent retry ID, change their provisional priority, reopen resolved test
tickets and view recorded updates in bounded pages. Reopening is revision
checked and does not send a notification. Historical tickets may have incomplete updates.
These records do not prove notification delivery; tickets are not sent to a support team. Production guest access,
production-ready authentication, staff actions, notifications, attachments,
retention and privacy safeguards remain open. Use synthetic data only.
A separate guest test-ticket form is disabled by default. For synthetic testing,
set `ABOUTS_GUEST_SUPPORT_TEST_ENABLED=1` before startup; only addresses at
example.com, example.org and example.net are accepted. It records an unlinked
test ticket and an idempotent retry reference, but sends no email, provides no
guest tracking, and does not deliver requests to support. Profile references are
rejected. It has no production abuse controls or privacy approval.
Test feedback is separately disabled by default. Set
`ABOUTS_FEEDBACK_TEST_ENABLED=1` before startup to use the synthetic-only form;
names must start with Synthetic or Example and emails must use example.com,
example.org or example.net. The message field cannot prevent real information
from being entered, so never use real customer data. Matching operation-ID
retries return the same entry; conflicting retries fail. No feedback or email
is delivered, and guest tracking is unavailable.
The test inbox also requires `ABOUTS_CUSTOMER_SIGN_IN_ENABLED=1`, an active
staff session and the `core.view_testfeedback` permission. This is not a
production staff authorization, MFA, audit or retention solution. Abuse
controls, privacy review and production delivery remain open. The additive
feedback migration was tested only with synthetic in-memory SQLite data; it
was not applied to an existing database or verified on PostgreSQL. Rolling it
back would discard stored entries and requires backup and approval.
Internal [test profile-report intake](core/profile_reports.py) stores a reason,
details and reserved example-domain email for an existing profile, with
matching operation-ID retries. Its read-only test-review inbox is disabled by
default; enabling `ABOUTS_PROFILE_REPORT_TEST_ENABLED=1` also requires the
development sign-in flag, an active staff session and the
`core.view_testprofilereport` permission (which Django grants to superusers).
A reviewer cannot access reports
for profiles owned by the account directly linked to that same user, even as
a superuser. This does not resolve identity linking or provide production
staff MFA, audit or authorization. There is no public reporting form,
delivery, publication check or moderation action. Free text cannot guarantee
synthetic content; do not use real reports or personal data. Reporter privacy,
retention, abuse safeguards and PostgreSQL verification remain open. The
additive migration was tested only in isolated in-memory SQLite.
Rolling it back would discard stored test reports and requires backup and
approval; existing test reports also protect their referenced profiles from
deletion.
An internal support-hours helper treats two business days as 18 staffed hours
and requires a supplied holiday calendar. This interpretation and the calendar
need confirmation; it is not connected to customer response targets.
Internal contact-request storage supports synthetic requests, owner-scoped
lookup, bounded inbox listings, read/unread changes and undelivered notification
events. A revision-checked owner setting defaults the form off and preserves
saved requests when disabled. The default-off development account area now
includes an owner-scoped inbox and profile settings, with UTC timestamps and
revision-checked changes. Contact-view database failures return a generic 503.
When an update's outcome is uncertain, the screen hides its previous state and
provides a link to check the latest state before retrying. These screens use
profile IDs because customer profile management is not complete. They do not
enable a public form or deliver messages. Verified disclosure, publication
checks, public submission recovery, delivery, replies, abuse controls and
retention remain open; use synthetic data only.
An internal content-only check revalidates required fields, template and
sections against a draft revision. It does not publish, authorize access or
check contact verification, MFA or payment. It is not a publication gate.
Internal profile records can capture revision-checked draft snapshots without
publishing or changing the draft. A selected snapshot can restore a draft if
the account has none; an existing draft is returned unchanged. Snapshot capture
accepts an operation ID for safe retries; this does not make publication or
payment idempotent. Version 1 snapshots restore empty section text; versions 2
and 3 retain the original text sections. Version 4 is used when Contact text is
stored; version 5 retains optional contact actions. Versions 3 through 5 also
retain the unreserved draft address choice; versions 1 and 2 restore no address
choice. Older application versions cannot read newer snapshots or drafts with
new Contact data; assess and back up data before any code rollback. Snapshots
can contain unselected draft text, contact actions and an address choice and must not be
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
a selected template must match the new category. A retained role or business
category is not shown in General previews, but reappears when switching back.
With JavaScript, the editor
has a live in-browser preview, mobile Edit/Preview controls and approximate
mobile/desktop widths. It can also retain an incomplete, unreserved address
choice; saving it does not change an existing reservation. It can show
unsaved or invalid input and is not publication. Existing drafts autosave
while the page is open; manual saving remains available without JavaScript.
A separate private preview shows only the last saved draft and selected
sections. Both show search and social examples without images. Validation,
conflicts and handled write or network errors keep input in the open form.
After an uncertain save, autosave pauses; keep a copy of the input and check
the saved draft before explicitly retrying. The editor retries the original
snapshot with its operation ID, then saves newer edits separately. A matching
retry of the latest save returns its saved revision without writing twice;
changed inputs, a newer revision or a missing prior secret can still conflict.
New forms bind retry-enabled saves to the draft originally opened; a missing
or stale draft reference is rejected. Older clients that omit both fields
still target the account's current draft and need a compatibility transition
before production.
Only the latest receipt is kept on the draft. It contains a keyed fingerprint,
not another copy of the draft, and uses Django's secret-key fallbacks during
rotation. This applies to saves of an existing draft, not initial draft
creation. The additive receipt migration was tested only in isolated in-memory
SQLite, not on an existing database or PostgreSQL. Rolling it back discards
receipts and can make in-flight retries conflict; assess backups and obtain
approval before rollback. Mixed application versions may report an uncertain
save until all servers support the new response. Pending browser edits still
do not survive browser closure.
The owner-only, read-only draft review checks saved content and address format,
with links back to fields needing attention. If the separately gated development
availability check is enabled, it also reports whether a valid address is
currently reserved. A reservation for the owner's target profile is recognized;
other reservation owners are not disclosed. The result can become stale and
does not reserve an address, verify contacts or MFA, authorize payment, or
publish. Publication must perform its own current checks.
Browser-closure recovery, media and publication are not implemented. Use
synthetic data only; signup remains unavailable. Contact text is plain text.
The development editor supports one optional phone, email, website and social
profile action; private previews show these only when Contact is selected.
Contact emails support international addresses while retaining previously
accepted addresses. Live email validation is approximate; the server validates
on save. Web links accept HTTP or HTTPS without embedded credentials. Temporary
examples can also preview these actions without saving them. Public profiles
are not implemented.
The contact-actions migration adds a draft field; rolling it back would discard
stored actions and requires backup and approval. It has been tested only on an
in-memory synthetic database, not applied to an existing database.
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
The address-format checker accepts only letters A-Z, digits 0-9 and hyphens,
normalizes ASCII uppercase and checks reserved names, including the existing
`account` route. Non-ASCII characters are rejected before case normalization.
Existing invalid draft choices are retained and reported for correction; no
reservation is changed. After an invalid manual check, focus returns to the
address field with the error associated, including without JavaScript. Tests
check current literal top-level routes;
regular-expression routes and future public routing still need review.
Any pre-existing `account` reservation needs explicit reconciliation before
deployment. By default the checker does not check availability or reserve an address.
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
email, password and enrolled authenticator; the form uses the identity service's
international-email normalization. Sign-out is POST-only. This is
development groundwork, including the draft editor, not production-ready authentication: email delivery,
signup, account recovery, anti-enumeration, session policy and independent
security/privacy review remain open. Keep it disabled outside controlled
synthetic testing. The sign-in credential check returns a generic 503 and
requires re-entry if its database operation fails; this does not cover every
possible session or infrastructure failure. A failed sign-in does not re-render
the submitted authenticator code. Validation errors include links to affected
fields; with JavaScript, the error summary receives focus. Comprehensive
assistive-technology testing remains open. Django database sessions are enabled; run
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
The draft change-event regression test uses Node.js when available and is
explicitly skipped otherwise; it does not replace browser testing.
`manage.py check --deploy` intentionally reports a Release 1 blocker while
signup, payment and publication are incomplete, and reports enabled
development-only customer, address, guest-ticket, test-feedback or
test-profile-report features.
This check is not an automatic deployment control if it is skipped; update it
only after the corresponding functionality and release gates are genuinely complete.
