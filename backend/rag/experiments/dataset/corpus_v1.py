"""Experiment corpus v1: the 10 search-accuracy eval documents plus 19 documents that add what that set lacks.

Added coverage: markdown tables, multi-message email threads whose decisions change, an outdated copy of a current policy,
a correction email, near-identical release notes / runbooks / ticket ids (distractors), access-restricted documents
(metadata.acl), and one long multi-section handbook. On top, 415 frozen simulation records (distractors_v1.json) act as
off-topic enterprise noise; they hold no gold evidence. Payloads are DocumentSubmissionRequest-shaped. Frozen: change a
document only by bumping the version (corpus_v2.py), or old results stop being comparable.
"""
import json
from pathlib import Path

from tests.search_accuracy.dataset import DOCUMENTS as _EVAL_DOCUMENTS

VERSION = "v1"

_NEW_DOCUMENTS = [
    # ------------------------------------------------------------ long, multi-section (dilution / parent-context test)
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-eng-handbook",
        "metadata": {"title": "Northwind Engineering Handbook", "author": "eng-leads@northwind.io",
                     "updated_at": "2026-09-01T09:00:00Z", "hierarchy": ["Engineering"], "tags": ["handbook", "process"]},
        "content": """Code review

Every pull request needs at least one approval from a member of the owning team before it can be merged. Changes that touch the payments or authentication services need two approvals, one of them from a senior engineer. Reviewers are expected to give a first response within one business day. Pull requests that change more than 400 lines should be split into smaller ones unless the change is generated code or a pure file move.

Branching and merging

We use trunk-based development. Feature branches should live for less than three days; longer work goes behind a feature flag instead of a long-lived branch. Pull requests are squash-merged into main, and main is protected so that nobody can push to it directly. Commit messages follow the Conventional Commits format.

Continuous integration

The full CI pipeline must finish in under 15 minutes. A test that fails intermittently is labelled quarantine within 24 hours of being reported, which removes it from the blocking suite. A quarantined test must be fixed within 10 business days or deleted, and the owning team is paged in the weekly quality review for every quarantined test older than that.

Deployments

Production deploys are allowed Monday to Thursday between 09:00 and 16:00 UTC. On Fridays there are no deploys after 12:00 UTC. The yearly change freeze runs from December 18 to January 4, during which only fixes for SEV1 or SEV2 incidents may be deployed, with approval from the VP of Engineering. Every deploy starts as a canary on 5 percent of traffic for 30 minutes before it is promoted to all hosts.

Feature flags

Feature flags are managed in Flagsmith. Flag names follow the pattern team-feature, for example payments-new-refund-flow. A flag that has been at 100 percent for more than 90 days must be removed from the code, and the cleanup ticket is created automatically by the flag bot.

Testing

New code must reach at least 80 percent unit test line coverage. Integration tests run against ephemeral environments that are created for every pull request and destroyed when it is merged. A load test is required before any launch that is expected to more than double the traffic of a service.

Observability

Every service exposes a health endpoint at /healthz and Prometheus metrics at /metrics. Logs are written as JSON to standard output. Distributed traces are sampled at 10 percent by default and at 100 percent for requests that end in an error. Each service has a Grafana dashboard linked from its catalog entry.

Service ownership

Every service has an owning team recorded in the Backstage service catalog. Tier 1 services, the ones whose failure stops customers from working, must have an on-call rotation of at least six engineers so that nobody is on call more than one week in six.

Security practices

Secrets are stored in HashiCorp Vault and are never committed to a repository, not even in encrypted form. Dependencies are scanned by Snyk on every pull request. Critical vulnerabilities must be patched within 7 days and high-severity vulnerabilities within 30 days.

API design

Public APIs use JSON over REST and carry the major version in the URL path, as in /v1/orders. A breaking change requires a deprecation notice to customers at least six months before the old version is switched off. List endpoints use cursor-based pagination with a maximum page size of 200 items.

Database changes

Schema migrations must be backward compatible with the currently deployed code and follow the expand and contract pattern. A migration that is expected to lock a table for more than 5 seconds needs a review by the database reliability team. Large migrations run only on Tuesdays and Wednesdays, never on the day before a public holiday.

Documentation

Architecture decisions are recorded as ADRs in the docs/adr folder of the repository they affect. Every service has a README that explains how to run it locally. Runbooks are reviewed by the owning team every six months, and the review date is shown at the top of each runbook.

Onboarding for engineers

New engineers are expected to merge their first pull request in their first week. Each new engineer gets an onboarding buddy for the first 30 days. Production access is granted only after the security awareness training has been completed.
""",
    },
    # ------------------------------------------------------------ outdated copy of the current expense policy (conflict)
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-expense-policy-2025",
        "metadata": {"title": "Travel and Expense Reimbursement Policy", "author": "finance-ops@northwind.io",
                     "updated_at": "2025-01-15T09:00:00Z", "hierarchy": ["Finance", "Policies", "Archive"], "tags": ["expenses", "travel"]},
        "content": """Policy version 2025.1

This version of the policy applies to expenses incurred in the 2025 calendar year.

Hotels

Hotels are capped at 180 US dollars per night for domestic travel and 250 US dollars per night for international travel, excluding taxes. There are no city exceptions to these caps.

Meals and per diem

Travelling employees receive a per diem of 60 US dollars per full travel day and 30 US dollars on the departure and return days.

Mileage

Employees who drive their personal car for business are reimbursed at 0.58 US dollars per mile.

Submitting a claim

Expense claims must be submitted in Ledgerly within 45 days of the expense. An itemized receipt is required for every expense above 50 US dollars.

Approval limits

Every claim is approved by the employee's direct manager. Any single claim above 5,000 US dollars additionally requires approval from a vice president.
""",
    },
    # ------------------------------------------------------------ tables
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-pricing-plans",
        "metadata": {"title": "Plans and Pricing", "author": "product-ops@northwind.io",
                     "updated_at": "2026-08-01T09:00:00Z", "hierarchy": ["Product", "Commercial"], "tags": ["pricing", "plans", "sla"]},
        "content": """Plan comparison

| Plan | Monthly price per seat | Minimum seats | API requests per minute | Uptime SLA | Data retention |
|---|---|---|---|---|---|
| Starter | 12 USD | 1 | 60 | none | 30 days |
| Growth | 29 USD | 5 | 600 | 99.5% | 1 year |
| Business | 49 USD | 20 | 3,000 | 99.9% | 3 years |
| Enterprise | custom | 100 | 10,000 | 99.95% | custom |

Billing

Customers who pay annually instead of monthly get a 15 percent discount on the seat price. Seats can be added at any time and are charged pro rata for the rest of the billing period. Requests above the plan's API limit are rejected with HTTP 429; they are never billed as overage.

SLA credits

If monthly uptime falls below the plan's SLA, the customer receives a credit of 10 percent of that month's fee. If monthly uptime falls below 99.0 percent, the credit is 25 percent. Credits must be requested within 30 days of the end of the affected month.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-support-sla",
        "metadata": {"title": "Customer Support Response Targets", "author": "support-ops@northwind.io",
                     "updated_at": "2026-08-01T09:00:00Z", "hierarchy": ["Support"], "tags": ["support", "sla"]},
        "content": """First response targets

