# Business context

Status: Draft, based on discussions with the project owner. Details remain subject to refinement.

## Working preference

The owner prefers consolidated, suitable default recommendations instead of a separate question for every detail. Propose routine, non-conflicting defaults in batches and label them as provisional; do not present them as approved requirements or override recorded decisions. Seek the owner's input when a material business or scope decision, important ambiguity, or blocker requires it. Legal and provider-dependent matters require verification rather than assumptions.

For onboarding and status updates, distinguish the static placeholder and development foundation from planned platform features. Treat the first-release scope and Decisions as recorded direction, while the later-release sequence and proposed support and administrator enhancements remain provisional. Do not describe estimates, provider capabilities, legal reviews, or features as verified or complete without evidence.

## Team collaboration and decision-making

- The [Business Agent](../.github/agents/business.agent.md) helps clarify business needs, maintain this context, and check work against requirements. The [Architect Agent](../.github/agents/architect.agent.md) recommends and explains technical designs, delivery approaches, and operational safeguards based on those needs.
- The [Developer Agent](../.github/agents/developer.agent.md) implements requested work against the requirements and design, with focused tests. The [Tester Agent](../.github/agents/tester.agent.md) verifies functionality using risk-based manual and automated tests and reports evidence and defects.
- The [Progress Agent](../.github/agents/progress.agent.md) helps track work, evidence, blockers, and next steps when asked. The local [release progress tracker](release-progress.md) is the initial baseline; GitHub Issues is recommended for a shared backlog but access and setup have not been verified. Reconcile tracker entries before adopting it; keep business direction in this document.
- The owner prefers all five agents to contribute to each request for accuracy. Actual agent invocation depends on the available runtime, permissions, and applicable constraints; identify the role perspectives needed, record which agents actually participated, and disclose any unavailable or unperformed review. Never claim that every agent ran automatically.
- For each requested piece of work, share relevant requirements, release boundaries, assumptions, open decisions, and dependencies with the people designing, implementing, and testing it. Link reviews to available evidence and identify missing or conflicting information; a handover is not proof of implementation or approval.
- Routine non-conflicting recommendations remain provisional. The owner resolves material business, scope, pricing, and policy decisions; the business owner and technical team jointly approve release. Technical choices, specialist reviews, costs, and provider capabilities must not be presented as approved or verified without evidence.
- The agents assist when involved; they do not automatically monitor work, consult stakeholders, run tests, or approve releases.

### Lightweight delivery workflow

- For each task, identify its goal, relevant business-context sections, release boundary, acceptance criteria, and existing design or implementation evidence. Record unresolved blockers without inventing requirements; continue independent work where safe.
- Consider all five role perspectives for each request. Business clarifies requirements, architecture addresses material design choices, development implements and runs focused checks, testing independently verifies higher-risk or requested work when available, and progress tracks evidence and blockers. Involve agents as available and appropriate to the task and applicable constraints; do not present a role perspective as an independent agent review. Parallelize independent work only when it will not conflict.
- Use a concise handover: scope and requirement links, affected files or design, decisions and assumptions, checks run with results, outstanding defects and risks, and the next responsible role. Reuse existing evidence instead of repeating work; do not treat a handover or self-review as independent validation.
- If a defect or mismatch is found, record expected and actual behavior with evidence, have the appropriate role address it, and verify the changed behavior. Report blocked or untested items explicitly. Completion of a task does not imply overall product or release approval.
- Keep this document authoritative for recorded business direction and open questions; use design artifacts for technical proposals and decisions, and code and test results as evidence of actual behavior. When sources disagree, flag the conflict and resolve it with the appropriate owner rather than silently choosing one.

## Vision and business idea

abouts.me is envisioned as a self-service platform for creating profile websites without coding. People can choose a template, enter information, customize its appearance, preview the result, and publish it digitally.

Profiles may describe people, businesses, tools, products, items, movies, games, or other subjects. A former doctor sample was removed at the owner's request; it did not limit the platform's intended scope.

## Intended users and stakeholders

- Customers create and own profiles for their chosen subjects.
- Visitors view published profiles.
- Administrators manage the platform and authorized access.
- In a later phase, profile agents can help customers create profiles and earn commissions. These are human service providers, not the Business Agent used to maintain project knowledge.

## Current project

The repository currently contains:

- A neutral static placeholder at [`index.html`](../index.html).
- A separate Django development foundation in [`webapp/`](../webapp/), including temporary template previews and internal draft-storage groundwork.
- The former doctor pages and unused static assets were removed.

These are observations about the existing repository, not a statement of the future business scope or an assessment of deployed functionality.

## First-release scope

- Launch the Economy tier with five templates: two professional, two business, and one general-purpose. Premium and Ultra Premium are planned for later.
- The builder and profile content will initially be in English.
- Include the support-ticket system, coupons, and automatic renewal, subject to applicable consent and payment-provider requirements.
- Include a contact form on Economy profiles.
- Include basic search metadata, search indexing requests, and social-sharing previews.
- Offer all three planned sign-in methods at launch, with authenticator setup during account setup.
- Connecting an existing domain, purchasing domains through the platform, advance-paid years, agent-assisted profiles, profile analytics, and visitor comments are planned for later.
- The release timing of other proposed features remains to be determined.
- Target public launch on 31 January 2027 without a pilot. The business owner and technical team approve release together; unresolved critical payment, security, data-loss, legal, or privacy blockers prevent launch.
- Initial targets for the first three months after launch are 1,000 signups and 100 paid profiles. Track signups, published profiles, paid subscriptions, and renewals; platform-wide metrics are available to the Owner and specifically authorized staff. A separate published-profile target remains open.
- The internal team will build and operate the platform. The initial monthly budget is a flexible INR 10,000 target for all costs, including the team. If estimated costs exceed it, review costs and scope with the owner before committing.
- The owner will arrange a qualified specialist for the required legal and privacy review; the review has not yet been completed.

