"""Search accuracy dataset: 10 realistic documents (all four source types) with planted facts, and questions whose answers are known.

Every question is paraphrased so it does not copy the document wording; each answer string must appear verbatim in the returned chunk.
"""

DOCUMENTS = [
    # ---------------------------------------------------------------- wiki (long, multi-chunk)
    {
        "source_type": "wiki",
        "source_document_id": "eval-wiki-expense-policy",
        "metadata": {"title": "Travel and Expense Reimbursement Policy", "author": "finance-ops@northwind.io",
                     "updated_at": "2026-07-01T09:00:00Z", "hierarchy": ["Finance", "Policies"], "tags": ["expenses", "travel"]},
        "content": """Purpose and scope

This policy explains which business expenses Northwind Labs reimburses, the limits that apply, and how employees submit claims. It applies to all full-time employees, contractors on a statement of work that explicitly includes travel, and interns. Expenses that fall outside this policy are reimbursed only with written approval from the Chief Financial Officer.

Booking travel

All flights, trains and hotels must be booked through the company travel portal, TripDesk, unless the portal cannot offer a fare within 10 percent of a public fare. Economy class is the default for all flights. Employees may book premium economy when the scheduled flight time of a single leg exceeds six hours. Business class is never reimbursed for internal meetings and requires VP approval for customer-facing trips longer than ten hours. Flights should be booked at least 14 days in advance whenever the trip is known that early; late bookings must include a one-line justification.

Hotels are capped at 220 US dollars per night for domestic travel and 300 US dollars per night for international travel, excluding taxes. In New York, San Francisco, London and Zurich the cap is raised to 350 US dollars per night. Employees who stay with friends or family instead of a hotel may claim a flat 40 US dollars per night to cover a thank-you gift or meal.

Meals and per diem

Instead of itemizing meals, travelling employees receive a per diem of 75 US dollars per full travel day and 40 US dollars on the departure and return days. The per diem covers breakfast, lunch, dinner, snacks and tips. Meals that are already provided by a conference or a customer must be deducted from the per diem at 15 dollars for breakfast, 20 dollars for lunch and 30 dollars for dinner. Alcohol is not reimbursable except at customer entertainment events approved in advance by a director.

Ground transport and mileage

Employees should use public transport or ride-share for short trips. Rental cars are allowed when they are cheaper than taxis for the trip or when the destination is not served by public transport; always decline the extra insurance, because the corporate card already covers it. Employees who drive their personal car for business are reimbursed at 0.67 US dollars per mile, which matches the current IRS standard mileage rate. Parking and tolls are reimbursed at cost. Commuting between home and the regular office is never reimbursable.

Submitting a claim

Expense claims are submitted in Ledgerly, the expense tool, no later than 30 days after the expense was incurred. Claims submitted after 60 days are rejected automatically and cannot be appealed. An itemized receipt is required for every expense above 25 US dollars; a photo taken with the Ledgerly mobile app is sufficient. Lost receipts can be replaced with a signed missing-receipt declaration at most twice per calendar year.

Approval limits

Every claim is approved by the employee's direct manager. Any single claim above 2,000 US dollars additionally requires approval from a vice president, and any claim above 10,000 US dollars requires CFO approval. Managers may not approve claims for expenses they personally incurred or benefited from, such as a team dinner they attended; those claims route to the manager's own manager.

Payment

Approved claims are paid with the next payroll run if they are approved before the 20th of the month. Claims approved after the 20th are paid in the following cycle. Reimbursements are paid in the employee's local payroll currency using the exchange rate on the date of the expense.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "eval-wiki-incident-runbook",
        "metadata": {"title": "Production Incident Response Runbook", "author": "sre-team@northwind.io",
                     "updated_at": "2026-08-12T14:30:00Z", "hierarchy": ["Engineering", "SRE", "Runbooks"], "tags": ["incident", "on-call"]},
        "content": """Severity levels

SEV1 means the product is down or customer data is at risk for all or most customers. SEV2 means a major feature is broken or degraded for a large share of customers, or there is a SEV1 risk that has not materialized yet. SEV3 means a minor feature is broken or a single customer is affected, with a workaround available. When in doubt, declare the higher severity; it is cheaper to downgrade an incident than to escalate one late.

Declaring an incident

Anyone in the company can declare an incident by typing /incident declare in Slack. The bot creates a dedicated channel named inc-YYYYMMDD-short-name, starts a Zoom bridge and pages the primary on-call engineer through PagerDuty. For SEV1 incidents the primary on-call must acknowledge the page within 5 minutes; if the page is not acknowledged, PagerDuty escalates automatically to the secondary on-call and then to the engineering manager on duty after another 10 minutes. SEV2 pages must be acknowledged within 15 minutes. SEV3 incidents do not page anyone outside business hours.

Roles

Every SEV1 and SEV2 incident has an Incident Commander. The commander coordinates the response, decides on mitigation, and does not debug or type commands themselves. By default the first responder is the commander until they explicitly hand the role over. A separate Communications Lead owns updates to customers and to internal stakeholders. For SEV1, the Communications Lead must post an update on the public status page at status.northwind.io within 15 minutes of declaration and then at least every 30 minutes until the incident is resolved, even if there is nothing new to say. A Scribe keeps a timeline of actions and decisions in the incident channel.

Mitigation first

The priority is always to stop customer impact, not to find the root cause. If the incident started within two hours of a deployment, roll back the deployment first and investigate afterwards. Feature flags should be turned off before code is reverted, because flag changes propagate in under a minute while a rollback takes about eight minutes. Do not run database migrations during an active SEV1 unless the Incident Commander explicitly approves it.

Customer data

If there is any indication that customer data was exposed, the Incident Commander must page the security on-call immediately and treat the incident as SEV1 regardless of how many customers are affected. Legal must be informed within 24 hours, because some contracts require customer notification within 72 hours of a confirmed breach.

Closing and postmortems

An incident is resolved when customer impact has ended and monitoring has been stable for 30 minutes. Every SEV1 and SEV2 requires a written blameless postmortem within 5 business days of resolution. The postmortem includes a timeline, the root cause, contributing factors, what went well, and action items with owners and due dates. Action items from SEV1 postmortems are tracked in the weekly reliability review until they are closed.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "eval-wiki-remote-work",
        "metadata": {"title": "Remote Work and Equipment Policy", "author": "people-team@northwind.io",
                     "updated_at": "2026-05-20T08:00:00Z", "hierarchy": ["People", "Policies"], "tags": ["remote", "equipment"]},
        "content": """Northwind Labs is a remote-first company. Employees may work from home or from any location in a country where Northwind has a legal entity, which today means the United States, Canada, the United Kingdom, Germany and India. Working from another country for more than 30 days in a calendar year requires approval from the People team because of tax and immigration rules.

Core hours. Everyone is expected to be available for meetings between 10:00 and 15:00 in their local time zone, Monday to Friday. Outside core hours employees organize their own schedule.

Home office stipend. New employees receive a one-time home office stipend of 600 US dollars (or the local equivalent) to buy a desk, chair, monitor or other equipment. The stipend is paid with the first payroll and does not need receipts. In addition, every employee receives 50 US dollars per month toward home internet costs.

Company laptops. Every employee gets a company laptop, which is refreshed every three years, or earlier if it fails and cannot be repaired. Engineers can choose between a MacBook Pro and a Linux ThinkPad. Laptops must have full-disk encryption enabled and must run the company device management agent; personal devices may never be used to access customer data.

Coworking. Employees who prefer not to work from home can expense a coworking space membership up to 250 US dollars per month.

Leaving the company. Company laptops and any monitors bought with a separate equipment budget must be returned within 14 days of the employee's last day. The People team sends a prepaid shipping box. Equipment bought with the home office stipend belongs to the employee and does not need to be returned.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "eval-wiki-data-retention",
        "metadata": {"title": "Data Retention Policy", "author": "security@northwind.io",
                     "updated_at": "2026-02-11T10:00:00Z", "hierarchy": ["Security", "Policies"], "tags": ["retention", "privacy", "gdpr"]},
        "content": """This policy defines how long Northwind Labs keeps each category of data and how data is deleted.

Application logs that may contain customer identifiers are retained for 90 days and then deleted automatically. Security audit logs, such as authentication events and administrator actions, are kept for 1 year because SOC 2 auditors sample them.

Database backups are taken every 6 hours and retained for 35 days. Backups are encrypted with keys managed in AWS KMS and stored in a separate AWS account that engineers cannot write to.

Financial records, including invoices, payment records and payroll data, are retained for 7 years to meet tax law requirements.

When a customer or end user submits a deletion request under GDPR or CCPA, their personal data must be deleted from production systems within 30 days. Because backups are immutable, deleted data can remain in backups until those backups expire, which takes at most 35 days; restored backups must re-apply the deletion log before being put back into service.

Customer content in closed accounts is deleted 60 days after the contract ends, unless the customer requests an export before then.
""",
    },
    # ---------------------------------------------------------------- email
    {
        "source_type": "email",
        "source_document_id": "eval-email-warehouse-migration",
        "metadata": {"subject": "Data warehouse migration: Redshift to Snowflake cutover plan", "from": "priya.raman@northwind.io",
                     "to": ["data-platform@northwind.io", "analytics@northwind.io"], "sent_at": "2026-10-05T16:12:00Z",
                     "thread_id": "dw-migration-2026"},
        "content": """Hi all,

Following last week's steering meeting, here is the final cutover plan for moving the analytics warehouse from Amazon Redshift to Snowflake. I am the owner of the migration; Tomas Lindqvist is my backup while I am out.

Timeline. The schema and data backfill finished on October 2 and the parallel run is in progress: every nightly dbt model now runs against both warehouses and we compare row counts and checksums each morning. The code freeze for the data warehouse repository starts on November 2. The production cutover is scheduled for Monday, November 9, starting at 06:00 UTC. We expect the cutover itself to take about four hours.

Rollback. Redshift stays fully operational and read-only for 72 hours after the cutover. If we find a blocking data-quality problem in that window we switch the dbt profiles and Looker connections back to Redshift. After the 72 hours the Redshift cluster is paused and it will be deleted on December 15.

What you need to do. Analysts who own Looker dashboards must re-point any dashboard that uses custom SQL to the new Snowflake connection before November 6; dashboards built only on LookML explores will be migrated automatically. Anyone with scheduled Python notebooks that query Redshift directly must switch to the snowflake-connector library; there is a migration guide in the data platform wiki.

Why we are doing this. Based on the last three months of usage, Snowflake will cost about 31 percent less than our current Redshift reserved instances, mainly because compute is suspended outside business hours. Query concurrency was also the top complaint in the last analytics survey.

Thanks,
Priya
""",
    },
    {
        "source_type": "email",
        "source_document_id": "eval-email-office-move",
        "metadata": {"subject": "We are moving: new San Francisco office at 455 Market Street", "from": "workplace@northwind.io",
                     "to": ["sf-office@northwind.io"], "sent_at": "2026-10-10T11:00:00Z"},
        "content": """Hello San Francisco team,

Our lease on Howard Street ends this year, and we are moving to a new office on the 12th floor of 455 Market Street. The move happens on Saturday, December 5. The Howard Street office closes at 17:00 on Friday, December 4, and the new office opens on Monday, December 7.

Packing. Movers will deliver crates on November 30. Please pack your personal items and label your crate with your name and the new desk zone shown in the floor plan. Company monitors and docking stations stay on the desks and are moved by IT.

Badges. Your current badge will not open the new building. New badges will be handed out at the reception desk on the 12th floor during the first week; bring a photo ID. Until you have a new badge, check in with the lobby security desk.

Desks. The new office uses hot desks. Book a desk up to two weeks ahead in the Robin app. Each team also has a neighborhood of reserved desks on the days it has team meetings.

Parking. Unfortunately the building does not offer parking validation, so the old parking reimbursement ends on December 4. The new office is two blocks from the Montgomery BART station, and Northwind will pay for a monthly Clipper commuter pass for anyone who asks the workplace team.

Questions go to the workplace channel.

Thanks,
The Workplace team
""",
    },
    # ---------------------------------------------------------------- messaging
    {
        "source_type": "messaging",
        "source_document_id": "eval-slack-payments-duplicate-charges",
        "metadata": {"channel": "#payments-eng", "author": "maria.chen", "posted_at": "2026-09-23T18:40:00Z",
                     "title": "Duplicate charges root cause", "thread_ts": "1758652800.000100"},
        "content": """maria.chen: Root cause for the duplicate card charges from Monday is confirmed. Our payment worker uses an idempotency key when it calls the card processor, but we stored those keys in Redis with a 1 hour TTL. On Monday the payment queue backed up for about 3 hours after the ledger database failover, so when the workers retried old jobs the keys had already expired and the processor treated every retry as a new charge.
daniel.okafor: How many customers were hit?
maria.chen: 412 customers were charged twice, 1,287 duplicate charges in total, about 58,000 US dollars. Support has the full list.
daniel.okafor: Refund status?
maria.chen: Every duplicate has been refunded as of 14:00 today. Refunds take 5 to 10 business days to show up on card statements, so support is sending an email to each affected customer explaining that.
priya.nair: What's the fix so this can't happen again?
maria.chen: Two changes. First, the idempotency key TTL goes from 1 hour to 48 hours, which is longer than any backlog we've ever had. Second, and more important, we now dedupe on the payment_intent id in Postgres with a unique constraint before calling the processor at all, so even if Redis loses the key we can't charge twice. Both are deployed behind the payments-strict-dedupe flag, which is at 100 percent since this morning.
daniel.okafor: Nice. Can we add an alert?
maria.chen: Added: we page if the payment queue age goes above 30 minutes. Postmortem doc is linked in the channel topic.
""",
    },
    {
        "source_type": "messaging",
        "source_document_id": "eval-slack-sre-handoff",
        "metadata": {"channel": "#sre-oncall", "author": "kenji.watanabe", "posted_at": "2026-10-12T08:05:00Z",
                     "title": "On-call handoff week 41"},
        "content": """kenji.watanabe: On-call handoff for week 41, over to @lena.fischer.
1) The session Redis cluster hit 92 percent memory on Thursday. I changed the eviction policy from noeviction to allkeys-lru so it can't start rejecting writes; a ticket is open to add two more shards next sprint.
2) The TLS certificate for api.northwind.io expires on October 30. Auto-renewal failed because the DNS challenge record was deleted during the DNS cleanup. I re-created the record; please confirm on Monday that cert-manager renewed it, otherwise renew manually.
3) The Kubernetes node pool upgrade to version 1.31 is postponed to week 43 because the ingress controller is not compatible yet.
4) Search latency alerts were noisy. I raised the p95 threshold from 300 ms to 450 ms for the weekend; revert it on Monday.
lena.fischer: Got it, thanks. Anything open from the incident on Wednesday?
kenji.watanabe: Postmortem is written, two action items still open, both owned by the platform team.
""",
    },
    # ---------------------------------------------------------------- ticketing
    {
        "source_type": "ticketing",
        "source_document_id": "eval-ticket-eu-invoices",
        "metadata": {"title": "EU customers cannot download invoice PDFs", "requester": "support-eu@northwind.io",
                     "created_at": "2026-09-30T07:15:00Z", "priority": "high", "status": "resolved", "tags": ["billing", "s3", "eu"]},
        "content": """Description: Since this morning, customers in the EU region get an Access Denied error when they click Download PDF on any invoice in the billing page. US customers are not affected. 38 tickets so far.

