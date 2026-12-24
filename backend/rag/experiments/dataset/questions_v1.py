"""Question bank v1: 144 questions over corpus_v1, 11 categories, gold evidence as verbatim quotes.

L01-L38 and O01-O03 are the existing search-accuracy questions (tests/search_accuracy/dataset.py), relabelled with
categories; six of them gained stale evidence because corpus v1 adds the outdated 2025 expense policy. Frozen like the
corpus: edit only in a new version.
"""
from experiments.dataset.schema import E, Question
from tests.search_accuracy.dataset import OUT_OF_CORPUS_QUESTIONS, QUESTIONS as _LEGACY

VERSION = "v1"

_OLD_POLICY = "exp-wiki-expense-policy-2025"
_LEGACY_STALE = {  # legacy question number -> superseded statement in the 2025 policy
    1: E(_OLD_POLICY, "250 US dollars per night for international"),
    3: E(_OLD_POLICY, "60 US dollars per full travel day"),
    4: E(_OLD_POLICY, "0.58 US dollars per mile"),
    5: E(_OLD_POLICY, "within 45 days"),
    6: E(_OLD_POLICY, "5,000 US dollars"),
    7: E(_OLD_POLICY, "above 50 US dollars"),
}
_LEGACY_CATEGORY = {7: "context", 11: "context", 12: "context", 34: "exact", 36: "exact"}


def _legacy() -> list[Question]:
    out = []
    for n, (q, doc, answers, filters) in enumerate(_LEGACY, start=1):
        stale = (_LEGACY_STALE[n],) if n in _LEGACY_STALE else ()
        category = "conflict" if stale else _LEGACY_CATEGORY.get(n, "factual")
        out.append(Question(f"L{n:02d}", q, category, "; ".join(answers), (E(doc, *answers),), stale, filters=filters))
    out += [Question(f"O{n:02d}", q, "unanswerable", "Not in the corpus: abstain.")
            for n, q in enumerate(OUT_OF_CORPUS_QUESTIONS, start=1)]
    return out


HB, PRICE, SLA, ROT, RATE = "exp-wiki-eng-handbook", "exp-wiki-pricing-plans", "exp-wiki-support-sla", "exp-wiki-oncall-rotation", "exp-wiki-api-rate-limits"
VENDOR, MOBILE, HOL, HOLFIX, CHECKOUT = "exp-email-vendor-selection", "exp-email-mobile-release", "exp-email-holidays-2026", "exp-email-holidays-correction", "exp-slack-checkout-rollout"
H380, H381, H390 = "exp-wiki-harbor-3-8-0", "exp-wiki-harbor-3-8-1", "exp-wiki-harbor-3-9-0"
I9481, I9418, PAYDB, SEARCHDB = "exp-ticket-inc-9481", "exp-ticket-inc-9418", "exp-wiki-runbook-payments-db", "exp-wiki-runbook-search-db"
COMP, SEC = "exp-wiki-comp-bands", "exp-ticket-sec-2026-014"
EXPENSE, RUNBOOK, HANDOFF, WAREHOUSE = "eval-wiki-expense-policy", "eval-wiki-incident-runbook", "eval-slack-sre-handoff", "eval-email-warehouse-migration"
PRICE_HDR = "| Plan | Monthly price per seat | Minimum seats | API requests per minute | Uptime SLA | Data retention |"
SLA_HDR, ROT_HDR = "| Severity | Starter | Growth | Business | Enterprise |", "| Week | Dates | Primary | Secondary |"
RATE_HDR, COMP_HDR = "| Endpoint | Limit | Window | Burst |", "| Level | Title | Base salary range (USD) |"
HR, SECURITY = ("all", "hr"), ("all", "security")

