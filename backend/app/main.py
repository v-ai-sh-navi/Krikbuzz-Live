import asyncio, logging, time
from collections import defaultdict,deque
from contextlib import asynccontextmanager
from fastapi import Depends,FastAPI,HTTPException,Query,WebSocket,WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import desc,func,select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import Base,SessionLocal,engine,get_db
from app.models import Ball,ChatMessage,Match,Prediction,User
from app.realtime import hub
from app.schemas import AskRequest,ChatRequest,LoginRequest,PredictionRequest,SignupRequest
from app.security import create_access_token,get_current_user,hash_password,require_admin,verify_password
from app.services import ball_to_dict,grounded_answer,moderate_message,scorecard,top_scorer
from app.simulator import simulate_forever
from app.cricket_provider import current_matches, match_info

logger=logging.getLogger(__name__)
settings=get_settings()
chat_rate:dict[int,deque[float]]=defaultdict(deque)

@asynccontextmanager
async def lifespan(app:FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.get(Match,"demo") is None: db.add(Match(id="demo",title="India vs World XI",status="live"))
        if settings.admin_email and settings.admin_password:
            email=settings.admin_email.lower()
            if db.scalar(select(User).where(User.email==email)) is None:
                db.add(User(email=email,name="Demo Admin",password_hash=hash_password(settings.admin_password),role="admin"))
        db.commit()
    task=asyncio.create_task(simulate_forever())
    app.state.simulator_task=task
    yield
    task.cancel()
    try: await task
    except asyncio.CancelledError: pass

app=FastAPI(title=settings.app_name,version="0.2.0",lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=settings.cors_origin_list,allow_origin_regex=r"https://.*\.app\.github\.dev",allow_credentials=True,allow_methods=["*"],allow_headers=["*"])

@app.get("/api/health")
def health()->dict: return {"status":"ok"}

def user_payload(user:User)->dict:
    return {"id":user.id,"email":user.email,"name":user.name,"role":user.role}

@app.post("/api/auth/signup")
def signup(payload:SignupRequest,db:Session=Depends(get_db))->dict:
    email=str(payload.email).lower()
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"Email already registered")
    user=User(email=email,name=payload.name.strip(),password_hash=hash_password(payload.password),role="fan")
    db.add(user)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Email already registered")
    db.refresh(user)
    return {"token":create_access_token(user),"user":user_payload(user)}

@app.post("/api/auth/login")
def login(payload:LoginRequest,db:Session=Depends(get_db))->dict:
    user=db.scalar(select(User).where(User.email==str(payload.email).lower()))
    if not user or not verify_password(payload.password,user.password_hash): raise HTTPException(401,"Invalid email or password")
    return {"token":create_access_token(user),"user":user_payload(user)}

@app.get("/api/cricket/matches")
async def cricket_matches()->list[dict]:
    """Return current matches supplied by CricketData."""
    return await current_matches()

@app.get("/api/cricket/matches/{provider_match_id}")
async def cricket_match_detail(provider_match_id:str)->dict:
    """Return provider match summary and innings scores."""
    return await match_info(provider_match_id)

@app.get("/api/matches")
def matches(db:Session=Depends(get_db))->list[dict]:
    return [{"id":m.id,"title":m.title,"status":m.status,"score":scorecard(db,m.id)} for m in db.scalars(select(Match)).all()]

@app.get("/api/matches/{match_id}/balls")
def get_balls(match_id:str,since:int=Query(0,ge=0),db:Session=Depends(get_db))->dict:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    rows=db.scalars(select(Ball).where(Ball.match_id==match_id,Ball.seq>since).order_by(Ball.seq)).all()
    return {"balls":[ball_to_dict(b) for b in rows]}

@app.get("/api/matches/{match_id}/score")
def get_score(match_id:str,db:Session=Depends(get_db))->dict:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    return scorecard(db,match_id)

