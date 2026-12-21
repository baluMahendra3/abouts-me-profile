# Release progress tracker

Snapshot: 18 December 2026. Source of business rules and full details: [business context](business-context.md). The release groupings below are provisional except the recorded first-release boundaries. This tracker is a work breakdown, not a new approval or a replacement for the source requirements.

## Status and evidence

- **Backlog**: pending or status unknown; not proof that no work exists. **Ready**: prerequisites for starting are met. **In progress**: evidence of active work. **Testing**: verification is underway. **Blocked**: a specific dependency prevents progress. **Done**: acceptance criteria and applicable checks have evidence.
- Unless an item says otherwise, it is **Backlog** with no verified platform implementation or test evidence in this snapshot. No individual implementer, completion date, or test result is assumed. Items are grouped for readability and must be split into smaller traceable work when execution starts.
- Scope checked: business context, tracked repository file list and recent local commits. A paginated GitHub REST issue lookup on 18 December 2026 returned no issues; project boards and pull requests were not verified. The former doctor sample was removed at the owner's request.
- Each update should identify the item ID, date, status, evidence or test result, blocker if any, and next action. Link relevant code, tests, design, or issue; use **not verified** when evidence is unavailable. The owner and technical team, not this tracker, approve release.
- The owner prefers all five agents on each request. Record actual participation by Business, Architect, Developer, Tester and Progress agents, including unavailable or unperformed reviews; their invocation depends on runtime and applicable constraints. A reviewer's role perspective is not an independent agent review.
- The owner's interim 50% target is 20 of the current 40 R1-01 to R1-40 requirement groups fully implemented and verified. Groups are equally weighted, so this is not 50% of effort, time or launch readiness. Rebaseline with the owner if the grouping changes; do not infer completion from partial work.
- On 19 December 2026 the owner requested larger development batches toward 20 groups before broader testing. Development progress must be distinguished from verified Done status; security, privacy, provider and launch gates are not waived.
- Status count on 19 December 2026: 0 groups marked Done, 21 In progress and 19 Backlog. This is a tracker snapshot, not a measure of effort or launch readiness.
- On 18 December 2026, the `code-analyser` agent independently checked all 40 R1 groups against local code and test sources. None was fully implemented and verified. Backlog entries below have no direct local implementation or feature-specific test evidence unless otherwise noted; this does not establish what exists outside the checkout. The agent did not run tests or inspect deployment, and its audit is not release approval. Local test results are recorded separately under D-02.

## Current preparation

