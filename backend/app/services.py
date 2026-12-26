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
    # Deterministic pre-filter runs before the optional LLM.
    tokens = set(re.findall(r"[a-z']+", text.lower()))
    blocked_terms = {"fuck", "fucking", "shit", "shitty", "bitch", "bastard", "asshole", "arsehole", "cunt", "whore", "slut", "dick", "prick", "motherfucker", "retard", "nigger", "faggot"}
    if tokens & blocked_terms:
        return False
    result = await groq_chat("You are a strict safety moderator for a public cricket fan chat. Reply exactly ALLOW or BLOCK. Block targeted insults, harassment, threats, hate, slurs and sexual abuse. Allow ordinary cricket banter.", text[:500], 3.0)
    if result:
        return result.strip().upper() == "ALLOW"
    return True

async def grounded_answer(question: str, context: dict) -> str:
    q = question.lower()
    score = context["score"]
    scorer = context.get("topScorer")
    asks_scorer = "top scorer" in q or "most runs" in q
    asks_rate = "run rate" in q or "runrate" in q
    asks_score = any(word in q for word in ("score", "runs", "wicket", "overs"))
    if not (asks_scorer or asks_rate or asks_score):
        return "I cannot answer that from the currently stored match data."
    fact = {}
    parts = []
    if asks_score:
        fact.update({"runs": score["runs"], "wickets": score["wickets"], "overs": score["overs"]})
        parts.append(f"The current score is {score['runs']}/{score['wickets']} in {score['overs']} overs")
    if asks_rate:
        fact["runRate"] = score["runRate"]
        parts.append(f"the run rate is {score['runRate']}")
    if asks_scorer:
        if scorer:
            fact.update({"topScorer": scorer["name"], "topScorerRuns": scorer["runs"]})
            parts.append(f"{scorer['name']} is the top scorer with {scorer['runs']} runs")
        else:
            parts.append("there is not enough stored ball data to identify a top scorer")
    template = "; ".join(parts) + "."
    if not fact:
        return template
    result = await groq_chat(
        "Rewrite the supplied verified cricket facts as one concise sentence. Preserve all values exactly and do not add names, numbers or statistics.",
        json.dumps(fact, ensure_ascii=False),
    )
    if result:
        numbers = re.findall(r"\d+(?:\.\d+)?", result)
        allowed_numbers = set(re.findall(r"\d+(?:\.\d+)?", json.dumps(fact)))
        known_names = [scorer["name"]] if asks_scorer and scorer else []
        has_unknown_name = any(name.lower() not in result.lower() for name in known_names)
        if all(number in allowed_numbers for number in numbers) and not has_unknown_name:
            return result[:500]
    return template