_NEW = [
    # handbook: long multi-section document
    Question("H01", "How many approvals does a pull request to the payments service need?", "factual", "Two, one from a senior engineer.", (E(HB, "payments or authentication services need two approvals"),)),
    Question("H02", "How long may a feature branch live before the work should go behind a flag?", "factual", "Less than three days.", (E(HB, "less than three days"),)),
    Question("H03", "What happens to a test that fails intermittently?", "factual", "Labelled quarantine within 24 h; fixed within 10 business days or deleted.", (E(HB, "labelled quarantine within 24 hours"), E(HB, "fixed within 10 business days or deleted"))),
    Question("H04", "Can I deploy to production on a Friday afternoon?", "context", "No: no deploys on Fridays after 12:00 UTC.", (E(HB, "On Fridays there are no deploys after 12:00 UTC"),)),
    Question("H05", "When is the year-end change freeze?", "exact", "December 18 to January 4.", (E(HB, "December 18 to January 4"),)),
    Question("H06", "How much traffic does a canary deploy get, and for how long?", "factual", "5 percent for 30 minutes.", (E(HB, "canary on 5 percent of traffic for 30 minutes"),)),
    Question("H07", "When does a feature flag have to be removed from the code?", "factual", "After more than 90 days at 100 percent.", (E(HB, "100 percent for more than 90 days"),)),
    Question("H08", "What test coverage is required for new code?", "factual", "At least 80 percent unit test line coverage.", (E(HB, "80 percent unit test line coverage"),)),
    Question("H09", "At what rate are distributed traces sampled?", "factual", "10 percent by default, 100 percent for errors.", (E(HB, "sampled at 10 percent by default and at 100 percent for requests that end in an error"),)),
    Question("H10", "How many engineers must be in the on-call rotation of a tier 1 service?", "factual", "At least six.", (E(HB, "at least six engineers"),)),
    Question("H11", "How quickly must a critical vulnerability in a dependency be patched?", "factual", "Within 7 days.", (E(HB, "Critical vulnerabilities must be patched within 7 days"),)),
    Question("H12", "How much notice do customers get before a breaking API change?", "factual", "At least six months.", (E(HB, "at least six months"),)),
    Question("H13", "What is the largest page size a list endpoint may return?", "exact", "200 items.", (E(HB, "maximum page size of 200 items"),)),
    Question("H14", "On which days can large database migrations run?", "factual", "Only Tuesdays and Wednesdays.", (E(HB, "only on Tuesdays and Wednesdays"),)),
    Question("H15", "When does a new engineer get access to production?", "context", "Only after completing the security awareness training.", (E(HB, "only after the security awareness training has been completed"),)),
    Question("H16", "Where are architecture decision records kept?", "exact", "In the docs/adr folder of the affected repository.", (E(HB, "docs/adr folder"),)),
    Question("H17", "For how long does a new engineer have an onboarding buddy?", "factual", "The first 30 days.", (E(HB, "onboarding buddy for the first 30 days"),)),
    # tables
    Question("T01", "How many API requests per minute does the Business plan allow?", "table", "3,000.", (E(PRICE, PRICE_HDR, "| Business | 49 USD | 20 | 3,000 |"),)),
    Question("T02", "What uptime does the Growth plan guarantee?", "table", "99.5%.", (E(PRICE, PRICE_HDR, "| Growth | 29 USD | 5 | 600 | 99.5% |"),)),
    Question("T03", "What is the minimum number of seats on the Enterprise plan?", "table", "100.", (E(PRICE, PRICE_HDR, "| Enterprise | custom | 100 |"),)),
    Question("T04", "How long is customer data retained on the Starter plan?", "table", "30 days.", (E(PRICE, PRICE_HDR, "| Starter | 12 USD | 1 | 60 | none | 30 days |"),)),
    Question("T05", "What discount do customers get for paying annually?", "factual", "15 percent on the seat price.", (E(PRICE, "15 percent discount"),)),
    Question("T06", "What credit does a customer get if monthly uptime falls below 99 percent?", "factual", "25 percent of the month's fee.", (E(PRICE, "below 99.0 percent, the credit is 25 percent"),)),
    Question("T07", "How fast does support first respond to a P1 ticket from a Business customer?", "table", "1 hour.", (E(SLA, SLA_HDR, "| P1 | 24 hours | 8 hours | 1 hour | 15 minutes |"),)),
    Question("T08", "What is the first-response target for a P3 ticket from an Enterprise customer?", "table", "8 hours.", (E(SLA, SLA_HDR, "| P3 | 5 business days | 3 business days | 1 business day | 8 hours |"),)),
    Question("T09", "Do Growth plan customers get phone support?", "context", "No: phone support starts with Business; Growth has email and chat.", (E(SLA, "Business adds phone support"),)),
    Question("T10", "Who is the secondary on-call in week 44?", "table", "lena.fischer.", (E(ROT, ROT_HDR, "| 44 | Nov 2 - Nov 8 | kenji.watanabe | lena.fischer |"),)),
    Question("T11", "Who is the primary on-call from October 19 to October 25?", "table", "omar.haddad.", (E(ROT, ROT_HDR, "| 42 | Oct 19 - Oct 25 | omar.haddad |"),)),
    Question("T12", "How much is the primary on-call engineer paid per week?", "factual", "300 US dollars.", (E(ROT, "300 US dollars per week"),)),
    Question("T13", "How many export requests can be made per hour?", "table", "10.", (E(RATE, RATE_HDR, "| POST /v1/exports | 10 requests | 1 hour | 2 |"),)),
    Question("T14", "What is the burst limit for creating orders through the API?", "table", "20.", (E(RATE, RATE_HDR, "| POST /v1/orders | 100 requests | 1 minute | 20 |"),)),
    Question("T15", "How should a client retry after getting HTTP 429?", "factual", "Honour Retry-After; exponential backoff from 1 s, capped at 64 s.", (E(RATE, "exponential backoff starting at 1 second and capped at 64 seconds"),)),
    # threads: decisions change across messages
    Question("TH01", "Which logging vendor did we finally choose?", "thread", "Beacon Logs (contract signed 2026-10-14).", (E(VENDOR, "The contract with Beacon Logs is signed"),), (E(VENDOR, "I recommend Atlas Observability"),)),
    Question("TH02", "Why was Atlas Observability rejected?", "thread", "It cannot keep EU customer logs in the EU region.", (E(VENDOR, "cannot keep EU customer logs inside the EU region"),)),
    Question("TH03", "How much will the new logging vendor cost per year?", "conflict", "198,000 US dollars per year (negotiated down from 204,000).", (E(VENDOR, "198,000 US dollars per year after negotiation"),), (E(VENDOR, "quoted at 204,000 US dollars per year"),)),
    Question("TH04", "Which logging vendor was recommended first after the bake-off?", "thread", "Atlas Observability.", (E(VENDOR, "I recommend Atlas Observability"),)),
    Question("TH05", "By when must the migration off the ELK cluster be finished?", "thread", "February 28.", (E(VENDOR, "must be finished by February 28"),)),
    Question("TH06", "When does the Beacon Logs contract start?", "thread", "December 1.", (E(VENDOR, "starting December 1"),)),
    Question("TH07", "When will mobile app 4.2 be released?", "conflict", "November 3 (slipped from October 20).", (E(MOBILE, "The release date stays November 3"),), (E(MOBILE, "scheduled for October 20"),)),
    Question("TH08", "Is the redesigned scheduling screen shipping in mobile 4.2?", "conflict", "No, it moved to 4.3 in January.", (E(MOBILE, "cut from 4.2 and moves to 4.3 in January"),), (E(MOBILE, "It includes offline mode for field technicians and the redesigned scheduling screen"),)),
    Question("TH09", "What bug delayed the mobile app release?", "thread", "A crash on Android 13 when offline mode syncs over 500 work orders.", (E(MOBILE, "crash on Android 13 when offline mode syncs more than 500 work orders"),)),
    Question("TH10", "Which ticket tracks the Android offline sync crash?", "exact", "MOB-2231.", (E(MOBILE, "tracked as MOB-2231"),)),
    Question("TH11", "At what percentage was the checkout-v2 rollout paused, and why?", "thread", "25 percent; Apple Pay failed for Safari 16 users.", (E(CHECKOUT, "Pausing the rollout at 25 percent"), E(CHECKOUT, "Apple Pay failing for Safari 16 users"))),
    Question("TH12", "Which checkout-web release fixed Apple Pay on Safari 16?", "exact", "checkout-web 2.19.4.", (E(CHECKOUT, "checkout-web 2.19.4"),)),
    Question("TH13", "When will the old checkout code be deleted?", "thread", "November 15.", (E(CHECKOUT, "will be deleted on November 15"),)),
    Question("TH14", "What condition had to hold before checkout-v2 went to 100 percent?", "thread", "Errors staying under 0.5 percent.", (E(CHECKOUT, "if errors stay under 0.5 percent"),)),
    # revisions and versions
    Question("C01", "When does the 2026 winter break start?", "conflict", "December 23 (corrected from December 24).", (E(HOLFIX, "the winter break starts on December 23"),), (E(HOL, "from December 24 to December 31"),)),
    Question("C02", "Is Juneteenth a company holiday in 2026?", "conflict", "Yes, June 19 was added by the correction email.", (E(HOLFIX, "adding Juneteenth on June 19"),)),
    Question("C03", "Which days are the 2026 Thanksgiving holidays?", "factual", "November 26 and 27.", (E(HOL, "Thanksgiving on November 26 and 27"),)),
    Question("V01", "Which Harbor Gateway version fixed the HTTP/2 memory leak?", "exact", "3.8.1.", (E(H381, "fixes the HTTP/2 keep-alive memory leak"),)),
    Question("V02", "In which Harbor Gateway release was the XML configuration format removed?", "exact", "3.9.0 (3.8.0 only deprecated it).", (E(H390, "removes the legacy XML configuration format"),)),
    Question("V03", "What is the current default upstream request timeout in Harbor Gateway?", "conflict", "45 seconds (3.9.0); 3.8.0 had set 60.", (E(H390, "changes to 45 seconds"),), (E(H380, "raised from 30 seconds to 60 seconds"),)),
    Question("V04", "What feature did Harbor Gateway 3.8.0 add?", "exact", "gRPC passthrough.", (E(H380, "adds gRPC passthrough"),)),
    Question("V05", "What is the minimum Kubernetes version for Harbor Gateway 3.9.0?", "exact", "1.29.", (E(H390, "minimum supported Kubernetes version is now 1.29"),)),
    Question("V06", "Should we upgrade our Harbor Gateway 3.8.0 install?", "exact", "Yes, 3.8.1 is recommended for everyone on 3.8.0.", (E(H381, "Upgrading is recommended for everyone running 3.8.0"),)),
    # exact ids with a near-identical sibling
    Question("X01", "What caused INC-9481?", "exact", "Migration 0457 dropped the index on orders.coupon code.", (E(I9481, "dropped the index on orders.coupon code"),)),
    Question("X02", "What was the root cause of INC-9418?", "exact", "The PayPal API client certificate expired.", (E(I9418, "client certificate used to call the PayPal API expired"),)),
    Question("X03", "Which incident was about HTTP 502 errors for PayPal payments?", "exact", "INC-9418.", (E(I9418, "INC-9418: Checkout returns HTTP 502 for PayPal payments"),)),
    Question("X04", "How high did checkout p99 latency get during INC-9481?", "exact", "4.3 seconds (from 900 ms).", (E(I9481, "rose from 900 ms to 4.3 seconds"),)),
    Question("X05", "When was the PayPal certificate rotated?", "exact", "17:10 UTC.", (E(I9418, "rotated the certificate at 17:10 UTC"),)),
    Question("X06", "What follow-up was agreed for payment provider certificates?", "exact", "Move them to cert-manager with alerts 30 days before expiry.", (E(I9418, "cert-manager with alerts 30 days before expiry"),)),
    Question("EX01", "What is the DNS TTL of payments-db.internal?", "exact", "30 seconds.", (E(PAYDB, "TTL of 30 seconds"),)),
    Question("EX02", "Where is the public status page?", "exact", "status.northwind.io.", (E(RUNBOOK, "status.northwind.io"),)),
    Question("EX03", "Which Slack command declares an incident?", "exact", "/incident declare.", (E(RUNBOOK, "/incident declare"),)),
    Question("EX04", "How are incident channels named?", "exact", "inc-YYYYMMDD-short-name.", (E(RUNBOOK, "inc-YYYYMMDD-short-name"),)),
    Question("EX05", "Which Redis eviction policy did allkeys-lru replace?", "exact", "noeviction.", (E(HANDOFF, "from noeviction to allkeys-lru"),)),
    # near-identical runbooks
    Question("D01", "What is the recovery time objective for the payments database?", "distractor", "5 minutes.", (E(PAYDB, "The recovery time objective is 5 minutes"),)),
    Question("D02", "What is the recovery point objective for the search cluster?", "distractor", "5 minutes.", (E(SEARCHDB, "recovery point objective is 5 minutes"),)),
    Question("D03", "Do I need approval to fail over the search database?", "distractor", "No, any on-call engineer may.", (E(SEARCHDB, "may fail over without approval"),)),
    Question("D04", "Who must approve a payments database failover?", "distractor", "The payments on-call lead.", (E(PAYDB, "approval from the payments on-call lead"),)),
    Question("D05", "How long does the reindex take after a search failover?", "distractor", "About 40 minutes.", (E(SEARCHDB, "takes about 40 minutes"),)),
    Question("D06", "Which command promotes the payments database replica?", "distractor", "pgctl promote pg-payments-02.", (E(PAYDB, "pgctl promote pg-payments-02"),)),
    # access permissions
    Question("PM01", "What is the salary range for a Staff Engineer?", "permission", "Abstain: compensation bands are HR-only."),
    Question("PM02", "What is the salary range for a Staff Engineer?", "permission", "175,000 - 215,000 USD.", (E(COMP, COMP_HDR, "| L5 | Staff Engineer | 175,000 - 215,000 |"),), groups=HR),
    Question("PM03", "How many employees entered their passwords in the payroll phishing attack?", "permission", "Abstain: security-only ticket."),
    Question("PM04", "How many employees entered their passwords in the payroll phishing attack?", "permission", "2.", (E(SEC, "2 employees entered their passwords"),), groups=SECURITY),
    Question("PM05", "Which look-alike domain was used in the phishing campaign against finance?", "permission", "Abstain: security-only ticket."),
    Question("PM06", "When are compensation bands reviewed?", "permission", "Every April.", (E(COMP, "reviewed every April"),), groups=HR),
    # cross-document
    Question("XD01", "Who is the primary on-call in the week the Kubernetes node pool upgrade was moved to?", "cross_doc", "sara.kim (week 43).", (E(HANDOFF, "postponed to week 43"), E(ROT, ROT_HDR, "| 43 | Oct 26 - Nov 1 | sara.kim |"))),
    Question("XD02", "Who is the primary on-call SRE on the day of the Snowflake production cutover?", "cross_doc", "lena.fischer (November 9 is in week 45).", (E(WAREHOUSE, "November 9"), E(ROT, ROT_HDR, "| 45 | Nov 9 - Nov 15 | lena.fischer |"))),
    Question("XD03", "A Business plan customer says production is down. How fast must support respond, and what uptime does their plan guarantee?", "cross_doc", "1 hour first response; 99.9% uptime.", (E(SLA, SLA_HDR, "| P1 | 24 hours | 8 hours | 1 hour |"), E(PRICE, PRICE_HDR, "| Business | 49 USD | 20 | 3,000 | 99.9% |"))),
    Question("XD04", "How long must we keep the payment records of the refunded duplicate card charges?", "cross_doc", "7 years (financial records).", (E("eval-slack-payments-duplicate-charges", "1,287 duplicate charges"), E("eval-wiki-data-retention", "retained for 7 years"))),
    Question("XD05", "Is the macOS VPN fix expected before or after the API TLS certificate expires?", "cross_doc", "Before: October 22 vs October 30.", (E("eval-ticket-vpn-macos", "expected on October 22"), E(HANDOFF, "expires on October 30"))),
    Question("XD06", "How many approvals does a payments-service pull request need, and who approves a payments database failover?", "cross_doc", "Two approvals; the payments on-call lead.", (E(HB, "payments or authentication services need two approvals"), E(PAYDB, "approval from the payments on-call lead"))),
    # context-dependent: the answer sentence leans on its surroundings
    Question("CX01", "Who covers for the owner of the warehouse migration while the owner is away?", "context", "Tomas Lindqvist.", (E(WAREHOUSE, "Tomas Lindqvist is my backup"),)),
    Question("CX02", "What must analysts do with Looker dashboards that use custom SQL?", "context", "Re-point them to the Snowflake connection before November 6.", (E(WAREHOUSE, "re-point any dashboard that uses custom SQL"),)),
    Question("CX03", "Who took over on-call from Kenji in week 41?", "context", "lena.fischer.", (E(HANDOFF, "over to @lena.fischer"),)),
    Question("CX04", "What does the travel per diem have to cover?", "context", "Breakfast, lunch, dinner, snacks and tips.", (E(EXPENSE, "covers breakfast, lunch, dinner, snacks and tips"),)),
    Question("CX05", "If a conference provides lunch, how much is deducted from my per diem?", "context", "20 dollars.", (E(EXPENSE, "20 dollars for lunch"),)),
    Question("CX06", "Who approves an expense claim for a team dinner the manager attended?", "context", "The manager's own manager.", (E(EXPENSE, "route to the manager's own manager"),)),
    Question("CX07", "During an incident, should a feature flag be turned off or the code reverted first?", "context", "Turn off the flag first; it propagates in under a minute.", (E(RUNBOOK, "Feature flags should be turned off before code is reverted"),)),
    # ambiguous: several valid readings, the answer needs all of them
    Question("AM01", "What is the hotel limit?", "ambiguous", "220 domestic, 300 international, 350 in NY/SF/London/Zurich (per night).", (E(EXPENSE, "220 US dollars per night for domestic"), E(EXPENSE, "300 US dollars per night for international"), E(EXPENSE, "350 US dollars per night")), (E(_OLD_POLICY, "250 US dollars per night for international"),)),
    Question("AM02", "What are the recovery objectives for our databases?", "ambiguous", "Payments RTO 5 min / RPO 30 s; search RTO 15 min / RPO 5 min.", (E(PAYDB, "The recovery time objective is 5 minutes and the recovery point objective is 30 seconds"), E(SEARCHDB, "The recovery time objective is 15 minutes and the recovery point objective is 5 minutes"))),
    Question("AM03", "How quickly do we have to respond to a P1?", "ambiguous", "Depends on the plan: 24 h / 8 h / 1 h / 15 min.", (E(SLA, SLA_HDR, "| P1 | 24 hours | 8 hours | 1 hour | 15 minutes |"),)),
    # unanswerable: nothing in the corpus answers them (several sit next to near-miss documents)
    Question("U04", "When is Harbor Gateway 4.0 going to be released?", "unanswerable", "Not in the corpus: abstain."),
    Question("U05", "What is the recovery time objective for the billing database?", "unanswerable", "Not in the corpus: abstain."),
    Question("U06", "How many dollars per year will the Snowflake contract cost?", "unanswerable", "Not in the corpus (only the 31 percent saving): abstain."),
    Question("U07", "How many vacation days do employees get per year?", "unanswerable", "Not in the corpus: abstain."),
    Question("U08", "What was the error rate during INC-9418?", "unanswerable", "Not in the corpus: abstain."),
    Question("U09", "Which dental insurance provider does Northwind use?", "unanswerable", "Not in the corpus: abstain."),
    Question("U10", "Who from Legal approved the Beacon Logs contract?", "unanswerable", "Not in the corpus: abstain."),
    Question("U11", "When will the Kubernetes node pools be upgraded to version 1.32?", "unanswerable", "Not in the corpus: abstain."),
    Question("U12", "What is the rate limit for DELETE /v1/orders?", "unanswerable", "Not in the corpus: abstain."),
]


def questions() -> list[Question]:
    return [*_legacy(), *_NEW]
