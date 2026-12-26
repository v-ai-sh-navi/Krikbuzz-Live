import asyncio
from collections import defaultdict, deque
from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine, get_db
from app.models import Ball, ChatMessage, Match, Prediction, User
from app.realtime import hub
from app.schemas import AskRequest, ChatRequest, LoginRequest, PredictionRequest, SignupRequest
from app.security import create_access_token, get_current_user, hash_password, require_admin, verify_password
from app.services import ball_to_dict, scorecard
from app.simulator import simulate_forever

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
_chat_rate: dict[int, deque[float]] = defaultdict(deque)


@app.on_event("startup")
async def startup() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.get(Match, "demo") is None:
            db.add(Match(id="demo", title="Krikbuzz Demo Match", status="live"))
        admin_email = settings.admin_email.lower()
        if db.scalar(select(User).where(User.email == admin_email)) is None:
            db.add(User(email=admin_email, name="Demo Admin", password_hash=hash_password("ChangeMe123!"), role="admin"))
        db.commit()
    app.state.simulator_task = asyncio.create_task(simulate_forever())


@app.on_event("shutdown")
async def shutdown() -> None:
    task = getattr(app.state, "simulator_task", None)
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/auth/signup")
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> dict:
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(email=email, name=payload.name.strip(), password_hash=hash_password(payload.password), role="fan")
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_access_token(user), "user": {"id": user.id, "email": user.email, "name": user.name, "role": user.role}}


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"token": create_access_token(user), "user": {"id": user.id, "email": user.email, "name": user.name, "role": user.role}}


@app.get("/api/matches")
def matches(db: Session = Depends(get_db)) -> list[dict]:
    records = db.scalars(select(Match)).all()
    return [{"id": m.id, "title": m.title, "status": m.status, "score": scorecard(db, m.id)} for m in records]


@app.get("/api/matches/{match_id}/balls")
def get_balls(match_id: str, since: int = Query(default=0, ge=0), db: Session = Depends(get_db)) -> dict:
    if not db.get(Match, match_id):
        raise HTTPException(status_code=404, detail="Match not found")
    balls = db.scalars(select(Ball).where(Ball.match_id == match_id, Ball.seq > since).order_by(Ball.seq)).all()
    return {"balls": [ball_to_dict(ball) for ball in balls]}


@app.post("/api/matches/{match_id}/predictions")
def create_prediction(match_id: str, payload: PredictionRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not db.get(Match, match_id):
        raise HTTPException(status_code=404, detail="Match not found")
    if payload.bucket not in {"0-5", "6-10", "11+"}:
        raise HTTPException(status_code=422, detail="Bucket must be 0-5, 6-10, or 11+")
    legal = db.scalar(select(func.count(Ball.id)).where(Ball.match_id == match_id, Ball.innings == payload.innings, Ball.over_number == payload.over, Ball.is_legal.is_(True))) or 0
    if legal >= 6:
        raise HTTPException(status_code=409, detail="Predictions for this over are locked")
    prediction = Prediction(match_id=match_id, user_id=user.id, innings=payload.innings, over_number=payload.over, bucket=payload.bucket)
    db.add(prediction)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="You have already predicted for this over")
    return {"status": "accepted", "prediction": {"innings": payload.innings, "over": payload.over, "bucket": payload.bucket}}


@app.get("/api/matches/{match_id}/leaderboard")
def leaderboard(match_id: str, db: Session = Depends(get_db)) -> list[dict]:
    if not db.get(Match, match_id):
        raise HTTPException(status_code=404, detail="Match not found")
    rows = db.execute(
        select(User.name, func.sum(Prediction.points).label("points"))
        .join(Prediction, Prediction.user_id == User.id)
        .where(Prediction.match_id == match_id)
        .group_by(User.id, User.name).order_by(desc("points"))
    ).all()
    return [{"name": name, "points": points or 0} for name, points in rows]