Investigation: Invoice PDFs are served through presigned S3 URLs. The infrastructure team applied a new bucket policy to the eu-west-1 invoices bucket yesterday evening as part of the encryption hardening project. The new policy denies any request that does not use the aws:kms server-side encryption key, and the presigned URLs generated by the billing service were signed without the KMS key header, so every download was denied.

Resolution: The billing service now signs presigned URLs with the KMS key id, released in billing-service version 7.14.2 at 13:20 UTC. The bucket policy was left in place. All affected customers were notified by the support team, and the 38 related tickets were closed.

Follow-up: Add an end-to-end synthetic check that downloads one invoice per region every 10 minutes.
""",
    },
    {
        "source_type": "ticketing",
        "source_document_id": "eval-ticket-vpn-macos",
        "metadata": {"title": "VPN disconnects every 10 minutes on macOS 15", "requester": "it-helpdesk@northwind.io",
                     "created_at": "2026-10-08T13:45:00Z", "priority": "normal", "status": "open", "tags": ["vpn", "macos", "it"]},
        "content": """Description: Several employees on macOS 15 report that the GlobalConnect VPN client drops the connection roughly every 10 minutes and reconnects after about 20 seconds. Windows and Linux users are not affected.

Analysis: The disconnects happen when macOS rotates the private Wi-Fi address. The VPN client version 4.1.x treats the new address as a network change and tears down the tunnel.

