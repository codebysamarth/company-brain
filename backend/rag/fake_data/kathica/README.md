# Kathica: fictional company test data

Kathica is an invented cold-process soap brand from Pune, used to test the pipeline end to end with realistic company content. Every person, number and order here is made up.

| File | What |
|---|---|
| `company.json` | Company profile: products and SKUs, factory, warehouse, sales channels, staff roles |
| `slack_messages.json` | Week 1 Slack messages (source for `slack_scripts/kathica_slack_messages.md`) |
| `slack_scripts/kathica_slack_messages.md` | Week 1 Slack, steps 1-31: who posts, which channel, what message |
| `slack_scripts/week2_slack_messages.md` | Week 2 Slack, steps 32-58 |
| `slack_scripts/week2_emails.md` | Week 2 emails 1-10, sent by hand to the Kathica Gmail inbox |
| `Kathica_posting_sheet.pdf` | All of the above in one shareable PDF |
| `tickets.json`, `emails.json` | 12 tickets (KTH-1042..1053) and 11 emails in `DocumentSubmissionRequest` shape |
| `wiki/*.md` | 9 wiki pages: SOPs, policies, catalogue, vendor list, team directory |
| `test_questions.json` | 37 questions with expected answers and sources (`"week": 2` = needs week 2 posted) |

## How it gets in
- **Slack and email are posted by hand** by Aayush Lathi, Tanishka Phad and Mayank Goplani, in step order. The worker pulls them every 12 hours (FEAT-016), or now with `scripts/sync_sources.py --slack --email`.
- **Tickets, emails and wiki** were submitted once to `POST /api/v1/documents` on 2026-10-29 (wiki ids prefixed `kathica/`). On a fresh database, `scripts/sync_sources.py --files fake_data/kathica/wiki` re-ingests the wiki (without the prefix); the JSON files can be POSTed as-is.

Channels: #all-my-company, #operations, #marketing, #customer-support, #social. Messages start with the speaker's role (`CEO:`, `Ops:`, `QC:`, `Supply Chain:`, `Marketing:`, `Support:`).