| Severity | Starter | Growth | Business | Enterprise |
|---|---|---|---|---|
| P1 | 24 hours | 8 hours | 1 hour | 15 minutes |
| P2 | 48 hours | 24 hours | 4 hours | 1 hour |
| P3 | 5 business days | 3 business days | 1 business day | 8 hours |

Support channels

Starter customers get email support only. Growth adds live chat during business hours. Business adds phone support. Enterprise customers have a dedicated technical account manager and 24/7 coverage for P1 and P2 tickets; every other plan is covered during business hours only.

Severity definitions

P1 means production is down or unusable for the customer. P2 means a core feature is degraded without a workaround. P3 covers questions, minor bugs and feature requests.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-oncall-rotation",
        "metadata": {"title": "SRE On-call Rotation Q4 2026", "author": "sre-team@northwind.io",
                     "updated_at": "2026-10-01T09:00:00Z", "hierarchy": ["Engineering", "SRE"], "tags": ["on-call", "rotation"]},
        "content": """Rotation

| Week | Dates | Primary | Secondary |
|---|---|---|---|
| 41 | Oct 12 - Oct 18 | lena.fischer | omar.haddad |
| 42 | Oct 19 - Oct 25 | omar.haddad | sara.kim |
| 43 | Oct 26 - Nov 1 | sara.kim | kenji.watanabe |
| 44 | Nov 2 - Nov 8 | kenji.watanabe | lena.fischer |
| 45 | Nov 9 - Nov 15 | lena.fischer | sara.kim |

Swaps and compensation

Shift swaps must be recorded in PagerDuty at least 48 hours before the shift starts. The primary on-call receives 300 US dollars per week and the secondary 150 US dollars per week, paid with the next payroll.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-api-rate-limits",
        "metadata": {"title": "Public API Rate Limits", "author": "api-platform@northwind.io",
                     "updated_at": "2026-07-15T09:00:00Z", "hierarchy": ["Engineering", "API"], "tags": ["api", "rate-limits"]},
        "content": """Endpoint limits

