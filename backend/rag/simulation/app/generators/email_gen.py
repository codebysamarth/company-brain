from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.generators.images import generate_image
from app.generators.scenarios import random_scenario, scenario_paragraph
from app.models import EmailAttachment, EmailMessage, MediaAsset, Persona

_GREETINGS = ["Hi team,", "Hey all,", "Hello,", "Morning,", "Quick update —"]
_SIGNOFFS = ["Thanks,", "Best,", "Cheers,", "— sent from my phone", "Talk soon,"]


def _html_wrap(paragraphs: list[str]) -> str:
    """Intentionally includes HTML tags and a stray inline style, since the
    real ETL Transformation stage (Req 2.2) is supposed to strip exactly
    this kind of formatting artifact out of body_text."""
    body = "".join(f"<p>{p}</p>\n" for p in paragraphs)
    return f'<html><body style="font-family:Arial">\n{body}<br/><div class="sig">--</div></body></html>'


def _text_version(paragraphs: list[str]) -> str:
    return "\n\n".join(paragraphs)


def generate_emails(
    db: Session,
    count: int,
    personas: list[Persona],
    image_probability: float = 0.2,
) -> list[EmailMessage]:
    created: list[EmailMessage] = []
    for _ in range(count):
        scenario = random_scenario()
        sender = random.choice(personas)
        recipients = random.sample([p for p in personas if p.id != sender.id], k=min(3, len(personas) - 1))

        greeting = random.choice(_GREETINGS)
        body_para = scenario_paragraph(scenario, 2, 4)
        signoff = f"{random.choice(_SIGNOFFS)}\n{sender.full_name}"
        paragraphs = [greeting, body_para, signoff]

        sent_at = datetime.now(timezone.utc) - timedelta(
            minutes=random.randint(0, 60 * 24 * 3)  # spread over the last 3 days
        )
        thread_id = f"thread-{scenario['topic'].lower().replace(' ', '-')[:40]}"

        msg = EmailMessage(
            message_id=f"<{uuid.uuid4().hex}@acmecorp.example>",
            thread_id=thread_id,
            from_persona_id=sender.id,
            to_emails=[p.email for p in recipients],
            cc_emails=[],
            subject=f"{scenario['topic']}" + (" — follow up" if random.random() < 0.3 else ""),
            body_html=_html_wrap(paragraphs),
            body_text=_text_version(paragraphs),
            sent_at=sent_at,
        )
        db.add(msg)
        db.flush()  # get msg.id

        if random.random() < image_probability:
            img_meta = generate_image(scenario["topic"])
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
                EmailAttachment(
                    email_id=msg.id,
                    media_asset_id=media.id,
                    filename=img_meta["filename"],
                )
            )

        created.append(msg)
    db.commit()
    return created
