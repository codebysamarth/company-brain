from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.generators.images import generate_image
from app.generators.scenarios import random_scenario, scenario_paragraph
from app.models import MediaAsset, Persona, SlackChannel, SlackFile, SlackMessage

CHANNEL_SEEDS = [
    ("general", "Company-wide announcements", False),
    ("eng-team-1a-rag", "Data Ingestion & RAG subsystem", False),
    ("eng-team-1b-orchestration", "Multi-agent orchestration", False),
    ("eng-team-1c-frontend", "Frontend", False),
    ("incidents", "Live incident coordination", False),
    ("support-escalations", "Customer support escalations", False),
    ("random", "Off-topic chatter", False),
    ("leadership-private", "Leadership sync", True),
]

_EMOJI = ["+1", "eyes", "tada", "rocket", "thinking_face", "white_check_mark", "fire"]

_SLACK_TEMPLATES = [
    "{greeting} {body}",
    "*Heads up:* {body}",
    "```{body}```",
    "{body} cc <@{mention}>",
    ":thread: {body}",
    "> quoting the doc: _{body}_",
]


def _slack_ts(dt: datetime) -> str:
    return f"{dt.timestamp():.6f}"


def ensure_channel_pool(db: Session) -> list[SlackChannel]:
    existing = {c.name: c for c in db.query(SlackChannel).all()}
    created = False
    for i, (name, topic, private) in enumerate(CHANNEL_SEEDS):
        if name in existing:
            continue
        cid = "C" + f"{i:07d}" + "AB"
        db.add(SlackChannel(id=cid, name=name, topic=topic, is_private=private))
        created = True
    if created:
        db.commit()
    return db.query(SlackChannel).all()


def generate_slack_messages(
    db: Session,
    count: int,
    personas: list[Persona],
    image_probability: float = 0.3,
) -> list[SlackMessage]:
    channels = ensure_channel_pool(db)
    created: list[SlackMessage] = []

    for _ in range(count):
        scenario = random_scenario()
        author = random.choice(personas)
        mention_target = random.choice([p for p in personas if p.id != author.id])
        channel = random.choice(channels)

        raw = scenario_paragraph(scenario, 1, 2)
        template = random.choice(_SLACK_TEMPLATES)
        text = template.format(greeting=random.choice(["hey", "hi", "quick q —"]), body=raw, mention=mention_target.slack_user_id)

        posted_at = datetime.now(timezone.utc) - timedelta(minutes=random.randint(0, 60 * 24 * 3))

        thread_ts = None
        if random.random() < 0.25 and created:
            thread_ts = random.choice(created).slack_ts

        reactions = {}
        if random.random() < 0.4:
            reactions = {random.choice(_EMOJI): random.randint(1, 6) for _ in range(random.randint(1, 2))}

        msg = SlackMessage(
            slack_ts=_slack_ts(posted_at) + f"{random.randint(0,999):03d}",
            channel_id=channel.id,
            persona_id=author.id,
            thread_ts=thread_ts,
            text=text,
            reactions=reactions,
            posted_at=posted_at,
        )
        db.add(msg)
        db.flush()

        if random.random() < image_probability:
            img_meta = generate_image(scenario["topic"], kind=random.choice(["screenshot", "chart"]))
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
            fid = "F" + "".join(random.choices("0123456789ABCDEF", k=8))
            db.add(
                SlackFile(
                    id=fid,
                    slack_message_id=msg.id,
                    media_asset_id=media.id,
                    title=img_meta["caption"],
                )
            )

        created.append(msg)

    db.commit()
    return created