| Endpoint | Limit | Window | Burst |
|---|---|---|---|
| POST /v1/orders | 100 requests | 1 minute | 20 |
| GET /v1/orders | 1,000 requests | 1 minute | 200 |
| POST /v1/exports | 10 requests | 1 hour | 2 |
| POST /v1/auth/token | 30 requests | 5 minutes | 5 |

Handling 429 responses

When a limit is exceeded the API returns HTTP 429 with a Retry-After header that gives the wait time in seconds. Clients should retry with exponential backoff starting at 1 second and capped at 64 seconds. Limits are counted per API key, and the plan-wide limit from the pricing page applies in addition to these endpoint limits.
""",
    },
    # ------------------------------------------------------------ email threads whose decision changes (chronology)
    {
        "source_type": "email",
        "source_document_id": "exp-email-vendor-selection",
        "metadata": {"subject": "Logging vendor selection", "from": "omar.haddad@northwind.io",
                     "to": ["platform@northwind.io", "security@northwind.io"], "sent_at": "2026-10-14T15:30:00Z",
                     "thread_id": "logging-vendor-2026"},
        "content": """From: Omar Haddad, 2026-10-01

Team, after the bake-off I recommend Atlas Observability as our new logging vendor. Atlas came in at 182,000 US dollars per year for 4 TB of logs per day, the cheapest of the three finalists, and its query speed was the best in our tests.

From: Grace Liu, 2026-10-06

The security review of Atlas is done and it is not good news. Atlas cannot keep EU customer logs inside the EU region, which our data processing agreements require. Unless they fix this, Security cannot approve Atlas.

From: Omar Haddad, 2026-10-09

Atlas confirmed that EU data residency is not on their roadmap before mid 2027. Given that, I am withdrawing the Atlas recommendation. We will go with Beacon Logs instead, the runner-up, quoted at 204,000 US dollars per year. Beacon already runs an EU region in Frankfurt.

From: Hannah Weber, 2026-10-14

The contract with Beacon Logs is signed: a three-year term at 198,000 US dollars per year after negotiation, starting December 1. The migration from the old ELK cluster must be finished by February 28, after which the ELK cluster will be shut down.
""",
    },
    {
        "source_type": "email",
        "source_document_id": "exp-email-mobile-release",
        "metadata": {"subject": "Mobile app 4.2 release plan", "from": "ravi.menon@northwind.io",
                     "to": ["mobile@northwind.io", "support@northwind.io"], "sent_at": "2026-10-16T10:00:00Z",
                     "thread_id": "mobile-4-2"},
        "content": """From: Ravi Menon, 2026-09-28

The mobile app 4.2 release is scheduled for October 20. It includes offline mode for field technicians and the redesigned scheduling screen.

From: Ravi Menon, 2026-10-13

QA found a crash on Android 13 when offline mode syncs more than 500 work orders, tracked as MOB-2231. We are moving the 4.2 release to November 3 so the fix can go through a full regression cycle.

From: Julia Santos, 2026-10-16

Product decision: the redesigned scheduling screen is cut from 4.2 and moves to 4.3 in January, so that QA can focus on offline mode. The release date stays November 3.
""",
    },
    # ------------------------------------------------------------ revision by a later email
    {
        "source_type": "email",
        "source_document_id": "exp-email-holidays-2026",
        "metadata": {"subject": "2026 company holidays", "from": "people-team@northwind.io",
                     "to": ["all@northwind.io"], "sent_at": "2026-01-05T09:00:00Z"},
        "content": """Hello everyone,

Here are the US company holidays for 2026: New Year's Day on January 1, Memorial Day on May 25, Independence Day observed on July 3, Labor Day on September 7, and Thanksgiving on November 26 and 27. The winter break runs from December 24 to December 31.

Employees outside the US follow the holiday calendar of their local entity, published on the People portal.