@app.post("/api/matches/{match_id}/predictions")
def create_prediction(match_id:str,payload:PredictionRequest,user:User=Depends(get_current_user),db:Session=Depends(get_db))->dict:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    if payload.bucket not in {"0-5","6-10","11+"}: raise HTTPException(422,"Invalid bucket")
    legal=db.scalar(select(func.count(Ball.id)).where(Ball.match_id==match_id,Ball.innings==payload.innings,Ball.is_legal.is_(True))) or 0
    current_over=legal//6
    started=db.scalar(select(func.count(Ball.id)).where(Ball.match_id==match_id,Ball.innings==payload.innings,Ball.over_number==payload.over)) or 0
    if payload.over!=current_over or started: raise HTTPException(409,"Predictions lock when the over starts")
    prediction=Prediction(match_id=match_id,user_id=user.id,innings=payload.innings,over_number=payload.over,bucket=payload.bucket)
    db.add(prediction)
    try:
        db.commit()
        db.refresh(prediction)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"You have already predicted for this over")
    return {"status":"accepted","prediction":{"id":prediction.id,"innings":payload.innings,"over":payload.over,"bucket":payload.bucket}}

@app.get("/api/matches/{match_id}/predictions/me")
def my_predictions(match_id:str,user:User=Depends(get_current_user),db:Session=Depends(get_db))->list[dict]:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    rows=db.scalars(select(Prediction).where(Prediction.match_id==match_id,Prediction.user_id==user.id)
        .order_by(desc(Prediction.id)).limit(30)).all()
    results=[]
    for prediction in rows:
        actual_bucket=None
        if prediction.scored:
            deliveries=db.scalars(select(Ball).where(Ball.match_id==match_id,Ball.innings==prediction.innings,
                Ball.over_number==prediction.over_number)).all()
            total=sum(ball.runs+ball.extras for ball in deliveries)
            actual_bucket="0-5" if total<=5 else "6-10" if total<=10 else "11+"
        results.append({"id":prediction.id,"innings":prediction.innings,"over":prediction.over_number,
            "bucket":prediction.bucket,"points":prediction.points,"scored":prediction.scored,
            "actualBucket":actual_bucket})
    return results


@app.get("/api/matches/{match_id}/leaderboard")
def leaderboard(match_id:str,db:Session=Depends(get_db))->list[dict]:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    rows=db.execute(select(User.name,func.coalesce(func.sum(Prediction.points),0).label("points"))
        .join(Prediction,Prediction.user_id==User.id).where(Prediction.match_id==match_id)
        .group_by(User.id,User.name).order_by(desc("points"),User.name)).all()
    return [{"name":name,"points":points} for name,points in rows]

@app.get("/api/matches/{match_id}/chat")
def chat_history(match_id:str,db:Session=Depends(get_db))->list[dict]:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    rows=db.execute(select(ChatMessage,User.name).join(User,User.id==ChatMessage.user_id)
        .where(ChatMessage.match_id==match_id).order_by(ChatMessage.id.desc()).limit(100)).all()
    return [{"id":m.id,"user":name,"text":m.text,"createdAt":m.created_at.isoformat()} for m,name in reversed(rows)]

@app.post("/api/matches/{match_id}/chat")
async def send_chat(match_id:str,payload:ChatRequest,user:User=Depends(get_current_user),db:Session=Depends(get_db))->dict:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    now=time.monotonic(); window=chat_rate[user.id]
    while window and now-window[0]>10: window.popleft()
    if len(window)>=5: raise HTTPException(429,"Rate limit: 5 messages per 10 seconds")
    text=payload.text.strip()
    if not text: raise HTTPException(422,"Message cannot be empty")
    # Reserve this rate-limit slot before awaiting the moderation provider so
    # simultaneous requests cannot all pass the same 10-second window.
    window.append(now)
    if not await moderate_message(text):
        window.pop()
        raise HTTPException(422,"Message blocked by moderation")
    message=ChatMessage(match_id=match_id,user_id=user.id,text=text)
    db.add(message); db.commit(); db.refresh(message)
    result={"type":"chat","id":message.id,"user":user.name,"text":message.text,"createdAt":message.created_at.isoformat()}
    await hub.broadcast(match_id,result)
    return result

