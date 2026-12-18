# abouts.me application foundation

This separate Django application is an initial development foundation, not a
released profile platform. The existing static sample site remains unchanged.
The home page links to five preliminary public template examples. Each has a
temporary, unsaved text preview; do not enter personal or sensitive information.
With JavaScript enabled, the example updates while typing and offers Edit and
Preview controls on small screens. Without JavaScript, the Update preview
button submits to the server instead.
Accounts, saved profile creation, payments, production deployment and other
launch features are not implemented. Economy text validation is used for the
preview but is not yet a storage or publication gate.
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
ignored by Git. No schema or migration has been created.

## PostgreSQL configuration

For a separately provisioned PostgreSQL database, set `ABOUTS_DB_ENGINE` to
`postgresql` and provide `ABOUTS_DB_NAME`, `ABOUTS_DB_USER`,
`ABOUTS_DB_PASSWORD`, and `ABOUTS_DB_HOST` through environment variables.
`ABOUTS_DB_PORT` defaults to `5432`. The app fails explicitly if required
settings are missing. No PostgreSQL server or connection has been verified.

This setup is for local development only. Production secrets, allowed hosts,
HTTPS, database provisioning, backups, deployment and operational controls
must be designed and verified before deployment. `ABOUTS_DEBUG=1` enables
Django's development debug mode and must not be used in production.

## Automated checks

The GitHub Actions workflow runs Django checks and tests on pushes to `main`
and pull requests targeting `main`, and can be started manually. It uses a
Windows runner, Python 3.12, an isolated SQLite configuration, and a
non-production test key; it does not deploy or connect to PostgreSQL.
Runner usage may be subject to repository billing limits. Dependencies are not
yet locked, and a successful run does not establish production readiness.