The People team
""",
    },
    {
        "source_type": "email",
        "source_document_id": "exp-email-holidays-correction",
        "metadata": {"subject": "Correction: 2026 holiday calendar", "from": "people-team@northwind.io",
                     "to": ["all@northwind.io"], "sent_at": "2026-02-02T09:00:00Z"},
        "content": """Hello everyone,

A correction to the 2026 holiday email: the winter break starts on December 23, not December 24, and still ends on December 31. We are also adding Juneteenth on June 19 as a company holiday this year.

Sorry for the confusion,
The People team
""",
    },
    # ------------------------------------------------------------ rollout thread (chronology)
    {
        "source_type": "messaging",
        "source_document_id": "exp-slack-checkout-rollout",
        "metadata": {"channel": "#checkout-eng", "author": "anna.berg", "posted_at": "2026-10-07T09:00:00Z",
                     "title": "checkout-v2 rollout"},
        "content": """anna.berg: Starting the checkout-v2 rollout today at 5 percent of traffic.
anna.berg: Day 2 update: the error rate at 5 percent is 0.4 percent, the same as checkout-v1. Going to 25 percent.
marco.rossi: At 25 percent we see Apple Pay failing for Safari 16 users, about 1 in 200 payments. Pausing the rollout at 25 percent.
anna.berg: The fix for Apple Pay on Safari 16 is deployed in checkout-web 2.19.4. Resuming: 50 percent tomorrow, then 100 percent on Monday if errors stay under 0.5 percent.
anna.berg: checkout-v2 is now at 100 percent. The old checkout-v1 code will be deleted on November 15.
""",
    },
    # ------------------------------------------------------------ near-identical release notes (distractors, versions)
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-harbor-3-8-0",
        "metadata": {"title": "Harbor Gateway 3.8.0 release notes", "author": "gateway-team@northwind.io",
                     "updated_at": "2026-06-02T09:00:00Z", "hierarchy": ["Engineering", "Harbor Gateway", "Releases"], "tags": ["release-notes"]},
        "content": """Harbor Gateway 3.8.0 adds gRPC passthrough, so gRPC services can be exposed without transcoding. The default upstream request timeout is raised from 30 seconds to 60 seconds. The legacy XML configuration format is deprecated and will be removed in a future release.

Known issue: under high load, HTTP/2 keep-alive connections leak memory at roughly 50 MB per hour. Restart the gateway pods daily until a fix ships.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-harbor-3-8-1",
        "metadata": {"title": "Harbor Gateway 3.8.1 release notes", "author": "gateway-team@northwind.io",
                     "updated_at": "2026-06-20T09:00:00Z", "hierarchy": ["Engineering", "Harbor Gateway", "Releases"], "tags": ["release-notes"]},
        "content": """Harbor Gateway 3.8.1 is a bug-fix release with no new features. It fixes the HTTP/2 keep-alive memory leak introduced in 3.8.0, and it fixes the rate limiter counting CORS preflight OPTIONS requests against the client's limit. Upgrading is recommended for everyone running 3.8.0.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-harbor-3-9-0",
        "metadata": {"title": "Harbor Gateway 3.9.0 release notes", "author": "gateway-team@northwind.io",
                     "updated_at": "2026-09-15T09:00:00Z", "hierarchy": ["Engineering", "Harbor Gateway", "Releases"], "tags": ["release-notes"]},
        "content": """Harbor Gateway 3.9.0 removes the legacy XML configuration format; configurations must be migrated to YAML with the harbor-migrate tool before upgrading. It adds a JWT validation plugin that checks tokens at the edge. The default upstream request timeout changes to 45 seconds. The minimum supported Kubernetes version is now 1.29.
""",
    },
    # ------------------------------------------------------------ tickets with near-identical ids (exact-id test)
    {
        "source_type": "ticketing",
        "source_document_id": "exp-ticket-inc-9481",
        "metadata": {"title": "INC-9481: Checkout p99 latency above 4 seconds", "requester": "sre-team@northwind.io",
                     "created_at": "2026-10-02T11:20:00Z", "priority": "high", "status": "resolved", "tags": ["checkout", "latency", "postgres"]},
        "content": """Description: After the autumn promotion started, p99 latency of the checkout API rose from 900 ms to 4.3 seconds. Error rates stayed normal.