## Proposed release roadmap

This sequence is a provisional planning recommendation, not a commitment or evidence of implemented functionality. Release dates after the first launch are undecided; confirm team capacity, costs, dependencies, and detailed scope before scheduling.

| Release | Proposed scope | Key dependencies and open points |
| --- | --- | --- |
| 1: Economy launch | Economy tier, five templates, English profile builder, payments, coupons, renewals, and support tickets, plus the other agreed first-release scope above. Assess the proposed support investigation tools, audit history, and administrator dashboards for inclusion. | Target 31 January 2027, subject to the existing joint approval and launch gates. Confirm feasibility, legal and privacy review, payment-provider capabilities, and the scope of proposed support tools. |
| 2: More plans | Premium and Ultra Premium, additional templates, video features, tier changes, and advance-paid years. | Refine tier capabilities, billing and credit calculations, video support, and payment rules before implementation. |
| 3: Custom domains | Connect existing domains, purchase domains, manage domain renewals, and request transfers. | Select a provider and verify registration and renewal prices, transfer rules, integration, and legal requirements. |
| 4: Profile agents | Customer-authorized agent access, assisted profile creation, creation fees, commissions, and payouts. | Define and verify permissions, payout security, commission handling, tax obligations, and provider support. |
| 5: Engagement | Profile-owner visitor-view and contact-click analytics, plus visitor comments. | Define privacy, consent, moderation, retention, and safeguards before launch. This is separate from platform-level operational analytics. |

The ordering and grouping of later releases can change after feasibility and business review. Do not treat the roadmap as overriding the first-release scope or resolving open requirements.

## Requirements and acceptance criteria

These are draft requirements from the owner, not evidence that the features have been implemented. Some describe later phases; see First-release scope above.

### Self-service profile creation

- Support profiles for many kinds of subjects, rather than limiting the platform to one profession or category.
- Let customers create accounts, choose a template, enter their content, and save and edit profiles.
- Let visitors browse templates before signup; an account is required to create a profile.
- Support sign-in with email and password, mobile number and OTP, and Google. One customer account can manage multiple profiles, each with its own subscription.
- Require name, email, mobile number, address, gender, and date of birth at signup. Explain the purpose of personal data collection and protect that information; detailed privacy and security requirements remain open.
- Provide suitable input fields and guidance, including applicable content-length limits. Example content includes descriptions, photos, achievements, services, and contact information.
- Let customers choose, rename, and reorder sections within their tier limits. Required fields depend on the profile category and are configurable by authorized administrators; contact details and social links are optional.
- Accept JPEG, PNG, and WebP photos up to 5 MB each. Premium and Ultra Premium support embedded and uploaded videos, with uploads up to 100 MB each; both types share the tier's video limit.
- Show an updating preview during content entry, with mobile and desktop views. On mobile, use separate Edit and Preview tabs.
- Let customers customize appearance without coding, within the capabilities of their chosen tier.
- Let customers create and preview profiles for free; payment is required before publication, subject to eligible coupons.
- Save drafts automatically and provide a manual Save option. Show saving, saved, and failed states; on failure, show an error and allow retry without discarding the edits.
- Allow incomplete drafts, but validate required fields and length limits while editing and again before publication.
- Allow one unpublished draft per account, including unpublished edits to an already published profile. Three months after draft creation, flag it for an administrator to decide whether to remove it or extend retention.
- When a customer attempts another draft, explain the limit and offer to open the existing draft. Send a reminder by email and SMS seven days before review; an administrator may choose a new review date. Removing unpublished edits does not affect the last published version.
- Changes to a published profile remain in draft until the customer previews and publishes them.
- Allow customers to switch templates and preserve compatible content. Block a customer-initiated template or tier change until the customer resolves content that exceeds the new limits.
- New profiles may be published immediately after payment, subject to platform rules; they are public and may be indexed by search engines.
- Customers choose an available abouts.me address and may change it later. The old address becomes available to others; warn customers and require confirmation because existing links may eventually lead to another profile.
- Address names are 5-100 characters using lowercase letters, numbers, and hyphens; convert uppercase input to lowercase and do not allow leading or trailing hyphens. Reserve platform names such as admin, support, and billing. Check availability while entering the name and again before publication; reserve it on publication. An expired profile keeps its address during its one-year retention period.
- Customers may voluntarily unpublish a profile and retain it for later republication. The subscription continues until its normal expiry.

### Initial Economy templates

- Economy profiles are single-page websites with section navigation links and scrolling.
- Require a name, role, and description for a professional profile; a business name, category, and description for a business profile; and a title and description for a general profile.
- Offer About, Services, Achievements, Gallery, and Contact sections, plus a custom text section option, within the five-section limit. Keep the required description separate from these sections; photos and logos are optional.
- Keep empty optional sections visible. Optional contact actions can include phone, email, website, and social-media links that open the corresponding app or website.
- Offer preset font-and-color combinations.
- Use these initial fixed text limits, counting spaces: 100 characters for title or name, 100 for role or business category, 500 for the required description, and 2,000 per custom text section.

#### Template identities and visual direction

The five current Economy **examples** are identified in the
[template catalog](../webapp/core/catalog.py). Their names and categories are:

| Template | Identifier | Category | Current style |
| --- | --- | --- | --- |
| Professional Classic | `professional-classic` | Professional | `professional-classic` |
| Professional Modern | `professional-modern` | Professional | `professional-modern` |
| Business Classic | `business-classic` | Business | `business-classic` |
| Business Modern | `business-modern` | Business | `business-modern` |
| General Simple | `general-simple` | General | `general-simple` |