@app.post("/api/matches/{match_id}/chat")
async def send_chat(match_id: str, payload: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not db.get(Match, match_id):
        raise HTTPException(status_code=404, detail="Match not found")
    now = asyncio.get_running_loop().time()
    window = _chat_rate[user.id]
    while window and now - window[0] > 10:
        window.popleft()
    if len(window) >= 5:
        raise HTTPException(status_code=429, detail="Rate limit: 5 messages per 10 seconds")
    window.append(now)
    text = payload.text.strip()
    # Conservative baseline moderation; replace/extend with provider moderation as configured.
    blocked = {"abuseword1", "abuseword2"}
    if any(word in text.lower().split() for word in blocked):
        raise HTTPException(status_code=422, detail="Message blocked by moderation")
    message = ChatMessage(match_id=match_id, user_id=user.id, text=text)
    db.add(message)
    db.commit()
    db.refresh(message)
    result = {"type": "chat", "id": message.id, "user": user.name, "text": message.text, "createdAt": message.created_at.isoformat()}
    await hub.broadcast(match_id, result)
    return result


@app.get("/api/matches/{match_id}/chat")
def chat_history(match_id: str, db: Session = Depends(get_db)) -> list[dict]:
    records = db.execute(select(ChatMessage, User.name).join(User, User.id == ChatMessage.user_id).where(ChatMessage.match_id == match_id).order_by(ChatMessage.id.desc()).limit(100)).all()
    return [{"id": m.id, "user": name, "text": m.text, "createdAt": m.created_at.isoformat()} for m, name in reversed(records)]


@app.post("/api/matches/{match_id}/ask")
async def ask_match(match_id: str, payload: AskRequest, db: Session = Depends(get_db)) -> dict:
    if not db.get(Match, match_id):
        raise HTTPException(status_code=404, detail="Match not found")
    stats = scorecard(db, match_id)
    balls = db.scalars(select(Ball).where(Ball.match_id == match_id, Ball.innings == 1).order_by(Ball.seq)).all()
    question = payload.question.lower()
    if "top scorer" in question or "most runs" in question:
        totals: dict[str, int] = {}
        for ball in balls:
            totals[ball.batter] = totals.get(ball.batter, 0) + ball.runs
        if not totals:
            answer = "There is not enough ball data yet to identify a top scorer."
        else:
            name, runs = max(totals.items(), key=lambda item: item[1])
            answer = f"{name} is currently the top scorer with {runs} runs in the stored demo data."
    elif "score" in question or "runs" in question:
        answer = f"The stored demo score is {stats['runs']} runs for {stats['wickets']} wickets in {stats['overs']} overs."
    elif "run rate" in question:
        answer = f"The stored run rate is {stats['runRate']}."
    else:
        answer = "I cannot answer that from the currently stored match data."
    return {"answer": answer}


@app.post("/api/matches/{match_id}/simulate")
def simulate_once(match_id: str, user: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    if not db.get(Match, match_id):
        raise HTTPException(status_code=404, detail="Match not found")
    last_seq = db.scalar(select(func.max(Ball.seq)).where(Ball.match_id == match_id)) or 0
    ball = Ball(match_id=match_id, seq=last_seq + 1, innings=1, over_number=0, ball_in_over=1, runs=1, is_legal=True)
    db.add(ball)
    db.commit()
    db.refresh(ball)
    return ball_to_dict(ball)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, matchId: str = Query(default="demo"), since: int = Query(default=0, ge=0)) -> None:
    # Replay is sent before registration to avoid sending newer live messages ahead of replay.
    await websocket.accept()
    with SessionLocal() as db:
        if not db.get(Match, matchId):
            await websocket.close(code=1008, reason="Match not found")
            return
        missed = db.scalars(select(Ball).where(Ball.match_id == matchId, Ball.seq > since).order_by(Ball.seq)).all()
        for ball in missed:
            await websocket.send_json(ball_to_dict(ball))
    await hub.connect_accepted(matchId, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await hub.disconnect(matchId, websocket)


@app.get("/api/matches/{match_id}/score")
def get_score(match_id: str, db: Session = Depends(get_db)) -> dict:
    if not db.get(Match, match_id):
        raise HTTPException(status_code=404, detail="Match not found")
    return scorecard(db, match_id)
