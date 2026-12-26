import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Ball

settings = get_settings()


def ball_to_dict(ball: Ball) -> dict:
    return {
        "type": "ball", "seq": ball.seq, "matchId": ball.match_id,
        "innings": ball.innings, "over": ball.over_number,
        "ball": ball.ball_in_over, "runs": ball.runs, "wickets": ball.wickets,
        "extras": ball.extras, "isLegal": ball.is_legal,
        "batter": ball.batter, "bowler": ball.bowler,
        "commentary": ball.commentary, "createdAt": ball.created_at.isoformat(),
    }


def scorecard(db: Session, match_id: str) -> dict:
    balls = db.scalars(select(Ball).where(Ball.match_id == match_id, Ball.innings == 1).order_by(Ball.seq)).all()
    runs = sum(ball.runs + ball.extras for ball in balls)
    wickets = sum(ball.wickets for ball in balls)
    legal = sum(1 for ball in balls if ball.is_legal)
    overs = f"{legal // 6}.{legal % 6}"
    rate = round(runs / (legal / 6), 2) if legal else 0.0
    return {"runs": runs, "wickets": wickets, "overs": overs, "runRate": rate, "legalBalls": legal}


async def generate_commentary(ball_data: dict) -> str | None:
    if not settings.groq_api_key:
        return None
    prompt = (
        "Write one concise, neutral cricket commentary sentence using only these delivery facts. "
        "Do not infer player intent, match context, or facts not present. "
        f"Delivery facts: {ball_data}"
    )
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            response = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                json={"model": settings.groq_model, "temperature": 0.2, "messages": [{"role": "user", "content": prompt}]},
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
    except (httpx.HTTPError, KeyError, IndexError, TypeError):
        return None
