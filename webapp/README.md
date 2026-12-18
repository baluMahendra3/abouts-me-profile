# abouts.me application foundation

This separate Django application is an initial development foundation, not a
released profile platform. The repository's static root page is a placeholder.
The local Django home page links to five preliminary public template examples. Each has a
temporary, unsaved text preview; do not enter personal or sensitive information.
With JavaScript, example pages also let visitors try choosing up to five of six
sample sections. The choice is not saved; without JavaScript, the original five
sample sections remain visible.
With JavaScript enabled, the example updates while typing and offers Edit and
Preview controls on small screens. Users can view the preview at approximate
mobile or desktop widths, scrolling horizontally where necessary; this is not
a full device simulation. Without JavaScript, the Update preview button submits
to the server and the preview fits the available width. Users can switch
between examples in the same category without losing entered text;
cross-category switching is not yet available. On a validation error, the
preview lists links to the affected
fields and retains a compatible template choice for retry. The public pages
also have shared navigation and a keyboard skip link. Nothing in this demo is
saved; accessibility has not yet been comprehensively assessed.
Customer sign-in, a saved-profile editor, payments, production deployment and
other launch features are not implemented. An internal, unexposed draft-storage
foundation validates initial Economy text, returns an existing draft without
overwriting it, supports same-category template selection and prevents stale
saves. It also stores an ordered selection of up to five Economy sections and
their custom names without deleting existing draft text or hidden names.
Section names use a provisional 100-character limit. Existing drafts start
with no selected sections or custom names; section editing is not connected to
a customer interface.
An internal content-only check revalidates required fields, template and
sections against a draft revision. It does not publish, authorize access or
check contact verification, MFA or payment.
This foundation is not connected to the preview,
authentication, or publication.
A separate internal review helper identifies drafts due for review and stores
later review-date extensions without deleting content. It assumes three calendar
months in UTC, clamping dates at month end; this assumption requires approval
before real customer use. No administrator interface, reminder delivery,
authorization or audit trail is implemented.
A custom Django user model and optional account link are internal groundwork;
no login, signup, session or MFA flow is available.
Internal password provisioning creates inactive identities with Django password
validation and hashing; it does not verify contact ownership or enable access.
Internal email-verification operations support five-minute single-use tokens
and international addresses. They do not send email or expose login, and must
not be used with real customer data until provider and privacy safeguards are
implemented. An internal setup operation creates the inactive identity and
verification challenge atomically; it is not customer signup. Use Python 3.12
for the documented setup.
Internal authenticator enrollment encrypts its secret using a separate
`ABOUTS_MFA_ENCRYPTION_KEY` and checks time-based codes. It does not expose
sign-in, rate limiting, recovery, key rotation or a customer interface; do not
use it with real customer data. The key must be a securely managed Fernet key,
separate from the Django secret, and must never be committed or logged. Losing
or changing it makes existing secrets unreadable; rotation and recovery
procedures remain undesigned.
An internal lockout service records failures and models the five-attempt,
30-minute restriction. It creates an undelivered notice event for each new
lockout. An internal check can resolve a verified email and combine password,
authenticator and lockout checks in one transaction. It does not create a
session, expose sign-in or send alerts. Records have no automatic retention
cleanup; do not use this with real customer data before privacy, notification,
anti-enumeration and public authentication safeguards are designed.
The address-format checker normalizes case and checks basic name rules and
reserved names. It cannot check availability or reserve an address.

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

## Automated checks

The GitHub Actions workflow runs Django checks and tests on pushes to `main`
and pull requests targeting `main`, and can be started manually. It configures
Windows/SQLite and Linux/PostgreSQL 16 jobs with Python 3.12 and synthetic
test credentials. The PostgreSQL job uses an isolated service container; it
does not deploy or connect to an external database. Check the latest workflow
run for actual results. Runner usage may be subject to repository billing
limits. Python 3.12 dependencies are version-pinned but not hash-verified;
review security updates and retest both CI environments before changing them.
A successful run does not establish production readiness.