Root cause: Migration 0457 rebuilt the orders table and dropped the index on orders.coupon code, so every coupon lookup became a full table scan.
Resolution: The index was re-created concurrently at 14:05 UTC and p99 latency returned to 850 ms.
Follow-up: Add a query plan check for the ten most frequent checkout queries to the migration CI job.
""",
    },
    {
        "source_type": "ticketing",
        "source_document_id": "exp-ticket-inc-9418",
        "metadata": {"title": "INC-9418: Checkout returns HTTP 502 for PayPal payments", "requester": "support-us@northwind.io",
                     "created_at": "2026-09-21T16:40:00Z", "priority": "high", "status": "resolved", "tags": ["checkout", "paypal"]},
        "content": """Description: Customers paying with PayPal get an HTTP 502 error at the last checkout step. Card payments work normally.
Root cause: The client certificate used to call the PayPal API expired at 16:00 UTC; the expiry reminder went to a mailbox that no longer exists.
Resolution: The payments team rotated the certificate at 17:10 UTC and PayPal checkout recovered immediately.
Follow-up: Move all payment provider certificates to cert-manager with alerts 30 days before expiry.
""",
    },
    # ------------------------------------------------------------ near-identical runbooks (distractors)
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-runbook-payments-db",
        "metadata": {"title": "Payments database failover runbook", "author": "payments-team@northwind.io",
                     "updated_at": "2026-04-10T09:00:00Z", "hierarchy": ["Engineering", "Runbooks"], "tags": ["database", "failover", "payments"]},
        "content": """The payments database runs on the Postgres cluster pg-payments-01 in us-east-1, with a streaming replica pg-payments-02 in us-west-2. The recovery time objective is 5 minutes and the recovery point objective is 30 seconds.

To fail over, get approval from the payments on-call lead, then promote the replica with pgctl promote pg-payments-02. After the promotion, point the DNS record payments-db.internal at the new primary; the record has a TTL of 30 seconds.
""",
    },
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-runbook-search-db",
        "metadata": {"title": "Search database failover runbook", "author": "search-team@northwind.io",
                     "updated_at": "2026-05-02T09:00:00Z", "hierarchy": ["Engineering", "Runbooks"], "tags": ["database", "failover", "search"]},
        "content": """The search index runs on the Elasticsearch cluster es-search-01 in us-east-1, with a standby cluster es-search-02 in us-east-2. The recovery time objective is 15 minutes and the recovery point objective is 5 minutes.

Any on-call engineer may fail over without approval, because search holds no data that cannot be rebuilt. Switch the search-db.internal alias to es-search-02, then start the reindex job, which takes about 40 minutes to catch up.
""",
    },
    # ------------------------------------------------------------ access-restricted (metadata.acl)
    {
        "source_type": "wiki",
        "source_document_id": "exp-wiki-comp-bands",
        "metadata": {"title": "Engineering Compensation Bands 2026", "author": "people-team@northwind.io",
                     "updated_at": "2026-04-01T09:00:00Z", "hierarchy": ["People", "Confidential"], "tags": ["compensation"],
                     "acl": ["hr"]},
        "content": """Base salary bands

| Level | Title | Base salary range (USD) |
|---|---|---|
| L3 | Software Engineer | 115,000 - 140,000 |
| L4 | Senior Software Engineer | 140,000 - 175,000 |
| L5 | Staff Engineer | 175,000 - 215,000 |
| L6 | Principal Engineer | 215,000 - 260,000 |

Review cycle

Bands are reviewed every April against market data. Equity refresh grants are decided in the same cycle.
""",
    },
    {
        "source_type": "ticketing",
        "source_document_id": "exp-ticket-sec-2026-014",
        "metadata": {"title": "SEC-2026-014: Phishing campaign targeting the finance team", "requester": "security@northwind.io",
                     "created_at": "2026-09-09T08:30:00Z", "priority": "high", "status": "resolved", "tags": ["security", "phishing"],
                     "acl": ["security"]},
        "content": """Description: 14 employees in the finance team received a phishing email that imitated the payroll portal, sent from the look-alike domain northwind-payroll.co.
Impact: 2 employees entered their passwords. Both accounts were locked within 20 minutes, and MFA blocked every sign-in attempt from the attacker.
Resolution: The domain was blocked at the mail gateway and reported for takedown. Both employees reset their passwords and completed refresher training.
""",
    },
]


def documents() -> list[dict]:
    """Every corpus document; acl defaults to ["all"] (visible to every employee)."""
    distractors = json.loads(Path(__file__).with_name("distractors_v1.json").read_text())
    return [{**d, "metadata": {"acl": ["all"], **d["metadata"]}} for d in [*_EVAL_DOCUMENTS, *_NEW_DOCUMENTS, *distractors]]
