import json
import re
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import get_settings
from app.models import Ball

settings = get_settings()

def ball_to_dict(ball: Ball) -> dict:
    return {"type":"ball","seq":ball.seq,"matchId":ball.match_id,"innings":ball.innings,
        "over":ball.over_number,"ball":ball.ball_in_over,"runs":ball.runs,"wickets":ball.wickets,
        "extras":ball.extras,"isLegal":ball.is_legal,"batter":ball.batter,"bowler":ball.bowler,
        "commentary":ball.commentary,"createdAt":ball.created_at.isoformat()}

def scorecard(db: Session, match_id: str) -> dict:
    balls = db.scalars(select(Ball).where(Ball.match_id==match_id, Ball.innings==1).order_by(Ball.seq)).all()
    runs = sum(b.runs+b.extras for b in balls)
    wickets = sum(b.wickets for b in balls)
    legal = sum(1 for b in balls if b.is_legal)
    return {"runs":runs,"wickets":wickets,"overs":f"{legal//6}.{legal%6}",
        "runRate":round(runs/(legal/6),2) if legal else 0.0,"legalBalls":legal}

def top_scorer(db: Session, match_id: str) -> dict | None:
    balls = db.scalars(select(Ball).where(Ball.match_id==match_id, Ball.innings==1).order_by(Ball.seq)).all()
    totals: dict[str,int] = {}
    for ball in balls:
        totals[ball.batter] = totals.get(ball.batter,0)+ball.runs
    if not totals: return None
    name,runs = max(totals.items(),key=lambda x:x[1])
    return {"name":name,"runs":runs}

async def groq_chat(system_prompt: str, user_prompt: str, timeout: float=6.0) -> str | None:
    if not settings.groq_api_key: return None
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post("https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization":"Bearer "+settings.groq_api_key},
                json={"model":settings.groq_model,"temperature":0.2,
                      "messages":[{"role":"system","content":system_prompt},{"role":"user","content":user_prompt}]})
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
    except (httpx.HTTPError,KeyError,IndexError,TypeError):
        return None

async def generate_commentary(ball_data: dict) -> str:
    result = await groq_chat("Write one concise cricket commentary sentence using only the supplied delivery facts. Do not invent context or statistics.",json.dumps(ball_data),4.0)
    if result: return result.splitlines()[0][:240]
    if ball_data["wickets"]: return f"Wicket! {ball_data['batter']} is out; {ball_data['bowler']} gets the breakthrough."
    return f"{ball_data['batter']} scores {ball_data['runs']+ball_data['extras']} run(s) from the delivery."

async def moderate_message(text: str) -> bool:
    result = await groq_chat("Moderate cricket fan chat. Reply exactly ALLOW or BLOCK. Block hate, harassment, threats, sexual content, slurs and targeted abuse. Allow sports banter.",text[:500],3.0)
    if result: return result.strip().upper().startswith("ALLOW")
    terms = {"fuck","shit","bitch","asshole","idiot"}
    return not bool(set(re.findall(r"[a-z']+",text.lower())) & terms)

async def grounded_answer(question: str, context: dict) -> str:
    q = question.lower()
    score = context["score"]
    scorer = context.get("topScorer")
    if "top scorer" in q or "most runs" in q:
        if not scorer:
            return "There is not enough stored ball data to identify a top scorer."
        fact = {"name": scorer["name"], "runs": scorer["runs"]}
        template = f"{scorer['name']} is currently the top scorer with {scorer['runs']} runs."
    elif "run rate" in q:
        fact = {"runRate": score["runRate"]}
        template = f"The stored run rate is {score['runRate']}."
    elif any(word in q for word in ("score", "runs", "wicket", "overs")):
        fact = {"runs": score["runs"], "wickets": score["wickets"], "overs": score["overs"]}
        template = f"The stored demo score is {score['runs']}/{score['wickets']} in {score['overs']} overs."
    else:
        return "I cannot answer that from the currently stored match data."

    # Ask the LLM to verbalize one precomputed fact. Fall back to the exact
    # server-generated answer if it adds unsupported numbers or names.
    result = await groq_chat(
        "Rewrite the supplied verified cricket fact as one short sentence. Preserve every value exactly. "
        "Do not add any player, number, event or statistic.",
        json.dumps(fact, ensure_ascii=False),
    )
    if result:
        numbers = re.findall(r"\\d+(?:\\.\\d+)?", result)
        allowed_numbers = set(re.findall(r"\\d+(?:\\.\\d+)?", json.dumps(fact)))
        names = [scorer["name"]] if "name" in fact else []
        contains_unknown_name = bool(names and scorer["name"].lower() not in result.lower())
        if all(number in allowed_numbers for number in numbers) and not contains_unknown_name:
            return result[:500]
    return template