@app.post("/api/matches/{match_id}/ask")
async def ask_match(match_id:str,payload:AskRequest,db:Session=Depends(get_db))->dict:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    context={"score":scorecard(db,match_id),"topScorer":top_scorer(db,match_id)}
    return {"answer":await grounded_answer(payload.question,context)}

@app.post("/api/admin/matches/{match_id}/stop")
def stop_match(match_id:str,user:User=Depends(require_admin),db:Session=Depends(get_db))->dict:
    match=db.get(Match,match_id)
    if not match: raise HTTPException(404,"Match not found")
    match.status="paused"
    db.commit()
    return {"status":"paused","matchId":match_id}

@app.post("/api/admin/matches/{match_id}/resume")
def resume_match(match_id:str,user:User=Depends(require_admin),db:Session=Depends(get_db))->dict:
    match=db.get(Match,match_id)
    if not match: raise HTTPException(404,"Match not found")
    match.status="live"
    db.commit()
    return {"status":"live","matchId":match_id}

@app.post("/api/admin/matches/{match_id}/reset")
async def reset_match(match_id:str,user:User=Depends(require_admin),db:Session=Depends(get_db))->dict:
    match=db.get(Match,match_id)
    if not match: raise HTTPException(404,"Match not found")
    async with hub.lock_for(match_id):
        db.query(Prediction).filter(Prediction.match_id==match_id).delete(synchronize_session=False)
        db.query(ChatMessage).filter(ChatMessage.match_id==match_id).delete(synchronize_session=False)
        db.query(Ball).filter(Ball.match_id==match_id).delete(synchronize_session=False)
        match.status="live"
        db.commit()
        await hub.broadcast_unlocked(match_id,{"type":"match_reset","matchId":match_id})
    return {"status":"reset","matchId":match_id,"message":"Match data reset; accounts were preserved."}

@app.post("/api/matches/{match_id}/simulate")
async def simulate_once(match_id:str,user:User=Depends(require_admin),db:Session=Depends(get_db))->dict:
    if not db.get(Match,match_id): raise HTTPException(404,"Match not found")
    async with hub.lock_for(match_id):
        seq=db.scalar(select(func.max(Ball.seq)).where(Ball.match_id==match_id)) or 0
        legal=db.scalar(select(func.count(Ball.id)).where(Ball.match_id==match_id,Ball.is_legal.is_(True))) or 0
        over_number,ball_in_over=divmod(legal,6)
        ball=Ball(match_id=match_id,seq=seq+1,innings=1,over_number=over_number,ball_in_over=ball_in_over+1,
            runs=1,wickets=0,extras=0,is_legal=True,batter="Admin Simulator",bowler="Demo Bowler")
        db.add(ball); db.commit(); db.refresh(ball)
        payload=ball_to_dict(ball)
        await hub.broadcast_unlocked(match_id,payload)
    return payload

@app.websocket("/ws")
async def websocket_endpoint(websocket:WebSocket,matchId:str=Query("demo"),since:int=Query(0,ge=0))->None:
    lock=hub.lock_for(matchId)
    async with lock:
        await websocket.accept()
        with SessionLocal() as db:
            if not db.get(Match,matchId):
                await websocket.close(code=1008,reason="Match not found")
                return
            missed=db.scalars(select(Ball).where(Ball.match_id==matchId,Ball.seq>since).order_by(Ball.seq)).all()
            for ball in missed: await websocket.send_json(ball_to_dict(ball))
        hub.add_unlocked(matchId,websocket)
    try:
        while True: await websocket.receive_text()
    except WebSocketDisconnect:
        async with lock: hub.remove_unlocked(matchId,websocket)
