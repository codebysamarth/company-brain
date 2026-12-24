from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.generators.images import generate_image
from app.generators.scenarios import random_scenario, scenario_paragraph
from app.models import MediaAsset, Persona, Ticket, TicketAttachment, TicketComment

_STATUSES = ["open", "pending", "resolved", "closed"]
_PRIORITIES = ["low", "normal", "high", "urgent"]


def _next_ticket_number(db: Session) -> str:
    # Ticket rows are flushed one at a time in generate_tickets, so
    # count() strictly increases within a batch — no jitter needed (and
    # jitter previously caused occasional unique-constraint collisions).
    count = db.query(Ticket).count()
    return f"TCK-{10000 + count}"


def _markdown_description(scenario, reporter_name: str) -> str:
    """Deliberately mixes markdown syntax and a raw HTML snippet so the
    transformation stage's artifact-stripping (Req 2.2) has real work to
    do — matches how tickets get pasted from Slack/email in real life."""
    para = scenario_paragraph(scenario, 2, 4)
    steps = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(scenario["sentences"][:3]))
    return (
        f"## Summary\n\n{para}\n\n"
        f"**Reported by:** {reporter_name}\n\n"
        f"### Steps / details\n{steps}\n\n"
        f"<div class=\"meta\">tags: {', '.join(scenario['tags'])}</div>"
    )


def generate_tickets(
    db: Session,
    count: int,
    personas: list[Persona],
    image_probability: float = 0.35,
) -> list[Ticket]:
    created: list[Ticket] = []
    for _ in range(count):
        scenario = random_scenario()
        requester = random.choice(personas)
        assignee = random.choice([p for p in personas if p.id != requester.id])
        created_at = datetime.now(timezone.utc) - timedelta(minutes=random.randint(0, 60 * 24 * 5))
        status = random.choice(_STATUSES)

        ticket = Ticket(
            ticket_number=_next_ticket_number(db),
            subject=scenario["topic"],
            description=_markdown_description(scenario, requester.full_name),
            status=status,
            priority=random.choice(_PRIORITIES),
            tags=scenario["tags"],
            requester_persona_id=requester.id,
            assignee_persona_id=assignee.id,
            created_at=created_at,
            updated_at=created_at,
        )
        db.add(ticket)
        db.flush()

        # 1-3 comments forming a thread
        comment_time = created_at
        n_comments = random.randint(1, 3)
        last_comment = None
        for i in range(n_comments):
            comment_time = comment_time + timedelta(minutes=random.randint(10, 240))
            author = assignee if i % 2 == 0 else requester
            body = scenario_paragraph(scenario, 1, 2)
            comment = TicketComment(
                ticket_id=ticket.id,
                author_persona_id=author.id,
                body=body,
                is_internal=(i % 2 == 0),
                created_at=comment_time,
            )
            db.add(comment)
            db.flush()
            last_comment = comment

            if random.random() < image_probability:
                img_meta = generate_image(scenario["topic"], kind=random.choice(["screenshot", "diagram"]))
                media = MediaAsset(
                    filename=img_meta["filename"],
                    content_type=img_meta["content_type"],
                    width=img_meta["width"],
                    height=img_meta["height"],
                    alt_text=img_meta["alt_text"],
                    caption=img_meta["caption"],
                    surrounding_context=img_meta["surrounding_context"],
                    kind=img_meta["kind"],
                )
                db.add(media)
                db.flush()
                db.add(
                    TicketAttachment(
                        comment_id=comment.id,
                        media_asset_id=media.id,
                        filename=img_meta["filename"],
                    )
                )

        ticket.updated_at = comment_time
        created.append(ticket)

    db.commit()
    return created