Workaround: In System Settings, open Wi-Fi, click Details on the current network, and turn off Limit IP address tracking and set Private Wi-Fi address to Off for the office and home networks. This stops the disconnects immediately.

Fix: The vendor has confirmed the bug and says it is fixed in GlobalConnect client version 4.2.1, expected on October 22. IT will push 4.2.1 to all Macs through device management within two days of its release. Keep this ticket open until the rollout is complete.
""",
    },
]

# (question, expected source_document_id, answer strings that must ALL appear in the returned chunk, optional filters)
QUESTIONS = [
    # expense policy (long doc: facts spread over chunks)
    ("What is the maximum nightly hotel rate I can expense for a trip abroad?", "eval-wiki-expense-policy", ["300 US dollars per night for international"], {}),
    ("When am I allowed to fly premium economy?", "eval-wiki-expense-policy", ["six hours"], {}),
    ("How much daily meal allowance do I get when travelling?", "eval-wiki-expense-policy", ["75 US dollars"], {}),
    ("What is the reimbursement rate for using my own car for work?", "eval-wiki-expense-policy", ["0.67 US dollars per mile"], {}),
    ("How long do I have to file an expense report before it is rejected?", "eval-wiki-expense-policy", ["30 days", "60 days"], {}),
    ("Who needs to sign off on an expense claim over 2000 dollars?", "eval-wiki-expense-policy", ["vice president"], {}),
    ("Do I need a receipt for a 15 dollar taxi ride?", "eval-wiki-expense-policy", ["above 25 US dollars"], {}),
    # incident runbook
    ("How quickly must on-call acknowledge a page for a SEV1?", "eval-wiki-incident-runbook", ["within 5 minutes"], {}),
    ("How often should the status page be updated during a major outage?", "eval-wiki-incident-runbook", ["every 30 minutes"], {}),
    ("What is the deadline for writing a postmortem after an incident?", "eval-wiki-incident-runbook", ["5 business days"], {}),
    ("Should we roll back a recent deploy or look for the root cause first?", "eval-wiki-incident-runbook", ["roll back the deployment first"], {}),
    ("What happens if customer data might have leaked during an incident?", "eval-wiki-incident-runbook", ["security on-call"], {}),
    # remote work
    ("What are the hours I need to be online for meetings?", "eval-wiki-remote-work", ["10:00 and 15:00"], {}),
    ("How much money do new hires get to set up their home office?", "eval-wiki-remote-work", ["600 US dollars"], {}),
    ("How often are employee laptops replaced?", "eval-wiki-remote-work", ["every three years"], {}),
    ("By when must I send back my laptop after I quit?", "eval-wiki-remote-work", ["within 14 days"], {}),
    # data retention
    ("How long are database backups kept?", "eval-wiki-data-retention", ["35 days"], {}),
    ("How long do we keep invoices and payroll records?", "eval-wiki-data-retention", ["7 years"], {}),
    ("How fast must we erase a user's personal data after a GDPR request?", "eval-wiki-data-retention", ["within 30 days"], {}),
    # warehouse migration email
    ("When is the Snowflake production cutover?", "eval-email-warehouse-migration", ["November 9"], {}),
    ("Who is in charge of the data warehouse migration?", "eval-email-warehouse-migration", ["Priya"], {}),
    ("How much cheaper is Snowflake than Redshift going to be?", "eval-email-warehouse-migration", ["31 percent"], {}),
    ("How long can we still switch back to Redshift after the cutover?", "eval-email-warehouse-migration", ["72 hours"], {}),
    # office move email
    ("What is the address of the new San Francisco office?", "eval-email-office-move", ["455 Market Street"], {}),
    ("Will the new building validate parking?", "eval-email-office-move", ["parking validation"], {}),
    ("How do I reserve a desk in the new office?", "eval-email-office-move", ["Robin app"], {}),
    # payments slack thread
    ("Why were customers charged twice for the same payment?", "eval-slack-payments-duplicate-charges", ["1 hour TTL"], {}),
    ("How many customers were affected by the double billing?", "eval-slack-payments-duplicate-charges", ["412 customers"], {}),
    ("What was done to prevent duplicate charges in the future?", "eval-slack-payments-duplicate-charges", ["48 hours", "payment_intent"], {}),
    # sre handoff
    ("When does the API TLS certificate expire?", "eval-slack-sre-handoff", ["October 30"], {}),
    ("Why was the Kubernetes upgrade delayed?", "eval-slack-sre-handoff", ["ingress controller"], {}),
    ("What did we change on Redis when it ran out of memory?", "eval-slack-sre-handoff", ["allkeys-lru"], {}),
    # tickets
    ("Why couldn't European customers download their invoices?", "eval-ticket-eu-invoices", ["bucket policy"], {}),
    ("Which billing service release fixed the invoice download issue?", "eval-ticket-eu-invoices", ["7.14.2"], {}),
    ("My VPN keeps dropping on my Mac, is there a workaround?", "eval-ticket-vpn-macos", ["Limit IP address tracking"], {}),
    ("Which VPN client version fixes the macOS disconnects?", "eval-ticket-vpn-macos", ["4.2.1"], {}),
    # filtered queries: correct answer must survive the filter
    ("refund timeline for duplicate charges", "eval-slack-payments-duplicate-charges", ["5 to 10 business days"], {"source_type": "messaging"}),
    ("how long is backup data retained", "eval-wiki-data-retention", ["35 days"], {"source_type": "wiki"}),
]

# Out-of-corpus: nothing correct exists. We want to see the scores, not a hit.
OUT_OF_CORPUS_QUESTIONS = [
    "What is the parental leave policy?",
    "How do I reset my Okta password?",
    "What is the stock option vesting schedule?",
]
