"""Demo data: one user with 500 notes and the links between them.

Run it with `docker compose exec backend python -m app.seed`. For development only: the
demo password is public. Running it again resets the demo user's notes to the same dataset.

All the text is made up from the templates below, so it contains no personal data.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid5

from neo4j import Driver, ManagedTransaction
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.config import get_settings
from app.db import neo4j, postgres
from app.db.models import User

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo-password"
DEMO_NAME = "Demo User"

# Ids are derived from this value, so every run and every computer gets the same ones.
NAMESPACE = UUID("6f1d0c52-3b0e-4c7e-9a55-0d5c1f7e3333")
DEMO_USER_ID = uuid5(NAMESPACE, "user")
FIRST_DAY = date(2026, 1, 1)


@dataclass(frozen=True)
class Topic:
    subjects: list[str]  # 10 per topic
    templates: list[str]  # 5 per topic, so 10 topics x 10 subjects x 5 templates = 500 notes


TOPICS = {
    "gardening": Topic(
        [
            "tomatoes",
            "basil",
            "strawberries",
            "lavender",
            "carrots",
            "mint",
            "peppers",
            "sunflowers",
            "lettuce",
            "beans",
        ],
        [
            "Planted {s} on the balcony today. The pot gets about six hours of sun.",
            "The {s} looked dry this morning, so I moved watering to the evening.",
            "Read that {s} grows better in loose soil. Mixed some sand into the pot.",
            "Compared two pots of {s}: the one with compost is clearly taller.",
            "Garden summary for {s}: loose soil, compost and evening watering worked best.",
        ],
    ),
    "cooking": Topic(
        [
            "lentil soup",
            "sourdough bread",
            "mushroom risotto",
            "vegetable curry",
            "apple pie",
            "potato dumplings",
            "tomato pasta",
            "bean chilli",
            "pancakes",
            "roasted pumpkin",
        ],
        [
            "Cooked {s} for the first time. It was good but needed more salt.",
            "Tried {s} again with a lower heat and a longer cooking time. Much better texture.",
            "Idea: prepare the ingredients for {s} the evening before to save time.",
            "The {s} went wrong today because I rushed the last step.",
            "Final recipe notes for {s}: low heat, enough salt, and never rush the end.",
        ],
    ),
    "astronomy": Topic(
        [
            "the Moon",
            "Jupiter",
            "Saturn",
            "Mars",
            "Venus",
            "the Orion Nebula",
            "the Pleiades",
            "the Andromeda Galaxy",
            "a meteor shower",
            "the Milky Way",
        ],
        [
            "Watched {s} from the hill outside town. The sky was clear for an hour.",
            "Could not see {s} well tonight because of the street lights.",
            "Made a sketch of {s} and wrote down the time and direction.",
            "Checked the forecast to plan another evening looking at {s}.",
            "What I learned about observing {s}: go far from lights and let your eyes adapt.",
        ],
    ),
    "programming": Topic(
        [
            "recursion",
            "unit testing",
            "SQL joins",
            "graph databases",
            "REST APIs",
            "Docker",
            "Git branches",
            "hash tables",
            "sorting algorithms",
            "type hints",
        ],
        [
            "Started learning about {s}. The basic idea is simpler than it sounds.",
            "Wrote a small example using {s} and broke it on purpose to see the errors.",
            "Got stuck on {s} today. Drawing the steps on paper helped.",
            "Explained {s} in my own words. The gaps showed me what to read next.",
            "Summary of {s}: start with a small example, then change one thing at a time.",
        ],
    ),
    "music": Topic(
        [
            "the C major scale",
            "barre chords",
            "fingerpicking",
            "a blues rhythm",
            "sight reading",
            "arpeggios",
            "a slow waltz",
            "chord changes",
            "the minor scale",
            "playing with a metronome",
        ],
        [
            "Practised {s} for twenty minutes. My hands were slow at first.",
            "Recorded myself working on {s}. The tempo speeds up in the middle.",
            "Slowed {s} down to half speed and the mistakes disappeared.",
            "Skipped {s} for a few days and noticed the difference immediately.",
            "Practice plan for {s}: short daily sessions, slow tempo, record once a week.",
        ],
    ),
    "language learning": Topic(
        [
            "Chinese tones",
            "Spanish past tense",
            "German word order",
            "French pronunciation",
            "Italian greetings",
            "Japanese particles",
            "Czech numbers",
            "Swedish vowels",
            "Portuguese verbs",
            "Greek letters",
        ],
        [
            "First lesson on {s}. Wrote ten example sentences.",
            "Made flashcards for {s} and reviewed them on the tram.",
            "Mixed up two rules while practising {s}. Added both to my mistakes list.",
            "Listened to a short podcast about {s} and understood about half.",
            "Review of {s}: flashcards help me remember, but listening makes it natural.",
        ],
    ),
    "fitness": Topic(
        [
            "morning running",
            "swimming",
            "stretching",
            "cycling",
            "bouldering",
            "Pilates",
            "rowing",
            "squats",
            "long walks",
            "yoga",
        ],
        [
            "Tried {s} today and kept the pace easy.",
            "Did {s} again. Warming up first made it feel much better.",
            "Too tired for {s} after a short night, so I rested instead.",
            "Set a small goal for {s}: twice a week for a month.",
            "Looking back at {s}: a warm-up, enough sleep and small goals keep me regular.",
        ],
    ),
    "travel": Topic(
        [
            "a mountain cabin",
            "a night train",
            "a lake weekend",
            "a cycling route",
            "a coastal village",
            "an old castle",
            "a forest trail",
            "a city museum",
            "a ferry trip",
            "a desert camp",
        ],
        [
            "Started planning {s}. Made a list of things to check first.",
            "Compared dates for {s}. The middle of the week is quieter.",
            "Packing list for {s}: fewer clothes, more snacks, a power bank.",
            "The plan for {s} changed because of the weather, so a backup plan is needed.",
            "Lessons from planning {s}: travel midweek, pack light and have a plan B.",
        ],
    ),
    "photography": Topic(
        [
            "portraits of statues",
            "street scenes",
            "macro shots of leaves",
            "night photos",
            "reflections",
            "black and white photos",
            "sunrise photos",
            "bird photos",
            "food photos",
            "architecture photos",
        ],
        [
            "Took my first {s} today. Most are too dark.",
            "Used a tripod for {s} and the pictures are much sharper.",
            "Soft morning light works well for {s}. Midday light is too hard.",
            "Deleted most of my {s} and kept only five. Choosing is a skill too.",
            "Checklist for {s}: soft light, a steady camera and a strict selection.",
        ],
    ),
    "study habits": Topic(
        [
            "spaced repetition",
            "mind maps",
            "the Pomodoro technique",
            "group study",
            "weekly reviews",
            "handwritten notes",
            "practice exams",
            "reading summaries",
            "morning study sessions",
            "a distraction-free desk",
        ],
        [
            "Decided to test {s} for one week.",
            "Day three with {s}: it is easier to start working than before.",
            "{s} did not help with today's topic. It may depend on the subject.",
            "Combined {s} with short breaks and stayed focused for longer.",
            "Verdict on {s}: useful together with short breaks, but not for every subject.",
        ],
    ),
}

# Links inside each group of five notes: (source, target, type, status, score, reason).
# Newer notes link to older ones, as they do when the app makes a suggestion on save.
LINK_PATTERN = [
    (1, 0, "extends", "accepted", 0.86, "Continues the first note on the same subject."),
    (2, 1, "related", "accepted", 0.79, "Both describe trying to improve the same thing."),
    (4, 3, "supports", "accepted", 0.83, "The summary is based on this experience."),
    (4, 0, "related", "suggested", 0.71, "Both are about the same subject."),
    (3, 0, "contradicts", "rejected", 0.58, "The two notes describe different results."),
]


def build_notes() -> list[dict[str, Any]]:
    """The 500 notes, in date order within each subject. No randomness: always the same."""
    notes = []
    for topic_number, topic in enumerate(TOPICS.values()):
        for subject_number, subject in enumerate(topic.subjects):
            for step, template in enumerate(topic.templates):
                content = template.format(s=subject)
                day = FIRST_DAY + timedelta(days=step * 60 + subject_number * 6 + topic_number % 6)
                created = datetime.combine(day, time(18, topic_number), tzinfo=UTC)
                notes.append(
                    {
                        "id": str(uuid5(NAMESPACE, f"note-{len(notes)}")),
                        "content": content[0].upper() + content[1:],
                        "entry_date": day,
                        "created_at": created,
                        "updated_at": created,
                        "content_version": 1,
                        "suggestion_status": "ready",
                    }
                )
    return notes


def build_links(notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Links between notes on one subject, plus one from each subject to the next in its topic."""
    links = []

    def add(source: int, target: int, type_: str, status: str, score: float, reason: str) -> None:
        created = notes[source]["created_at"] + timedelta(minutes=1)
        links.append(
            {
                "source": notes[source]["id"],
                "target": notes[target]["id"],
                "properties": {
                    "id": str(uuid5(NAMESPACE, f"link-{source}-{target}")),
                    "type": type_,
                    "status": status,
                    "score": score,
                    "reason": reason,
                    "origin": "system",
                    "created_at": created,
                    # Not decided yet while it is only a suggestion.
                    "decided_at": None if status == "suggested" else created + timedelta(minutes=5),
                },
            }
        )

    for first in range(0, len(notes), 5):
        for source, target, *rest in LINK_PATTERN:
            add(first + source, first + target, *rest)
        if first % 50:  # not the first subject of a topic
            add(first, first - 5, "related", "accepted", 0.68, "Both belong to the same topic.")
    return links


