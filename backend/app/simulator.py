import asyncio
import random
from sqlalchemy import func, select

from app.config import get_settings
from app.database import SessionLocal
from app.models import Ball, Match
from app.realtime import hub
from app.services import ball_to_dict, generate_commentary

settings = get_settings()
BATTERS = ["A. Sharma", "V. Kohli", "S. Iyer", "K. Rahul", "H. Pandya"]
BOWLERS = ["J. Bumrah", "M. Siraj", "R. Jadeja", "K. Yadav"]


async def simulate_forever() -> None:
    while True:
        try:
            with SessionLocal() as db:
                match = db.get(Match, "demo")
                if match is not None:
                    last_seq = db.scalar(select(func.max(Ball.seq)).where(Ball.match_id == "demo")) or 0
                    legal_balls = db.scalar(select(func.count(Ball.id)).where(Ball.match_id == "demo", Ball.is_legal.is_(True))) or 0
                    over_number, ball_in_over = divmod(legal_balls, 6)
                    is_legal = random.random() > 0.04
                    runs = random.choices([0, 1, 2, 3, 4, 6], weights=[35, 35, 12, 2, 12, 4])[0]
                    wickets = 1 if random.random() < 0.035 else 0
                    extras = 1 if not is_legal else 0
                    ball = Ball(
                        match_id="demo", seq=last_seq + 1, innings=1,
                        over_number=over_number, ball_in_over=ball_in_over + 1,
                        runs=runs, wickets=wickets, extras=extras, is_legal=is_legal,
                        batter=random.choice(BATTERS), bowler=random.choice(BOWLERS),
                    )
                    db.add(ball)
                    db.commit()
                    db.refresh(ball)
                    payload = ball_to_dict(ball)
                else:
                    payload = None
            if payload:
                await hub.broadcast("demo", payload)
                # Commentary runs after fan-out and never blocks delivery publication.
                asyncio.create_task(_attach_commentary(payload["seq"], payload))
        except Exception:
            # Keep the simulator alive; application logs retain the traceback in production.
            import logging
            logging.exception("Demo simulator iteration failed")
        await asyncio.sleep(max(1.0, settings.simulator_interval_seconds))


async def _attach_commentary(seq: int, payload: dict) -> None:
    commentary = await generate_commentary(payload)
    if commentary:
        with SessionLocal() as db:
            ball = db.scalar(select(Ball).where(Ball.match_id == "demo", Ball.seq == seq))
            if ball is not None:
                ball.commentary = commentary
                db.commit()
        await hub.broadcast("demo", {"type": "commentary", "seq": seq, "commentary": commentary})