| ID | Status | Work / evidence and next action |
| --- | --- | --- |
| P-01 | Done | Business context and four role definitions are tracked in the repository at commit `7dca2f3`. This documents planning, not platform delivery. |
| P-02 | Done | Progress Agent and tracker baseline were published in commits `aa45528` and `aef63fb`; later updates continue as work progresses. |
| P-03 | In progress | Paginated GitHub REST lookup on 18 December 2026 returned no issues. Board discovery and authenticated write access remain unverified; reconcile the local tracker before creating shared work. |
| P-04 | In progress | [Feasibility assessment](architecture-feasibility.md#8-budget-feasibility-framework) drafted 18 December 2026 by Architect Agent; actual team capacity, supplier quotes, total cost and launch feasibility remain unverified. Next: obtain inputs and calculate scenarios. |
| P-05 | In progress | [Initial architecture](architecture-feasibility.md) drafted by Architect Agent. On 18 December 2026 the owner selected Django and PostgreSQL for development and Django-managed accounts with authenticator MFA; see [foundation decision](foundation-architecture.md). On 21 December the assistant added a consolidated [Release 1 implementation architecture](release-1-architecture.md), distinguishing existing components, target design, delivery order and release gates. Technical-team review, provider verification and release approval remain open. |
| P-06 | Backlog | Verify Razorpay merchant eligibility, INR and international coverage, payment methods, recurring authorization, and safe monitoring. |
| P-07 | Backlog | Owner arranges qualified legal/privacy review: data collection, younger users, exports, marketing, transfers, retention, refunds, tax, invoices, and renewal disclosures. |
| P-08 | Backlog | Refine first-release acceptance scenarios, published-profile target, estimates, team ownership, and release milestones; verify accessibility gap for optional image descriptions. |
| P-09 | In progress | On 18 December 2026 the assistant refined all five local agent definitions using delivery lessons. Review the guidance and publish only when authorized; no separate agent reviews were performed. |

**18 December 2026 foundation work:** The assistant used the existing role instructions and documents directly; no separate Business, Architect, Developer, Tester or Progress Agent review was performed for this increment. A local [Django foundation](../webapp/README.md) was created with six passing focused tests and a passing Django system check. PostgreSQL connectivity and independent review remain unverified; no launch features or deployment were completed.

**21 December 2026 architecture and development increments:** The assistant documented the [current and target architecture](release-1-architecture.md), including the owner's modular-monolith, clean/hexagonal and lightweight DDD preferences. A default-off, owner-scoped [draft editor and private preview](../webapp/core/draft_views.py) use a separate typed [application service](../webapp/core/draft_editing.py) for transactional changes. Manual save, in-page autosave, sections, category/template, unreserved draft address and presentation changes have focused tests; synthetic browser checks covered live and saved previews, category switching, address feedback, mobile/desktop widths, conflict retention and network-failure retry. Default-off owner contact inbox/settings, account test-ticket pages, narrow health endpoints, guarded internal account activation and development address-availability checks were added. The full local SQLite suite ran 496 tests successfully, with 50 skipped; Django system checks passed and no model migrations were missing. The activation and draft-address migrations were tested only with synthetic in-memory data, not applied to an existing database. PostgreSQL, comprehensive browser accessibility and independent security review were not verified for these increments. No separate Business, Architect, Developer, Tester or Progress Agent review was performed. Do not use real customer data or treat the release as complete.

## Release 1: Economy launch

Full details and exact rules remain in [first-release scope](business-context.md#first-release-scope), [requirements](business-context.md#requirements-and-acceptance-criteria), and their linked subsections. A first-release listing does not resolve unspecified details or authorize provisional enhancements.

### Accounts, privacy, and security

| ID | Status | Pending work / source |
| --- | --- | --- |
| R1-01 | In progress | Internal account mapping, atomic inactive identity/email-challenge setup, guarded internal activation and multiple profile records exist. A default-off development editor can create or reopen one private draft for a signed-in linked account; customer signup, privacy notice and full profile management remain open. [Self-service](business-context.md#self-service-profile-creation) |
| R1-02 | In progress | Internal inactive [password provisioning](../webapp/identity/credentials.py), [email-token verification](../webapp/identity/email_verification.py), guarded [activation](../webapp/identity/account_activation.py) and verified-email [password/authenticator checks](../webapp/identity/password_authentication.py) exist. A default-off development sign-in creates sessions after those checks; delivery, production-ready sign-in, verified mobile, OTP, Google, recovery and independent review remain open. [Account security](business-context.md#account-security-and-privacy) |
| R1-03 | Backlog | Related internal verified-email uniqueness exists, but verified multi-method identity linking, independent factor for each sign-in method, recovery and support-assisted authenticator reset remain open. |
| R1-04 | In progress | An internal failure-window and lockout service creates undelivered notice events; sign-in enforcement, verified contact changes and security alert delivery remain open. |
| R1-05 | Backlog | Signup-data privacy, account/profile deletion requests and retention obligations; specialist review of export and marketing preferences. |
| R1-06 | Backlog | Guardian-managed and minor accounts only as permitted; determine market safeguards with specialist. |
| R1-07 | Backlog | Rate limits, upload validation and malware scanning, audited temporary restrictions and review. |

### Profiles, templates, and publishing

| ID | Status | Pending work / source |
| --- | --- | --- |
| R1-08 | In progress | Public browsing of preliminary examples and internal complete-mode category-field validation exist; customer profile creation, publication validation and administrator configuration remain open. [Self-service](business-context.md#self-service-profile-creation) |
| R1-09 | In progress | Five preliminary examples allow an unsaved choice of sample sections and provisional presets; internal drafts support ordered selection, renaming, limited section text and preset storage. A default-off development editor saves basic content, section selection/naming/ordering, appearance and category/template choices. Full usable Economy templates and publication remain open. [Templates](business-context.md#initial-economy-templates) |
| R1-10 | In progress | Initial Economy text-limit validation, preview guidance, an internal five-section limit and provisional About/Services/Achievements draft text exist; comprehensive guidance, images, other section content and saved tier controls remain open. |
| R1-11 | In progress | The temporary preview and default-off saved editor have live text previews, mobile Edit/Preview controls and approximate mobile/desktop widths. The editor also has an owner-scoped last-saved preview. Full device behavior and accessibility review remain open. |
| R1-12 | In progress | Internal revision-checked draft writes and content-only pre-publication validation exist. A default-off development UI supports manual saves and in-page autosave, retaining input on validation, stale-write and network/write errors. Browser-closure recovery, broader failure testing and complete publication gates remain open. |
| R1-13 | In progress | One draft per account, default-off UI open/create and limit messaging, review-date candidates/extensions, non-delivering reminder events and non-public snapshot capture/restore are under development. Published-profile edits, authorized review, reminder delivery and retention remain open. |
| R1-14 | In progress | Same-category switching is implemented for the temporary preview. The default-off development editor supports category/template changes while retaining common fields and hidden section text. Category-specific media and future fields, production database concurrency and full saved-profile UI remain unverified. |
| R1-15 | In progress | An unsaved demo, basic default-off draft creation and private saved-draft preview, non-public snapshots and an internal owner-scoped snapshot preview exist, but paid or eligible zero-cost publication and preview/republish of published edits remain open. |
| R1-16 | In progress | The public checker defaults to format and initial reserved-name validation; an optional development-only point-in-time availability check does not reserve names. The gated editor saves an unreserved, possibly incomplete draft address choice. Internal normalized address storage, transaction-bound reservation and confirmed changes passed earlier isolated SQLite and PostgreSQL CI suites; integration with publication, abuse controls, customer warnings, route conflicts and expired-address retention remains open. |
| R1-17 | Backlog | Voluntary unpublish and later republication without ending subscription. |
| R1-18 | In progress | Internal synthetic contact requests support a default-off owner setting, owner-scoped lookup, bounded inbox listings, read/unread state and undelivered events. A default-off development account UI now exposes owner-only inbox and profile setting pages. Public submission, approved disclosure, delivery, replies, retention, spam and save-failure UI remain open. [Contact form](business-context.md#profile-contact-form) |
| R1-19 | In progress | Internal draft search metadata and temporary search/social previews exist. A default-off development editor saves search overrides and shows private live and saved search/social examples; social images and indexing/removal requests remain open. [Search](business-context.md#search-and-sharing) |

### Billing, payment, and renewal

| ID | Status | Pending work / source |
| --- | --- | --- |
| R1-20 | In progress | Internal Economy price history, a supplied-tax breakdown and non-public no-coupon 15-minute quote records exist. Authorized price changes, audit, actual tax calculation, customer confirmation, tax-inclusive checkout, country/payment availability and production price locks remain open. [Tiers and payments](business-context.md#tiers-and-payments) |
| R1-21 | In progress | Internal charge calculation, eligibility precheck, synthetic capacity reservations and one-reservation-per-logical-charge bindings exist. Coupon codes, discount configuration, reservation consumption/recovery, checkout and approval of provisional expiry and rounding rules remain open. |
| R1-22 | Backlog | Zero-cost activation and confirmation, one-year expiry, manual versus properly authorized automatic renewal. |
| R1-23 | Backlog | Payment integration with unique attempt references, gateway confirmation, pending prevention, failure retry, duplicate-charge investigation and support escalation; P-06 applies. |
| R1-24 | Backlog | Receipts, payment history and business invoice requests; legal and tax checks apply. |
| R1-25 | Backlog | Manual/automatic renewal controls and required consent; email/SMS reminders and price-change notice; validate disclosure requirements. [Renewal](business-context.md#renewal-and-expiry) |
| R1-26 | Backlog | Failed renewal notification, expiry unpublish, pending-payment grace up to seven days, late-success restoration and suspension/deletion/voluntary-unpublish safeguards. |
| R1-27 | Backlog | One-year expired-content retention from unpublication and administrator review; no automatic deletion specified. |
| R1-28 | Backlog | Review proposed no-refund policy against law and provider obligations before implementation. |

### Support, administration, content, and operations

| ID | Status | Pending work / source |
| --- | --- | --- |
| R1-29 | In progress | Internal synthetic ticket records support IDs, categories, statuses, account-owned profile links, retry IDs and paginated owner-scoped ticket and update lists. A default-off development UI can create and view account-owned test tickets and recorded updates using a verified email, but does not send them to support. Guest submission/profile links, production access, email delivery and full customer tracking remain open. [Customer support](business-context.md#customer-support) |
| R1-30 | In progress | Internal account-owned tickets can be closed, resolved tickets reopened and provisional priority changed with revision checks. The default-off development UI supports owner priority changes only. An unconnected support-hours calculator uses provisional rules. Customer close/reopen UI, staff actions, guest email-OTP, attachments, notifications and operational response targets remain open. |
| R1-31 | Backlog | Public feedback form and authorized access. |
| R1-32 | Backlog | Content policies, report reasons and private reporter details, review, suspension, notification and customer review request. [Content and reporting](business-context.md#content-and-reporting) |
| R1-33 | Backlog | Administrator MFA, Owner/Support/Content Reviewer role boundaries, price and authorized coupon administration and action audit. [Administrator dashboard](business-context.md#administrator-dashboard) |
| R1-34 | Backlog | Track signups, published profiles, paid subscriptions and renewals for authorized staff; define calculation and data safeguards. |
| R1-35 | Backlog | India data hosting; daily backups, 14-day retention, monthly restore tests, deletion safeguards and 48-hour restoration target. [Operations](business-context.md#operations-and-service-quality) |
| R1-36 | In progress | Internal synthetic five-minute journey-check bookkeeping calculates 99% coverage only for complete UTC ranges and queues undelivered events after two consecutive failures. Live checks, alert delivery, authorized reporting and safe payment-check coverage remain open. |
| R1-37 | In progress | Shared navigation, a skip link and preview error recovery added; comprehensive WCAG 2.2 AA assessment, screen-reader testing, slow-connection behavior and resolution of critical barriers remain open. |
| R1-38 | In progress | An internal helper calculates the three-second/75% LCP target for synthetic prefiltered samples, and an opt-in static 503 page covers outages while the app runs. Real measurement, slow-4G segmentation, owner performance information, edge fallback and privacy safeguards remain open. |
| R1-39 | Backlog | Incident response and customer notification, subject to legal and authority-notification requirements. |
| R1-40 | Backlog | Verify launch scenarios and independent high-risk testing; resolve critical payment, security, data-loss, legal, privacy and accessibility blockers and obtain joint release approval. |

### Provisional support and administrator enhancements

These are not approved additions to Release 1. Determine scope, feasibility, cost and timing before committing.

| ID | Status | Pending proposal / source |
| --- | --- | --- |
| PX-01 | Backlog | Ticket queue, assignment, internal notes, guided request form and verified linking. [Support operations](business-context.md#support-operations-and-transaction-investigation-provisional-recommendations) |
| PX-02 | Backlog | Transaction timeline, correlation IDs, zero-cost activation reference, structured logs and separate protected transaction/audit history. |
| PX-03 | Backlog | Provider status refresh, mismatch escalation, authorized idempotent internal reprocessing and guided forms; no duplicate charge or unsafe replay. |
| PX-04 | Backlog | Fine-grained staff permissions, access audit, operational dashboards and retention/privacy safeguards. [Administrator access](business-context.md#administrator-access-and-platform-analytics-provisional-recommendations) |

## Release 2: expanded tiers and billing

Provisional sequencing; all items Backlog. See [tier pricing](business-context.md#tiers-and-payments), [tier changes](business-context.md#tier-changes), and [renewal](business-context.md#renewal-and-expiry).

| ID | Status | Pending work |
| --- | --- | --- |
| R2-01 | Backlog | Confirm Premium/Ultra prices, templates, section/photo/video limits, customization and category requirements. |
| R2-02 | Backlog | Additional templates, compatible content, video embeds/uploads, format/provider decisions and media safeguards. |
| R2-03 | Backlog | Upgrade/downgrade rules: monthly unused value, fees, discount-paid credit, content limits and new-term calculation. |
| R2-04 | Backlog | Define and test calendar-month, fractional-day, monetary tie and prior-change calculations with worked examples. |
| R2-05 | Backlog | Advance-paid years, fixed purchase price, original future tier and interaction with automatic renewal and agent commission. |
| R2-06 | Backlog | Lower prepaid-tier excess content, higher-tier payment/credit and exact excess-time conversion, rounding and authorization. |

## Release 3: custom domains

Provisional sequencing; all items Backlog. See [custom domains](business-context.md#custom-domains).

| ID | Status | Pending work |
| --- | --- | --- |
| R3-01 | Backlog | Select provider; verify availability, registration/renewal pricing, integration, ownership, taxes and transfer terms. |
| R3-02 | Backlog | Existing-domain guided connection, verification and free assistance; keep the abouts.me address available. |
| R3-03 | Backlog | Domain purchase, show full registration/renewal prices and taxes, record platform ownership and separate charges. |
| R3-04 | Backlog | Independent manual/automatic domain renewals, reminders, unpaid expiry and provider rules; preserve abouts.me fallback. |
| R3-05 | Backlog | Customer transfer request tracking, initial INR 100 adjustable fee, provider charges, outstanding balances and provider/legal constraints. |

## Releases 4 and 5: later proposals

These provisional releases are included so work is not lost; sequencing and dates remain unapproved.

| ID | Status | Pending work / source |
| --- | --- | --- |
| R4-01 | Backlog | Agent registration, customer ownership/authorization, editable permissions, removal and 24-hour scheduled revocation, notifications and audit. [Profile agents](business-context.md#profile-agents-later-phase) |
| R4-02 | Backlog | Billing permissions, protected payment details and customer notification for agent financial actions. |
| R4-03 | Backlog | Tier-based agent creation fees, cash versus platform collection, dual cash confirmation and disputes. |
| R4-04 | Backlog | Commission eligibility, selected renewal agent, actual paid profile charge, rate changes and rounding. |
| R4-05 | Backlog | Secure payout details, threshold and monthly scheduling, statements, failed payouts, chargeback review, tax and withholding. |
| R5-01 | Backlog | Owner profile-view/contact-click counts, anonymous visits, measurement privacy and consent review. [Analytics and comments](business-context.md#profile-analytics-and-visitor-comments-later-phase) |
| R5-02 | Backlog | Comments, owner-controlled public/private visibility, private visitor email, disclosure and moderation/privacy decisions. |

## Detailed execution checklist: architecture through end-to-end testing

These are child tasks of the items above. Status and evidence are recorded in each row; links by ID identify the parent work and prerequisites, not approval of any provisional scope. Before starting a child, record its acceptance criteria, responsible person, dependencies, and evidence in its tracking entry. Parent items remain open until all applicable children and business rules are verified; add children for uncovered edge cases as designs are refined.

Parent requirement IDs describe scope, not tasks that must be completed before their children. Treat child-task references as proposed sequencing and review actual dependencies when planning; a parent must not depend on its children and simultaneously block their start. Conditional tasks such as D-38 and T-15 apply only if the corresponding proposal is approved and built; record the scope decision and exclusion rather than marking unperformed work Done.

### Architecture and delivery foundations

| ID | Status | Parent / prerequisite | Small task and completion evidence |
| --- | --- | --- | --- |
| A-01 | Backlog | P-04, P-08 | Establish team capacity, release constraints and prioritized requirement list; record unresolved scope questions. |
| A-02 | Backlog | A-01, P-04 | Estimate staffing, hosting, support, messaging, payment fees and other monthly costs; present budget and date risks to owner. |
| A-03 | Backlog | P-05, A-01 | Document current static-site boundaries and proposed system context, users and external dependencies. |
| A-04 | In progress | A-03 | [Alternatives and trade-offs](architecture-feasibility.md#3-decision-record-application-and-deployment) documented; owner selected Django and PostgreSQL on 18 December 2026. Technical-team review and operating model remain open. |
| A-05 | In progress | A-04 | [Initial boundaries](foundation-architecture.md) and broader proposed components are documented; refine responsibilities and interfaces for each slice with technical review. |
| A-06 | In progress | A-05 | Initial account, optional Django user link and draft model documented; authentication, profiles, published versions, subscriptions and lifecycle design remain open. |
| A-07 | Backlog | A-05, P-06 | Design payment-attempt and renewal states, provider events/status checks, reconciliation, concurrency and duplicate prevention. |
| A-08 | Backlog | A-05, R1-29, R1-33 | Design tickets, content moderation, roles, authorization and administrator audit boundaries. |
| A-09 | In progress | A-03, R1-08 to R1-19 | Initial public catalog and example-preview navigation implemented; mobile/desktop editing, publication and error-recovery designs remain open. |
| A-10 | Backlog | A-05, P-07 | Document trust boundaries, threat and privacy risks, account recovery, data retention and specialist-review dependencies. |
| A-11 | Backlog | A-05, R1-35 to R1-39 | Design India hosting, backup/restore, monitoring, incident response, performance and accessibility verification. |
| A-12 | Backlog | A-05, PX-01 to PX-04 | Propose support investigation, logs and reprocessing design; retain provisional scope and obtain decisions before implementation. |
| A-13 | Backlog | A-04 to A-12 | Link requirements to designs, open decisions and test scenarios; seek business and technical review without assuming approval. |
| A-14 | Backlog | A-04, P-04 | Design environments, CI checks, deployment approval, rollback/recovery and migration safeguards. |
| A-15 | Backlog | P-03, P-08 | Reconcile existing tracker if accessible; add ownership and dependency links without duplicating work. |

### Implementation foundations

| ID | Status | Parent / prerequisite | Small task and completion evidence |
| --- | --- | --- | --- |
| D-01 | In progress | A-04, A-05 | Assistant created the separate [application foundation](../webapp/README.md) on 18 December 2026; the former doctor sample was subsequently removed. Technical review and PostgreSQL connectivity verification remain open. |
| D-02 | In progress | A-14 | [Development CI run 50473809428](https://github.com/baluMahendra3/abouts-me-profile/actions/runs/50473809428) passed both Windows/SQLite and isolated PostgreSQL 16 jobs for commit `31cb129`. On 21 December 2026 the full local SQLite suite ran 360 tests successfully with 43 skipped; Django system checks passed and `makemigrations --check --dry-run` reported no changes. PostgreSQL CI was not run for this increment. On 19 December the suite ran 353 tests successfully with 43 skipped after contact-form control changes. [CI run 50473471988](https://github.com/baluMahendra3/abouts-me-profile/actions/runs/50473471988) previously failed the PostgreSQL full suite while all available module diagnostics passed; its cause remains unknown and the later full run passed. An earlier PostgreSQL pricing diagnostic failed; a per-test price fixture was added because transactional tests can flush migration seed data, and the subsequent CI run passed. Earlier address validation tests were corrected to allow backend-specific database errors. Detailed job logs and individual CI test counts were unavailable without GitHub authentication. Local PostgreSQL was unavailable, and Application Control blocked the local psycopg binary. PyPI metadata reported no advisories for the 14 pinned distributions; this is not an exhaustive security scan. Dependency hashes and a security-update process remain open: the local lock generator was blocked by Application Control. Installing that tool also upgraded pip in the local virtual environment to 26.3.1. |
| D-03 | In progress | A-10, A-14 | Local settings require an environment-provided secret. Production secrets and environment separation remain undesigned and unverified. |
| D-04 | In progress | A-06 | Internal draft model has review-date, section-order and section-title migrations; in-memory synthetic SQLite upgrades preserved existing drafts on 18 December 2026. Production migration, PostgreSQL upgrade verification and customer-data safeguards remain open; rolling back these migrations would discard stored review extensions, section choices or names. |
| D-05 | In progress | A-05, A-09 | On 18 December 2026 the assistant added [shared navigation and a skip link](../webapp/core/templates/core/base.html), plus [linked preview errors](../webapp/core/templates/core/try_template.html) and compatible selection recovery. Acceptance for this slice: keyboard skip and navigation work, errors link to their fields, and retry preserves entered text and a valid template choice. Focused Django tests and browser checks at mobile and desktop sizes, including JavaScript-disabled preview, passed. Broader loading/error patterns and independent accessibility and screen-reader review remain open; no separate Business, Architect, Developer, Tester or Progress Agent review was performed. |
| D-06 | In progress | A-11 | On 21 December 2026 the assistant added default-off [process-liveness and database-connectivity checks](../webapp/core/health.py), with generic responses and no database-error details. Liveness remains available during maintenance; the database check does not. Focused SQLite tests covered disabled mode, maintenance, invalid hosts, database errors, unexpected query results and address-prefix conflicts. These checks do not prove customer journeys, schema or provider readiness. Access restrictions, timeouts, production logging, monitoring and operational approval remain open. |

### Release 1 implementation slices

| ID | Status | Parent / prerequisite | Small task and completion evidence |
| --- | --- | --- | --- |
| D-07 | In progress | R1-01, A-06 | Internal [Django user model](../webapp/identity/models.py), optional account mapping, atomic [inactive account setup](../webapp/identity/account_setup.py) and guarded [activation](../webapp/identity/account_activation.py) exist. Activation requires a new bound marker, verified email and confirmed readable authenticator; it does not reactivate a later-disabled or unmanaged identity. Focused SQLite tests and an in-memory forward migration passed; new PostgreSQL concurrency and target migration remain unverified. Existing identities are not backfilled. No registration or privacy notice is exposed. Delivery, mobile verification, production safeguards and specialist review remain open; no independent agent review performed. |
| D-08 | In progress | R1-02, D-07 | Internal inactive [password provisioning](../webapp/identity/credentials.py), [email verification](../webapp/identity/email_verification.py) and atomic [verified-email/password/authenticator checks](../webapp/identity/password_authentication.py) have focused tests. A customer [sign-in and session flow](../webapp/core/views.py) now checks all three factors and is disabled by default with `ABOUTS_CUSTOMER_SIGN_IN_ENABLED=0`; focused tests cover success, rejected credentials, authenticator replay, CSRF, POST-only sign-out and clearing sessions when sign-in is disabled. Seven focused tests and the 360-test local suite passed on 21 December 2026. Email delivery, signup, recovery, measured timing/anti-enumeration, session policy, production safeguards and independent security review remain open. |
| D-09 | Backlog | R1-02, D-07 | Implement mobile OTP sign-in and verified mobile. |
| D-10 | Backlog | R1-02, D-07 | Implement Google sign-in using verified identity checks. |
| D-11 | In progress | R1-02, R1-03 | On 18 December 2026 the assistant added internal [authenticator enrollment and code checks](../webapp/identity/authenticator.py) with encrypted secrets, provisional 30-second codes and one-step drift, and replay checks. The default-off development sign-in uses these checks; internal activation also verifies that the confirmed secret is readable. Focused SQLite tests passed; PostgreSQL for activation remains unverified. Global rate limiting, recovery, key rotation, customer enrollment UI and independent security review remain open. Do not use with real customer data. No separate Business, Architect, Developer, Tester or Progress Agent review was performed for this increment. |
| D-12 | In progress | R1-03, R1-04 | An internal [sign-in lockout service](../webapp/identity/signin_lockout.py) creates one undelivered notice event per lockout transaction; [tests](../webapp/core/test_signin_lockout.py) cover boundaries, event-write failure and concurrency. The assistant added notice events on 18 December 2026; PostgreSQL CI passed, though detailed logs were not inspected. It is used by an internal password/authenticator check but not a customer sign-in flow and sends no alerts. Historical lockouts are not backfilled. Identity linking, recovery, contact changes, alert delivery, retention, privacy review and independent security review remain open. Do not use real customer data. No separate Business, Architect, Developer, Tester or Progress Agent review was performed for this increment. |
| D-13 | Backlog | R1-05 to R1-07, P-07 | Implement applicable privacy, deletion request, guardian and abuse safeguards after required policy decisions. |
| D-14 | In progress | R1-08, R1-09 | Assistant implemented public browsing of five preliminary synthetic examples. On 18 December 2026 an unsaved section chooser was added to example pages; it enforces a five-section maximum and retains a five-section JavaScript-disabled fallback. Template selection and usable saved-profile rendering remain open; see [setup](../webapp/README.md). No independent agent review performed. |
| D-15 | In progress | R1-09, R1-10 | Economy text validation is used by a temporary preview. Internal drafts support revision-checked selection, ordering, renaming and About/Services/Achievements text without deleting hidden content; focused SQLite checks passed. A default-off editor saves those text and section choices alongside template and appearance choices. The provisional 2,000-character section-text and 100-character section-name limits require confirmation. The internal content-only check is not an authorization or publication gate. Other section content, administrator-configurable fields and media remain open. No independent agent review performed. |
| D-16 | In progress | R1-11, R1-12 | The temporary unsaved preview supports mobile/desktop width approximations. On 19 December 2026, provisional font/color presets, search/social examples and section selection, transfer, renaming and reordering received focused SQLite and synthetic desktop/mobile browser checks. On 21 December a default-off development editor added manual/in-page autosave, conflict and write-error handling, a live in-browser preview and an owner-scoped last-saved preview. Synthetic browser checks covered creation, live edits, escaped text, section order, template changes, competing edits, failed-request retry and mobile controls/widths. Browser-closure recovery and independent accessibility review remain open. |
| D-17 | In progress | R1-13, R1-14 | [Draft storage](../webapp/core/drafts.py) supports category/template switching and open-or-create recovery. A default-off development UI supports those operations with owner-scoped limit messaging and preserves current common and hidden section text. Internal [profile snapshots, explicit recovery and selected-section preview](../webapp/core/profile_snapshots.py) support versions 1 and 2 and version 3 with an unreserved draft address choice. Focused SQLite and synthetic browser checks passed; new PostgreSQL concurrency tests are unverified locally. Isolated PostgreSQL CI previously passed older application concurrency tests, but not the new UI increment. Snapshots are not publication. [Review and reminder candidates, extensions and undelivered events](../webapp/core/draft_reviews.py) use provisional UTC rules requiring owner confirmation. Full customer access, category-specific media/future-field compatibility, authorized review, audit, reminder delivery and retention remain open; no deletion occurs. Independent agent review remains unverified. No separate Business, Architect, Developer, Tester or Progress Agent review was performed for this increment. |
| D-18 | In progress | R1-15 to R1-17 | Address syntax and initial reserved-name validation were implemented on 18 December 2026. On 19 December the assistant added internal [address availability, reservation and confirmed change groundwork](../webapp/core/address_reservations.py) with database uniqueness, stale-name rejection and a caller-owned transaction requirement. On 21 December a default-off development availability UI added live and manual point-in-time checks; the gated editor can retain an unreserved, incomplete address choice. Focused SQLite, synthetic browser checks and an in-memory forward migration passed. PostgreSQL for this increment, publication-state checks, rate limiting, route conflicts, complete reserved names and retention remain open. No independent agent review performed. |
| D-19 | In progress | R1-18 | On 19 December 2026 the assistant added internal [synthetic contact-request storage](../webapp/core/contact_requests.py), owner-scoped access, bounded inbox listings, read/unread state, undelivered events and a default-off owner setting. On 21 December a default-off [owner inbox and settings UI](../webapp/core/contact_views.py) added bounded profile lists, explicit UTC display, CSRF and stale-state handling. No-op read/setting writes now recheck the revision atomically; focused SQLite tests passed, with PostgreSQL race tests added but not run locally. A synthetic mobile browser check covered private message display and setting toggles. Earlier PostgreSQL CI passed before this increment; an earlier full run failed for an unknown reason while its contact diagnostic passed. Public submission, publication checks, notice delivery, replies and privacy review remain open; use synthetic data only. |
| D-20 | Backlog | R1-18 | Implement contact-request retention, spam controls and failed-save recovery. |
| D-21 | In progress | R1-19 | On 19 December 2026 the assistant added internal draft search metadata with 60/200-character limits, automatic defaults and revision-checked overrides, plus unsaved search/social examples. On 21 December a default-off development editor and private live/saved search and social previews were connected to those settings. Focused SQLite and synthetic browser checks passed; earlier isolated PostgreSQL CI passed before the new UI, with detailed logs unavailable. Images and indexing/removal requests remain open; no search engine is contacted. |
| D-22 | In progress | R1-20, R1-33 | On 19 December 2026 the assistant added internal [Economy price lookup and supplied-tax breakdown](../webapp/core/pricing.py), seeded at INR 999 per year, and [synthetic no-coupon quote records](../webapp/core/checkout_quotes.py). Focused SQLite tests and isolated PostgreSQL CI passed; detailed CI logs were unavailable. The recorded time is not proof of customer display or confirmation. Authorized configuration, audit, production price lock, verified payment start, actual tax calculation, checkout display and availability, target-environment verification and independent review remain open; do not use for customer charges. |
| D-23 | In progress | R1-21, R1-22 | The assistant added [coupon arithmetic and eligibility](../webapp/core/coupon_calculation.py), [synthetic capacity reservations and logical-charge bindings](../webapp/core/coupon_reservations.py). The combined reservation/binding operation rolls back newly reserved capacity on failure; focused SQLite and isolated PostgreSQL CI passed. Percentage discounts use a provisional half-up paise rule and expiry is exclusive; both require review. Bindings do not verify real charges; reservations do not consume or release uses and retries do not prove current eligibility. Codes, discount configuration, abandoned-reservation recovery, zero-cost activation, authorization and independent review remain open; no checkout is connected. |
| D-24 | Backlog | R1-23, A-07, P-06 | Implement provider integration, unique payment attempts, status confirmation and pending-payment protection. |
| D-25 | Backlog | R1-23, D-24 | Implement confirmed-failure retry, duplicate-charge handling and unresolved-payment escalation. |
| D-26 | Backlog | R1-24, D-24 | Implement receipts, payment history and business invoice-request flow. |
| D-27 | Backlog | R1-25, P-06, P-07 | Implement renewal choices, required authorization, reminder scheduling and price-change notices. |
| D-28 | Backlog | R1-26, R1-27 | Implement expiry, pending grace, late success, publication safeguards and retained-content review. |
| D-29 | In progress | R1-29, R1-30 | On 19 December 2026 the assistant added internal [support ticket storage](../webapp/core/support_tickets.py), operation-ID retries, provisional requester priority, limited account-owned status changes and paginated owner-scoped ticket and undelivered event lists. On 21 December a default-off [account ticket UI](../webapp/core/support_views.py) added owner-scoped create/list/detail, priority and recorded-update pages and transactionally rechecked verified contact ownership; test tickets are not sent to support. No-op priority changes now recheck the revision atomically. Focused SQLite and synthetic browser checks passed; PostgreSQL for this increment was not run. Earlier isolated PostgreSQL CI passed before the new UI; detailed logs were unavailable. Guest access, customer close/reopen UI, staff actions, attachments, notification delivery, retention and privacy safeguards remain open. No independent review performed. |
| D-30 | Backlog | R1-30 | Implement guest email-OTP ticket close/reopen without exposing ticket details. |
| D-31 | Backlog | R1-31, R1-32 | Implement feedback, profile reports, reviewer decisions, suspension notices and review requests. |
| D-32 | Backlog | R1-33, A-08 | Implement staff MFA, role authorization, administrator actions and audit history. |
| D-33 | Backlog | R1-34, A-11 | Implement authorized first-release platform metric collection with defined calculations and privacy safeguards. |
| D-34 | Backlog | R1-35, A-11 | Implement configured backup, restoration and retention safeguards; document operational procedure. |
| D-35 | In progress | R1-36, A-11 | On 19 December 2026 the assistant added internal [journey-check bookkeeping and undelivered alert events](../webapp/core/availability.py), with focused SQLite tests for the 99% boundary, gaps, retry conflicts, failure recovery and bounded processing. Isolated PostgreSQL CI passed; detailed logs were unavailable. UTC boundaries are provisional; this is not live monitoring. Scheduling, delivery, authorized reporting, safe payment-check coverage and independent review remain open. |
| D-36 | In progress | R1-37, R1-38 | On 19 December 2026 the assistant added an internal [LCP target calculation](../webapp/core/performance.py) and a disabled-by-default [503 outage mode](../webapp/core/middleware.py). Focused local tests and synthetic desktop/mobile page checks passed. The calculation collects no visitor data; the outage page requires the app to be running. Real measurement, segmentation, owner reporting, privacy safeguards, accessibility review, automatic detection and edge fallback remain open. |
| D-37 | Backlog | R1-39, A-11 | Prepare authorized incident-response workflow and customer notification mechanism. |
| D-38 | Backlog | PX-01 to PX-04, A-12 | If approved, split and implement support enhancements with permission, audit, retry and privacy safeguards; otherwise keep deferred. |

### Development work controls

Apply these controls to each relevant implementation slice above; record results against the slice rather than treating this table as evidence of completion.

| ID | Status | Parent / prerequisite | Small task and completion evidence |
| --- | --- | --- | --- |
| W-01 | Backlog | P-08, A-13 | Split each selected feature into independently testable work items with business-rule links, acceptance criteria, role owner and actual prerequisites. |
| W-02 | Backlog | W-01 | Inspect existing behavior, designs and related code; record missing decisions before implementation. |
| W-03 | Backlog | W-01, A-05 | Define relevant UI, service, data and integration contracts and compatibility impacts for each slice. |
| W-04 | Backlog | W-03 | Implement each approved slice with validation, permission enforcement and explicit failure handling. |
| W-05 | Backlog | W-04 | Add focused automated unit and integration checks for the changed behavior and boundary/failure cases; record commands and results. |
| W-06 | Backlog | W-04 | Record schema or configuration changes, migration and rollback considerations, secrets handling and deployment prerequisites where applicable. |
| W-07 | Backlog | W-04, W-05 | Review affected code and business rules; document defects, risk, actual reviewer and any unperformed independent review. |
| W-08 | Backlog | W-05, W-07 | Hand off requirement links, changed files, test evidence, open defects, operational impact and next action to the relevant roles. |
| W-09 | Backlog | W-08 | Update each affected tracker item and its parent with status, date, evidence, blockers and actual agent participation; do not mark a parent Done prematurely. |
| W-10 | Backlog | A-14, T-19 | Prepare release deployment and rollback runbook, operational handover and post-deployment checks without deploying or approving a release by assumption. |

### Verification and end-to-end completion

Execute only in an authorized isolated environment with synthetic data and provider test facilities. Entries distinguish tests actually run from tests still planned; link actual environment, commands, results, defects and re-test evidence to each entry.

| ID | Status | Parent / prerequisite | Small task and expected verification |
| --- | --- | --- | --- |
| T-01 | Backlog | P-08, A-13 | Prepare requirement-to-scenario matrix covering normal, boundary, denied and failure paths; flag missing acceptance criteria. |
| T-02 | Backlog | D-02, T-01 | Prepare isolated test environments, accounts and synthetic data; record external dependencies and simulation limits. |
| T-03 | In progress | D-07 to D-13 | Local SQLite tests cover atomic inactive setup and rollback, email verification, authenticator and lockout boundaries, undelivered notice-event rollback, verified-email/password/factor failure cases, dummy-password-work paths, and the gated sign-in/session flow. New activation tests cover account/user binding, stale identity evidence, missing factors or keys, disabled identities, rollback and sign-in after activation. A synthetic in-memory forward migration preserved legacy data without backfilling markers. PostgreSQL for activation and migration remains unverified. Signup, measured timing and enumeration resistance, alert delivery, recovery, request authorization, privacy and independent testing remain open. |
| T-04 | In progress | D-14 to D-17 | Assistant tested five example links and temporary text previews, including input limits. On 19 December 2026, synthetic desktop/mobile browser checks covered section transfer, selection limits, renaming, reordering, keyboard focus, template switching, escaping and preservation of hidden section text. Server-side fallback was tested, but a fresh JavaScript-disabled browser check was blocked by the browser's session-affinity restriction. On 21 December local Django client tests and synthetic browser checks covered saved template/section choices, live and private previews, mobile controls/widths, Unicode search limits, escaping, autosave and a mobile-width validation case. Media limits, full device behavior, assistive-technology testing and independent accessibility review remain unverified. |
| T-05 | In progress | D-16, D-17 | Local SQLite tests cover draft-limit recovery, review-date boundaries, ordered section selection and renaming, content-only validation, versioned snapshot capture/restore including unreserved draft address choices, retry, selected-section projection and stale-write handling; synthetic in-memory forward migrations preserved existing data. On 21 December Django client tests covered default-off access, session ownership, CSRF, manual/autosave, conflict preservation, template/section rollback and private preview. Synthetic browser checks covered competing edits and retry after a failed request. Earlier PostgreSQL CI passed concurrent creation, review extension, section selection, renaming and content-write tests; PostgreSQL testing of the new UI, browser-closure recovery, authorized review and reminders remain unverified. |
| T-06 | In progress | D-18, D-21 | Assistant previously tested address-format boundaries and reserved examples locally. Focused SQLite tests and synthetic browser checks now cover development availability feedback, invalid input, stale responses and failure recovery; the result is not a reservation. Draft metadata and unsaved search/social examples have focused checks. PostgreSQL for the new UI, production availability policy, publication, unpublishing, social images and search requests remain unverified. |
| T-07 | In progress | D-19, D-20 | Local SQLite tests cover owner-only inbox/settings access, CSRF, pagination, escaping, read-state changes, stale revisions and write failures. Synthetic mobile browser checks covered the inbox and setting toggles. New PostgreSQL no-op race tests were not run locally. Public submission, notifications, replies, retention, spam and save-failure recovery remain unverified. |
| T-08 | Backlog | D-22, D-23 | Test pricing, taxes, price-lock boundaries, coupon eligibility and free activation/renewal authorization. |
| T-09 | Backlog | D-24, D-25 | Test provider success, failure, pending and unknown states, concurrent attempts, repeated events, retries and duplicate charges in test facilities. |
| T-10 | Backlog | D-26, D-27 | Test receipts, invoice requests, renewal consent, reminders and price-change notice boundaries. |
| T-11 | Backlog | D-28 | Test grace expiry, failure during grace, late success, retention and suspension/deletion/voluntary-unpublish protections. |
| T-12 | In progress | D-29, D-30 | Local SQLite tests cover gated account ticket creation/listing, verified contact ownership, retry IDs including a simulated unconfirmed commit, priority updates, consistent ticket/update snapshots, recorded-update pagination, CSRF, escaping and unauthorized access. Synthetic mobile browser checks covered the test-ticket form, detail, priority update and recorded-update paging. PostgreSQL for the new UI, snapshot consistency and no-op priority race, guest tickets, status changes, OTP, attachments and independent review remain open. |
| T-13 | Backlog | D-31, D-32 | Test reports, feedback, suspensions, staff role boundaries, administrator MFA and audit. |
| T-14 | Backlog | D-33 to D-37 | Verify metric definitions and permissions, backup restoration, alerts, incident workflow, accessibility and performance against recorded targets. |
| T-15 | Backlog | D-38 | If support enhancements are approved and built, test investigation access, masking, audit, failed retry and no duplicate effect. |
| T-16 | Backlog | T-02 to T-10 | End-to-end: browse, sign up, verify, build and preview, pay or use an eligible free coupon, publish and view the profile. |
| T-17 | Backlog | T-05 to T-12 | End-to-end: edit a published profile, recover a failed save, contact its owner, raise and track a support ticket. |
| T-18 | Backlog | T-09 to T-11 | End-to-end: pending/failed renewal through grace and recovery, including safe handling of duplicate or late confirmation. |
| T-19 | Backlog | T-03 to T-18 | Record defects, severity, reproduction and evidence; fix through appropriate role, re-test changes and run affected regression tests. |
| T-20 | Backlog | T-14, T-19, P-06, P-07 | Compile test evidence and residual risks; obtain owner and technical release decision only after required gates are satisfied. |

### Later-release design, build, and test slices

All assignments below follow the provisional roadmap; no dates or approval are implied.

| ID | Status | Parent / prerequisite | Small task and completion evidence |
| --- | --- | --- | --- |
| L-01 | Backlog | R2-01, R2-02 | Design and implement expanded tier entitlements, templates and video handling after limits and formats are confirmed. |
| L-02 | Backlog | R2-03, R2-04 | Resolve billing examples and implement upgrade/downgrade calculations and limit enforcement. |
| L-03 | Backlog | R2-05, R2-06 | Resolve prepaid-year, conversion, renewal and commission interactions; implement approved rules. |
| L-04 | Backlog | L-01 to L-03 | Test tier entitlements, media, upgrade/downgrade calculations and prepaid-year transitions end to end. |
| L-05 | Backlog | R3-01 | Compare domain providers and verify pricing, ownership, integration and transfer conditions. |
| L-06 | Backlog | R3-02, R3-03, L-05 | Design and implement connection verification, assisted setup, registration, separate billing and fallback. |
| L-07 | Backlog | R3-04, R3-05, L-05 | Implement independent renewal, reminders, expiry handling and authorized transfer requests/fees. |
| L-08 | Backlog | L-06, L-07 | Test domain connection, purchase, failed renewal, fallback and transfer flows using provider-approved test facilities. |
| L-09 | Backlog | R4-01 to R4-05 | Refine and implement agent authorization, fees, commissions, payout and specialist-reviewed safeguards in separately testable slices. |
| L-10 | Backlog | L-09 | Test agent access removal, eligible commissions, payout failures and disputes end to end. |
| L-11 | Backlog | R5-01, R5-02 | Refine and implement owner analytics and comments after privacy and moderation decisions. |
| L-12 | Backlog | L-11 | Test analytics, anonymous visits, comment visibility, private email and moderation safeguards. |

## Coverage check

- The existing release items map to sections of the business context; the execution checklist adds architecture, build and test children without changing their release scope. Parent rows are not complete merely because one child passes.
- This is a manually reviewed baseline, not a claim that every atomic requirement or edge case has an individual task. A formal plan-to-tasks quality gate cannot run because `constitution.md` and `plan.md` are not present; requirement-to-task mappings and acceptance criteria must be refined as designs are agreed.
- The planned user journeys do not establish that the platform exists or that end-to-end tests have run. Provider, legal and accessibility evidence remains outstanding.

## Coverage and open decisions

- Cross-reference the complete [open questions](business-context.md#open-questions), [recommendations](business-context.md#recommendations-and-assumptions), and detailed section rules before designing or closing an item. Provisional contact-reply email delivery, report-review timing, optional video formats and domain-provider selection need review; they are not approvals.
- Some source requirements lack a clear release assignment, including additional categories and advanced operational tools. Keep them visible and seek a decision rather than assuming inclusion. Assess tier-change and advance-year edge cases with later agent features where they intersect.
- No complete requirement-by-requirement implementation or test audit has been performed. Absence of verified evidence is not proof of absence; revisit status after inspecting the relevant implementation and actual test results. No percentage complete is claimed.