On 22 December 2026 the owner requested a cohesive, responsive look across the
implemented application, taking broad inspiration from the
[profile-page reference](https://dribbble.com/shots/25084587-Profile-Page):
clean typography, light surfaces, restrained dark text, soft color, rounded
cards and prominent profile identity. Adapt layouts to each screen rather than
copying the reference exactly. Profile examples use a cover, a decorative title
initial, section navigation and cards; the initial is not an uploaded photo.

The owner also chose **Professional Classic** for a distinct default design
inspired by the colors and card-based format of the
[HR platform reference](https://dribbble.com/shots/25570979-HR-Platform-Web-Design-App-Ronas-IT-Software-Develpment).
Its current design uses charcoal surfaces, light text, pale-blue accents and
profile section cards. It remains a general professional profile, not an HR
dashboard. Do not copy the reference photo or imply that salaries, work
tracking, calendars or other reference-only features are implemented.

The owner chose **Professional Modern**, the second example, for a distinct
default design inspired by the colors and general format of the
[digital agency reference](https://dribbble.com/shots/24986395-Digital-Agency-Landing-page-Design).
Its current design uses cream surfaces, golden-yellow accents, dark text and
bold profile headings. It remains suitable for any professional, not only
agencies. Do not copy the reference photo or imply that client counts and other
reference-only features are implemented.

The owner separately chose **Business Classic**, the third example, for a
distinct default design inspired by the colors and general format of the
[business landing-page reference](https://dribbble.com/shots/25966543-Logistics-Company-Web-Design-Landing-Page).
Its current design uses a navy/blue hero, light text, amber accents and
business section cards. It remains suitable for any business, not just
logistics. The other four examples must not inherit this design unintentionally.
Use original or appropriately licensed assets; the reference images and
artwork are not included.

The owner chose **Business Modern**, the fourth example, for a distinct default
design inspired by the colors and general format of the
[e-commerce reference](https://dribbble.com/shots/25674472-E-commerce-Website).
Its current design uses blush and lilac surfaces, soft blue accents, dark text
and clean section cards. It remains suitable for any business, not just
healthcare or retail. Do not copy reference product images or imply that
product listings, shopping carts, checkout or medical claims are implemented.

The owner chose **General Simple** for a distinct default design inspired by
the colors and general format of the
[streaming-platform reference](https://dribbble.com/shots/26041559-Movie-Streaming-Platform-Web-App).
Its current design uses dark charcoal and teal surfaces, light text, warm
gold accents and section cards. It remains suitable for any topic, not just
movies. Do not copy reference film imagery or imply that playback, streaming,
movie catalogs, ratings or other reference-only features are implemented.

For template work, maintain the selected design consistently in the catalog
thumbnail, public example, temporary preview, live draft preview and saved
draft preview. The existing Forest and Warm presets intentionally override
template-default colors. Preserve compatible content, selected sections, their
order and the no-JavaScript fallback when changing templates; retain responsive
layout, keyboard access, readable contrast and clear errors.
See the shared [styles](../webapp/core/templates/core/base.html), the
[preview templates](../webapp/core/templates/core/) and the
[application README](../webapp/README.md) for current implementation details.

These are development examples, not completed published-profile templates.
Public profile creation and publication are unavailable; the saved-draft editor
is a gated development feature. Do not imply that reference-only features such
as uploaded photos, portfolio projects, follower counts, shipment tracking or
quotes are implemented. Their availability and release scope require separate
work and verification.

### Profile contact form

- Include an optional owner-controlled contact form at launch. Visitors provide a name, email, and message; explain how their information will be used before submission.
- Deliver requests only in the profile owner's account, with an in-app notification; only the owner can read them. Owners can read requests, mark them read or unread, and reply from inside the platform.
- Show an on-screen confirmation and send an email confirmation to the visitor after submission. If a request cannot be saved, show an error and allow the visitor to retry without losing the message.
- Keep requests for one year from receipt, then remove them automatically, subject to applicable retention rules. Include spam and abuse protection, with the approach defined during technical design.

### Search and sharing

- Generate a search title and description from the profile and let customers edit them. Limit the title to 60 characters and description to 200 characters.
- Request search-engine indexing when a profile is published and removal from search results when it is unpublished. Search engines control whether and when these requests take effect; do not promise immediate indexing or removal.
- Provide a social-sharing preview with the profile title, description, and an image if available.

### Custom domains

- Let customers use an existing domain or purchase one through the website. Offer guided connection instructions with verification and free assisted setup.
- A domain purchased through the platform is owned by the platform. Customers may request a transfer to themselves, subject to provider rules and outstanding charges.
- The abouts.me address remains available while a custom domain is being set up.
- Domain purchase and renewal charges are separate from profile subscriptions. Do not renew a domain if its renewal is unpaid; provider expiry rules apply.
- Before purchase, show domain availability, registration price, renewal price, and applicable taxes. The domain registration provider remains undecided.
- Domain renewal is managed and charged independently from the profile subscription. Customers can choose manual or automatic renewal, subject to provider and legal requirements, and receive reminders 30, 7, and 1 day before domain expiry. If a custom domain expires while the profile subscription is active, the abouts.me address remains available.
- Customers can track transfer requests in their account. Set an initial platform transfer fee of INR 100, changeable by authorized administrators; the customer also pays any provider transfer charges. Settle outstanding domain-related charges before transfer, subject to provider and legal rules.

### Tiers and payments

- Offer three chargeable tiers, with these initial draft prices and capabilities per profile:

  | Feature | Economy | Premium | Ultra Premium |
  | --- | --- | --- | --- |
  | Annual profile price | INR 999 | INR 2,499 | INR 4,999 |
  | Templates | 5 basic | 15, including Economy | All templates |
  | Profile sections | Up to 5 | Up to 10 | Up to 20 |
  | Photos | Up to 10 | Up to 30 | Up to 100 |
  | Videos (embedded and uploaded combined) | None | Up to 3 | Up to 10 |
  | Fonts and colors | Preset choices | More choices | Full available customization |
  | Live mobile preview and abouts.me address | Yes | Yes | Yes |
  | Custom-domain connection (later phase) | Yes | Yes | Yes |

  These limits are the initial discussion proposal and may be refined; they are not implemented features.
- Store tier prices in the database so they can be changed. Renewal prices follow the notice rule below; advance extensions use the price at payment time.
- Charge annually for the abouts.me profile. Domain purchase and renewal charges are separate; an external service is planned to provide domain details later.
- Support one coupon per payment for new profile subscriptions, renewals, and tier changes. Coupons may be percentage or fixed-amount discounts and apply only to profile charges, not domain, processing, or agent fees.
- Authorized staff can set coupon expiry dates, usage limits, and eligibility for all customers or selected customers. A coupon applies only to the payment where it is entered, not automatically to later renewals.
- If a fixed discount exceeds the eligible charge, reduce that charge to zero without giving cash or credit for the remainder. If a coupon makes the profile charge zero and no other fees apply, allow publication without a payment transaction.
- A free first year expires after one year. Send a zero-cost confirmation by email and show it in the account.
- For a free first year, customers choosing manual renewal can activate without automatic-renewal authorization. Customers choosing automatic renewal must clearly authorize the future terms and complete authorization before activation. Verify provider requirements for any separate authorization or verification step.
- Plan to use Razorpay and handle payment and sensitive information securely. Verify the merchant account's country, currency, payment-method, authorization, and other capabilities before relying on them.
- Aim for a worldwide launch with charges initially in INR. Applicable taxes are additional to listed prices; show the total including taxes before payment confirmation. If payment is unavailable in a customer's country, explain this and keep their draft.
- Support UPI, debit and credit cards, and net banking. Provide payment receipts by email and in the customer's account, showing profile, billing period, price, discount, tax, total, and transaction reference. Business customers can request invoices with business details; a qualified tax or legal specialist must confirm applicable requirements.
- Lock the displayed checkout price for 15 minutes before payment starts. If the lock expires first, show the current price and ask the customer to confirm again. A started payment continues at the already-confirmed amount.
- Give each payment attempt a unique transaction ID and track its gateway status. While a payment for a profile is in progress, do not start a second payment for that profile. Show the pending status and check the gateway until a final result is confirmed; unresolved payments go to support for investigation.
- After a confirmed failure, let the customer retry with a new transaction ID. Do not publish a profile until payment is confirmed, subject to eligible coupons.
- Investigate duplicate successful charges through support; do not automatically treat an accidental duplicate as an additional subscription year.
- The proposed policy is no refunds for profile subscriptions or unused advance years; domain refunds follow the domain provider's rules. Verify applicable legal and payment-provider requirements before implementation.

### Tier changes

- Allow upgrades and downgrades after publication. Charge a processing fee of INR 100 per change.
- Calculate unused subscription value monthly from the amount actually paid, treating any started month as fully used. Round monetary calculations to the nearest rupee.
- For an upgrade, credit unused value against the new tier's annual price, add the processing fee and any applicable agent fee, and start a new one-year term on the upgrade date.
- For a downgrade, deduct the processing fee and any applicable agent fee from unused value, then convert the remainder into time on the lower tier. Do not issue a cash refund. If the unused value cannot cover the fees, ask the customer to pay the difference.
- Convert remaining downgrade credit using the current lower-tier monthly price, including partial months as days based on the applicable calendar month; round a fraction of a day up. If no time remains after fees, ask the customer to pay for a new lower-tier term. Define worked examples across different calendar months before implementation.
- When an agent assists with a tier change, charge the full one-time agent fee for the target tier, not just the difference between tier fees. For a downgrade, deduct that fee from the unused value.
- Only the current term contributes credit during a tier change; use the actual amount paid after discounts. A free term has zero credit, so an upgrade from it costs the full new annual tier price plus applicable fees.
- Additional prepaid years remain on their original tier after the new term. Do not send advance notification of this scheduled tier change.
- If a future prepaid tier has lower limits and the profile exceeds them, keep the higher tier and request payment of the difference. If the difference is unpaid, unpublish until the customer pays or resolves the excess. Charge automatically only with appropriate customer authorization.
- Apply the prepaid lower-tier amount paid against the current higher-tier annual price and add the INR 100 processing fee. If the prepaid amount exceeds the higher-tier price, deduct the fee before converting any remaining excess into additional time using the current higher-tier price.
- Start the resulting higher-tier term when the customer pays the difference, or when they confirm the change if the prepaid amount covers both the price and the fee. Define exact excess-time conversion and rounding before implementation.
- Details such as the applicable month for partial-day conversion, monetary rounding ties, and changes after previous tier changes require further definition.

### Renewal and expiry

- Let customers choose manual or automatic renewal. The owner proposes automatic renewal as the preselected default; verify applicable consent, disclosure, and payment-provider requirements before implementation.
- Let customers turn automatic renewal off in their account without ending the current paid term, and turn it back on with the required payment authorization. Show the tier, expiry date, renewal setting, and payment history in the account.
- After a payment has reached a final result, customers may intentionally pay for an additional year. The additional year begins after the current subscription expiry and uses the tier price at the time of payment.
- Send reminders by email and SMS 30 days, 7 days, and 1 day before expiry. The owner does not want prices in the reminders; separately verify what price disclosures and authorization are required before renewal charges, especially when prices change.
- Send a separate notice at least 30 days before a price change affects renewal. If that notice cannot be given in time, use the previous price for that renewal and apply the new price to a later renewal.
- Notify customers when an automatic renewal fails and allow a manual retry. On expiry without renewal, unpublish the profile, except when a renewal is pending at expiry: keep the last published version visible, without editing or republishing, for up to seven days.
- If that pending renewal fails during the grace period, unpublish immediately; if it succeeds during the grace period, resume normal editing. If it remains pending for seven days, unpublish. Retain content for one year starting when the profile is unpublished, then flag it for administrator review rather than automatically deleting it.
- If a pending renewal succeeds after the grace period, notify the customer and, where appropriate, restore the subscription starting on payment confirmation and republish the last published version. Do not automatically republish over a suspension, approved deletion, or voluntary unpublishing.

### Account security and privacy

- Require an additional verification factor for customer sign-in. Design it as a suitable independent factor for each sign-in method, including mobile OTP.
- Use an authenticator app as the additional factor, set up during account setup. Verify both email and mobile before profile publication.
- Allow account recovery using a verified email address or mobile number, without bypassing the additional factor. If a customer loses their authenticator, use a support identity-check process. Administrators use a controlled recovery process with identity verification.
- Require sign-in verification and verification of the new contact detail when changing a registered email or mobile number. Restrict sign-in for 30 minutes after five failed attempts within 15 minutes and notify the customer.
- Allow customers to link multiple verified sign-in methods to one account; each verified email address and mobile number belongs to only one account. Automatically link Google on a matching email only if Google confirms the email is verified, the existing account's email is verified, and the customer completes the required additional factor. Otherwise, block linking until verification or support assistance.
- Send important account-security alerts, such as password changes, new sign-ins, and successful account recovery or authenticator reset, by email.
- Keep signup details private unless the customer chooses to publish them.
- Allow customers to request account and profile deletion, subject to review of legal and payment-record obligations. For an active subscription, explain the impact and require customer confirmation before processing.
- Show a privacy notice explaining required data use before signup. The owner's preferences are no customer data-export feature, no separate marketing-permission choice, and no marketing opt-out; these are subject to legal review and must not override applicable rights or obligations.
- Allow under-13 profiles through a guardian's account, managed by the guardian. Users aged 13-17 may create an account and accept platform policies where permitted, with verified guardian authorization where legally required. Determine applicable market-specific age rules and safeguards with a qualified privacy specialist before launch.
- The privacy specialist must review international data transfers, younger-user safeguards, data access and export rights, marketing consent and opt-out, and other applicable legal obligations. Unresolved legal or privacy blockers prevent public launch.
- Limit repeated sign-in, OTP, and ticket-submission attempts; define thresholds during technical design. Validate file types and sizes and scan uploaded profile and support files for malicious content. Allow audited temporary account restrictions for confirmed misuse, with a review process.

### Content and reporting

- Customers must agree not to publish illegal content, impersonation, or content they lack permission to use.
- Customers or existing rights holders retain ownership of submitted content. Customers grant permission to host and display it for the service and are responsible for having the right to publish it.
- Visitors can report a profile using a report button or by contacting support. Reports require a reason, details, and contact information; initial categories are illegal content, impersonation, rights infringement, and other. Acknowledge reports by email and keep reporter contact information private from the profile owner.
- A report does not automatically unpublish a profile; an authorized reviewer decides after review. Customers request suspension review through a support ticket.
- Administrators can review reports and temporarily unpublish profiles when necessary. Notify affected customers with a reason where appropriate, and let them request review through support.

### Customer support

- Provide a ticketing system accessible to anyone, including people without accounts. Tickets may be created with or without a linked profile; each has an ID, category, and status.
- Customers can track tickets and receive updates in their account and by email. People without accounts provide an email address and receive updates by email.
- Initial statuses are Open, In progress, Waiting for customer, Resolved, and Closed. A customer or authorized support team member can close a ticket; customers can reopen resolved tickets.
- Visitors without accounts close or reopen tickets using a page that accepts the ticket ID and an email OTP without displaying ticket details. They otherwise receive updates by email only.
- Requesters and support can set ticket priority, and support can change it.
- Allow up to five JPEG, PNG, or PDF attachments per ticket, each up to 5 MB. Warn users not to submit passwords or payment-card details.
- Human support operates Monday through Friday, 9 AM to 6 PM India time, excluding Indian national public holidays. The initial response target is two business days for all priorities.
- Provide a feedback form accessible to anyone, requiring identity and contact details. Support staff or administrators can view submissions; no follow-up is planned.

### Support operations and transaction investigation: provisional recommendations

These are proposed defaults for the support-ticket system and its administration, not implemented features or approved additions to the first-release scope. Confirm feasibility, cost, and release boundaries before committing.

- Provide authorized support staff with a searchable ticket queue showing ticket ID, category, priority, status, assigned staff member, creation time, last update, and response-target status. Allow assignment, internal notes, customer-visible replies, status changes, and filters. Keep internal notes separate from customer-visible messages.
- Allow customers to submit a simple guided request with a category, description, optional profile or transaction reference, and permitted attachments. Offer existing profile and transaction choices when signed in; require only information needed for the issue. Show the ticket ID and next steps after submission. Do not ask for passwords, OTPs, card details, or bank credentials.
- Let support search by ticket ID, profile ID, internal transaction ID, gateway reference, or verified customer contact information. Link relevant tickets to the correct account, profile, and payment attempt after checking the match; show a clear message when no match is found. Access to account data requires authorized staff access and must not expose ticket details to an unauthenticated requester.
- Provide an investigation screen with a chronological timeline of ticket activity and linked payment attempts: internal and gateway references, amount and currency, timestamps, current and previous statuses, sanitized failure reason, last gateway check, and related subscription or publication outcome. Clearly distinguish payment status from subscription activation and profile publication status; show when a status is unknown or awaiting confirmation.
- Give each payment attempt its existing unique transaction ID and correlate it with the associated ticket, profile, subscription, gateway reference, and relevant system events. Show the attempt history, including retries, without treating a free coupon activation as a payment transaction. Record zero-cost activation separately with an identifiable reference.
- Store an append-only, access-controlled audit history of significant transaction and support actions, including actor or system source, time, action, relevant identifiers, outcome, and reason where applicable. Keep the financial record and audit history separate from operational diagnostic logs; corrections must create traceable entries rather than silently overwrite history. Final storage design and legally required retention need technical and specialist review.
- Use structured diagnostic logs with timestamps, service, event, severity, correlation and transaction references, and a safe error category. Do not log passwords, OTPs, tokens, full card or bank details, unnecessary personal data, or full request bodies. Restrict log access, encrypt data in transit and at rest, and define retention and access reviews with the technical and privacy teams.
- Let support refresh the status of an unresolved payment through a provider-supported check. If the result is pending, unknown, or cannot be verified, keep it under investigation and do not initiate another payment for that profile. Escalate mismatches or duplicate successful charges for authorized review; do not grant an extra subscription year automatically.
- Permit an authorized operator to retry a failed internal processing step only after checking its eligibility and current state. Preserve the original record, record each retry and its outcome, prevent duplicate effects, and show success, failure, or pending status. A retry of internal processing must not create another charge or override suspension, deletion, voluntary unpublishing, or renewal rules.
- After a payment failure is confirmed, a customer may initiate a new payment attempt with a new transaction ID as already specified. Support must not charge a customer, alter an amount, fabricate a payment success, or manually replay arbitrary requests. Financial adjustments and exceptional actions require a separately authorized process, recorded reason, and applicable customer authorization and legal/provider checks.
- Offer guided, validated forms for permitted support actions with relevant IDs prefilled, a clear explanation of effects, confirmation before consequential actions, and a visible result or error. Escalate unsupported or unsafe cases to a suitably authorized technical or financial operator rather than allowing unrestricted database or API access.
- Initial operational acceptance scenarios should cover finding a ticket and its linked payment, showing a pending or mismatched gateway result, safely retrying an eligible failed processing step without a duplicate charge or publication, showing an unsuccessful retry, and recording who performed the action. Validate access restrictions and sensitive-data masking.

### Administrator dashboard

- Restrict dashboard access to authorized team members with role-based permissions and an additional sign-in verification step.
- Use an initial role split: Owner manages administrators and pricing; Support handles customer and payment investigations; Content Reviewer handles reports and suspensions. Limit support access to customer information needed for its work.
- Allow authorized administrators to change tier prices immediately or schedule changes, and allow the Owner and other specifically authorized staff to manage coupons.
- Record important administrator actions in an audit history, including who changed what and when.

### Administrator access and platform analytics: provisional recommendations

- Use separate staff accounts, least-privilege permissions, and server-side authorization for every page, search, data field, and action. Hide unavailable controls but do not rely on hiding them for security. The Owner grants and revokes staff access and reviews it regularly; record role and permission changes and promptly revoke access when no longer needed.
- Start with the existing roles rather than assuming every administrator can access everything:

  | Role | Proposed access | Restrictions |
  | --- | --- | --- |
  | Owner | Manage staff access and pricing; view platform-level operational summaries and audit history. | Sensitive customer data and financial actions still require specific authorization and a legitimate purpose. |
  | Support | Open and manage assigned or permitted tickets; search linked accounts, profiles, and payment statuses; perform explicitly permitted status checks and safe internal retries. | No staff-role or pricing changes, arbitrary payment charges, unrestricted logs, or automatic access to private profile contact messages. |
  | Content Reviewer | Review reports and relevant profile content; apply authorized temporary suspensions and record reasons. | No payment operations, pricing, staff management, or unrelated private customer information. |

- Grant coupon management, financial review, technical operations, and aggregate analytics only to the Owner or specifically authorized staff as appropriate; specify each permission rather than making it automatic for Support or Content Reviewer. Separate read access from retry, suspension, pricing, and access-management actions. Assign multiple permissions to one person only when justified and audited.
- Keep profile contact requests and visitor messages accessible only to the profile owner, as already specified. An investigation should use customer-provided information and metadata rather than granting staff automatic access to message content.
- For launch planning, recommend a basic platform-operations dashboard for authorized staff: signups, published profiles, active paid subscriptions, renewals, payment attempts by status, unresolved payment investigations, open tickets, and response-target performance. Define time ranges and metric definitions, distinguish attempts from unique customers or profiles, and restrict financial totals to authorized viewers.
- This is platform-level administration, not the later profile-owner visitor-view and contact-click analytics feature. Advanced dashboards, exports, custom reports, and later-phase domain or agent metrics are not assumed to be in the first release. Define reporting privacy, retention, cost, access, and any small-group safeguards before implementation.
- Record access to sensitive investigation records and privileged actions, including who accessed or acted, when, the relevant record, outcome, and purpose where appropriate. Protect audit records from ordinary staff alteration and regularly review access and unusual activity.

### Operations and service quality

- Host customer data in India; the hosting provider is undecided. Review international transfers and applicable data-location requirements before launch.
- Back up customer and profile data at least daily, retain backups for 14 days, and test restoration monthly. Deleted active data may remain in existing backups until expiry but must not be restored as active data.
- Target service restoration within 48 hours after a major failure. Target 99% monthly availability separately for each monitored public-profile and customer-platform journey, measured as successful scheduled checks divided by total scheduled checks. Planned maintenance and customer-impacting provider outages count against the target.
- Run checks every five minutes for public profile access and key customer actions, including payment availability. Alert operations after two consecutive failures and make monthly results available to authorized staff. Use a provider-supported, non-billable live payment check if available; otherwise report the coverage gap. Validate the safe production-check design before implementation.
- Aim for WCAG 2.2 AA in the builder and public profiles, using automated checks and manual keyboard and screen-reader testing. Unresolved critical accessibility barriers block launch. Design for slower mobile connections.
- Let customers provide image alternative text. It is optional; warn when it is missing but allow publication. Review this known gap against the accessibility target before launch, since meaningful images generally need an accessible text alternative.
- Target public-profile Largest Contentful Paint within 3 seconds on slow 4G for at least 75% of measured visits. Use controlled tests and actual visitor measurements where available; define the test setup, real-visitor segmentation, and privacy safeguards before verification.
- Let profile owners see their own performance measurements; broader profile-view and contact-click analytics remains a later feature. Show a clear service-unavailable message during a known outage when possible.
- An authorized incident-response team manages confirmed security incidents and records response actions for authorized review. Notify affected customers by email and account notification when their data is affected, targeting within 48 hours of confirmation where practical and lawful. A privacy or legal specialist determines authority-notification obligations; applicable legal requirements take precedence.

### Profile analytics and visitor comments: later phase

- Provide profile owners with profile-view and contact-link-click counts. Visitors may view profiles anonymously; ordinary visits do not identify the visitor.
- Allow visitors to leave a comment with a name and optional email address. Only the profile owner can see the visitor's email; never display it publicly.
- Let profile owners choose whether comments are public or private. Public comments appear immediately without prior owner approval.
- Explain how visitor details will be used before comment submission. Whether explicit permission is required before sharing visitor identity remains undecided and requires privacy and legal review.

### Profile agents: later phase

- Allow people to register as profile agents and create profiles on behalf of customers across subject types.
- The customer must already have an account and authorize the agent. The customer owns the resulting profile.
- Customers and administrators can manage agent access; customers can authorize agents of their choice. An agent can also remove their own access.
- Authorized agents can edit profile content and design and publish changes without separate approval each time. Changing tiers, authorizing another agent, or performing payment and billing actions requires separate customer permission.
- Customers may grant continuing permission for financial actions. Agents must never see full customer card or bank credentials; notify customers when an agent performs an authorized billing action.
- Customer-scheduled agent access removal takes effect after a fixed 24-hour waiting period; administrators may revoke immediately during a security incident. Notify the agent when removal is scheduled or access is revoked, and audit permission changes. Renewal-commission eligibility ends when access is actually removed.
- When an agent creates a profile, the customer pays a one-time creation fee to the agent: initially INR 200 for Economy, INR 300 for Premium, or INR 500 for Ultra Premium, per profile. The agent can choose direct cash from the customer or collection and payout through the platform; show the customer the fee and method before agreement.
- Both the customer and agent confirm a direct cash fee. Record it separately in the agent's earnings history; if they disagree, leave it unconfirmed and send the disagreement to support.
- Set an initial commission of 10% of the profile charge actually paid after discounts, excluding taxes and other fees, on the initial subscription and each paid renewal. A zero-cost profile charge earns no commission. Record commission as earned only after confirmed payment.
- The creating agent earns the initial commission only if still authorized when payment is confirmed. For renewals, the customer selects one authorized agent and may change that selection before payment; no agent earns commission if none is selected. Removing an agent's editing access stops their renewal commission.
- Authorized administrators can change commission rates. Apply the rate in effect when an eligible payment is made; changes do not alter previously earned commission. Round commission to the nearest rupee, rounding a half-rupee up.
- Process platform payouts monthly on the first day when the unpaid platform-held balance reaches INR 500; if that day is a bank holiday, process on the next banking business day. The balance can combine platform-collected creation fees and commission; carry smaller balances forward. Direct cash fees do not count toward this threshold and must not be paid again.
- Payout statements show creation fees, commissions, adjustments, total paid, and remaining balance.
- If a payout fails, retain the unpaid balance and notify the agent for retry or correction. Agents provide payout details through a secure account and can see payout details and receive confirmation by email.
- Send commission related to a reversed or charged-back payment to support or finance for review. A qualified tax or legal specialist must confirm agent tax, withholding, and payout obligations.
- Collect necessary account information, such as contact details. Exact payout fields and secure handling are to be determined.

Detailed acceptance criteria and release boundaries still need to be agreed.

## Recommendations and assumptions

These are provisional recommendations, not approved requirements. They are subject to the owner's recorded decisions and any necessary specialist review.

- **Contact replies:** Deliver an owner's in-platform reply to the visitor by email, subject to privacy review and clear disclosure.
- **Reports:** Aim to review reports within two business days and notify affected customers where appropriate.
- **Pricing and financial history:** Audit scheduled price changes and retain a transaction history with worked examples to prevent tier-change credits being counted twice.
- **Domains:** Select a provider later by comparing pricing, transfers, and integration support.
- **Later video features:** Consider MP4 uploads and supported video-service links, such as YouTube or Vimeo, after compatibility and privacy review.
- **Agent payouts:** Verify payout details securely and investigate failed payouts and chargebacks before adjustments.
- **Privacy and payments:** Have qualified specialists verify global requirements, including children's data, marketing, refunds, taxes, and automatic renewal.
- **Accessibility:** Test against WCAG 2.2 AA and review the known risk of allowing images without alternative text.
- **Hosting and budget:** Compare provider and staffing costs against the INR 10,000 monthly all-inclusive budget before committing.
- **Launch feasibility:** Prepare an itemized monthly estimate for staffing, India-region hosting, backups, monitoring, payment fees, email, SMS, and support. Treat the budget as a flexible target; bring any over-budget estimate and scope trade-offs to the owner rather than changing the agreed scope or prices.
- **Payment-provider validation:** Verify Razorpay merchant eligibility, international customer coverage, INR payments, recurring-payment authorization, taxes, and safe production monitoring. Treat unsupported markets or unresolved provider capabilities as launch risks, not confirmed functionality.
- **Legal and privacy gate:** Obtain qualified review of data collection, younger-user safeguards, data access, marketing, cross-border transfers, retention, refund policy, and renewal disclosures. Do not treat owner preferences as proof of compliance.
- **Accessibility gate:** Include the optional image-description warning in manual and automated accessibility review. Resolve any critical barriers before launch rather than assuming a warning meets WCAG 2.2 AA.
- **Acceptance criteria:** Define testable launch scenarios for signup and verification, creating and saving a draft, previewing, paying or applying a free coupon, publication, contact requests, renewal and pending-payment grace, and support tickets. Keep legal, payment, accessibility, and data-loss blockers visible in the release review.
- **Delivery sequencing:** Validate budget and external dependencies first; then refine the first-release design and acceptance criteria, implement and test the agreed scope, and seek joint owner and technical approval. Set dated milestones after internal-team capacity and estimates are known.
- **Later phases:** Defer provider selection for domains, expanded tiers, advance-paid years, analytics, and agent implementation as already agreed; preserve their unresolved calculations and permissions for subsequent refinement.

## Decisions

- The platform is intended for all kinds of profiles.
- Customers create profiles themselves without coding, using templates and a live preview.
- Customers can create and preview profiles before paying to publish, and an account can own multiple separately subscribed profiles.
- The first release is Economy-only, in English, with five general-purpose and category-specific templates; domain features, other tiers, and advance-paid years come later.
- On 18 December 2026 the owner defined the interim 50% target as 20 of the 40 Release 1 requirement groups fully implemented and verified. Groups count equally for this measure; it is not a percentage of effort, time, or launch readiness. Rebaseline with the owner if the group scope changes.
- The target launch date is 31 January 2027, subject to joint business and technical approval and resolution of critical launch blockers.
- The internal team will build and operate the platform, with a flexible INR 10,000 monthly all-inclusive budget target. The owner will arrange the required legal and privacy specialist review.
- The intended market is worldwide, with INR pricing plus applicable taxes and Razorpay as the planned gateway, subject to provider and legal verification.
- Customers can organize profile sections within tier limits; category-specific required fields are configurable by authorized administrators.
- Customer sign-in requires an additional verification factor, and signup details are private unless the customer chooses to publish them.
- On 18 December 2026 the owner chose Django-managed accounts with authenticator MFA; email/SMS and Google integrations, provider capabilities and legal review remain to be verified.
- On 21 December 2026 the owner specified a modular monolith with lightweight domain-driven design, clean and hexagonal boundaries, supported by practical API contracts, security, observability, resilience, portability and simplicity. Apply these incrementally without assuming the current code already satisfies them; see the [architecture principles](release-1-architecture.md#architecture-principles).
- The owner chose single-use email-verification links valid for five minutes, invalidating the previous link on resend. Email matching is case-insensitive and supports international addresses; provider delivery capabilities remain to be verified.
- Customers control publication of their draft edits and may voluntarily unpublish while their subscription continues.
- The platform owns domains purchased through it, and customers may request transfer subject to provider rules and outstanding charges.
- Administrators may temporarily unpublish reported profiles; customers can request review.
- Authorized administrators use role-based dashboard access with additional sign-in verification and an audit history.
- Support operates Monday through Friday, 9 AM to 6 PM India time, with an initial response target of two business days, excluding public holidays.
- Profile-owner visitor and contact-click analytics and comments are planned for later; visitors may browse anonymously and can voluntarily identify themselves by commenting. Platform-level operational metrics are addressed separately.
- The three planned tiers are Economy, Premium, and Ultra Premium, with initial annual profile prices of INR 999, INR 2,499, and INR 4,999. Prices are database-backed and changeable; renewal price changes require the notice rule above. Domain charges are separate.
- Customers may pay in advance for an additional year at the price in effect when they pay; the year starts after the existing subscription term.
- Tier changes use current-term credit only; prepaid future years remain on their original tier, subject to the higher-tier content-limit rules above.
- Coupons cover eligible profile charges only and apply to one payment.
- Customers can change tiers, subject to the tier-change billing and content-limit rules above.
- Expired profiles are unpublished, subject to the pending-payment grace period, then retained for one year from unpublication and flagged for administrator review.
- Customers own their profiles. Agent-assisted creation and commissions are planned for a later phase.
- An agent-created profile requires an existing customer account and customer authorization. Agents can relinquish their own access.
- The customer pays the agent a one-time creation fee per profile, in addition to the annual profile price. The initial agent commission is 10% of eligible paid profile charges, subject to the attribution and payout rules above.

## Progress and next steps

- Existing implementation: see Current project above.
- The former doctor sample was removed; the repository observations above do not establish that the proposed platform features are complete.
- The intended direction is a self-service profile platform, followed by agent-assisted creation and commissions.
- Next step: prepare a first-release feasibility estimate and verify external dependencies, then refine acceptance criteria and delivery milestones. Escalate material budget, scope, pricing, or approval decisions to the owner.

## Open questions

- Are the proposed tier features and limits appropriate, and how should scheduled price changes be administered?
- What other proposed features are required in the first release beyond the boundaries already agreed?
- Which provider supports domain purchase, connection, renewal, and transfer, and how are domains priced?
- What are the detailed content policy, report-review timelines, and suspension procedures?
- What required fields apply to additional profile categories, and which video formats and services are supported?
- What consent, price disclosures, tax, invoice, and refund obligations apply under relevant law and payment-provider rules?
- How is the difference calculated when a customer keeps a higher tier instead of moving to a prepaid tier, and what happens to the prepaid entitlement? How do advance-paid years interact with automatic renewal and commission calculations?
- Which calendar month applies when converting fractional downgrade credit to days, how are monetary rounding ties handled, and how is credit calculated after prior tier changes?
- How is excess prepaid value converted into higher-tier time, including rounding? Review contact-request retention and the optional-image-alternative-text approach against applicable privacy and accessibility requirements before launch.
- What consent, privacy, and moderation safeguards apply to later analytics and visitor comments?
- What detailed agent financial-permission controls, payout verification, failed-payout procedures, chargeback outcomes, and tax or withholding rules apply?
- What business-improvement information and payout details should be collected, and how will all personal information be protected? Legal review must resolve data export, marketing, younger-user, and international-transfer requirements.
- Which proposed support investigation, safe reprocessing, staff permissions, audit retention, and platform analytics capabilities fit the launch budget and schedule? What provider-supported status checks and retry safeguards are available?
- Which hosting provider, safe live monitoring approach, slow-4G test configuration, incident-response details, and service-recovery procedures will support the proposed targets?
- Can the launch scope be delivered and operated within the flexible INR 10,000 all-inclusive monthly budget target, and what capacity is available on the internal team?
- What delivery milestones and separate published-profile target should guide the project?