def seed_user(engine: Engine) -> UUID:
    """Create the demo user, or keep it if it is already there."""
    with Session(engine) as session:
        user = session.scalar(select(User).where(func.lower(User.email) == DEMO_EMAIL))
        if user is None:
            session.add(
                User(
                    id=DEMO_USER_ID,
                    email=DEMO_EMAIL,
                    password_hash=hash_password(DEMO_PASSWORD),
                    display_name=DEMO_NAME,
                )
            )
            session.commit()
        elif user.id != DEMO_USER_ID:
            # Someone registered this address by hand. Stop rather than delete their notes.
            raise SystemExit(f"{DEMO_EMAIL} already exists and was not created by this script.")
    return DEMO_USER_ID


def _replace_graph(
    tx: ManagedTransaction,
    user_id: str,
    notes: list[dict[str, Any]],
    links: list[dict[str, Any]],
) -> None:
    tx.run("MATCH (n:Note {user_id: $user_id}) DETACH DELETE n", user_id=user_id).consume()
    tx.run(
        "UNWIND $notes AS note CREATE (n:Note {user_id: $user_id}) SET n += note",
        user_id=user_id,
        notes=notes,
    ).consume()
    tx.run(
        """
        UNWIND $links AS link
        MATCH (source:Note {id: link.source, user_id: $user_id})
        MATCH (target:Note {id: link.target, user_id: $user_id})
        CREATE (source)-[r:LINKED_TO]->(target)
        SET r = link.properties
        """,
        user_id=user_id,
        links=links,
    ).consume()


def seed_graph(driver: Driver, user_id: UUID) -> tuple[int, int]:
    """Replace the user's notes and links with the dataset. All or nothing: one transaction."""
    notes = build_notes()
    links = build_links(notes)
    with driver.session() as session:
        session.execute_write(_replace_graph, str(user_id), notes, links)
    return len(notes), len(links)


def main() -> None:
    settings = get_settings()
    engine = postgres.create_db_engine(settings)
    try:
        with neo4j.create_driver(settings) as driver:
            neo4j.create_schema(driver)
            note_count, link_count = seed_graph(driver, seed_user(engine))
    finally:
        engine.dispose()
    print(f"Created {note_count} notes and {link_count} links for {DEMO_EMAIL}.")


if __name__ == "__main__":
    main()
