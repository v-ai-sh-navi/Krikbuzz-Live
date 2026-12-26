import asyncio, logging, random
from sqlalchemy import func, select
from app.config import get_settings
from app.database import SessionLocal
from app.models import Ball, Match, Prediction
from app.realtime import hub
from app.services import ball_to_dict, generate_commentary

logger=logging.getLogger(__name__)
settings=get_settings()
BATTERS=["A. Sharma","V. Kohli","S. Iyer","K. Rahul","H. Pandya"]
BOWLERS=["J. Bumrah","M. Siraj","R. Jadeja","K. Yadav"]

def bucket_for_runs(runs:int)->str:
    return "0-5" if runs<=5 else "6-10" if runs<=10 else "11+"

def settle_over(db,match_id:str,innings:int,over_number:int)->None:
    deliveries=db.scalars(select(Ball).where(Ball.match_id==match_id,Ball.innings==innings,Ball.over_number==over_number)).all()
    actual=bucket_for_runs(sum(b.runs+b.extras for b in deliveries))
    choices=["0-5","6-10","11+"]
    actual_index=choices.index(actual)
    predictions=db.scalars(select(Prediction).where(Prediction.match_id==match_id,Prediction.innings==innings,
        Prediction.over_number==over_number,Prediction.scored.is_(False))).all()
    for p in predictions:
        distance=abs(choices.index(p.bucket)-actual_index)
        p.points=10 if distance==0 else 3 if distance==1 else 0
        p.scored=True

async def attach_commentary(seq:int,payload:dict)->None:
    commentary=await generate_commentary(payload)
    with SessionLocal() as db:
        ball=db.scalar(select(Ball).where(Ball.match_id==payload["matchId"],Ball.seq==seq))
        if ball is not None:
            ball.commentary=commentary
            db.commit()
    await hub.broadcast(payload["matchId"],{"type":"commentary","seq":seq,"commentary":commentary})

async def simulate_forever()->None:
    while True:
        try:
            async with hub.lock_for("demo"):
                with SessionLocal() as db:
                    match=db.get(Match,"demo")
                    if match is None or match.status != "live":
                        payload=None
                    else:
                        last_seq=db.scalar(select(func.max(Ball.seq)).where(Ball.match_id=="demo")) or 0
                        legal=db.scalar(select(func.count(Ball.id)).where(Ball.match_id=="demo",Ball.innings==1,Ball.is_legal.is_(True))) or 0
                        over_number,ball_in_over=divmod(legal,6)
                        is_legal=random.random()>0.05
                        runs=random.choices([0,1,2,3,4,6],weights=[34,36,12,2,12,4])[0]
                        ball=Ball(match_id="demo",seq=last_seq+1,innings=1,over_number=over_number,
                            ball_in_over=ball_in_over+1,runs=runs,wickets=1 if random.random()<0.035 else 0,
                            extras=0 if is_legal else 1,is_legal=is_legal,batter=random.choice(BATTERS),bowler=random.choice(BOWLERS))
                        db.add(ball); db.flush()
                        payload=ball_to_dict(ball)
                        if is_legal and ball_in_over==5: settle_over(db,"demo",1,over_number)
                        db.commit()
                if payload: await hub.broadcast_unlocked("demo",payload)
            if payload: asyncio.create_task(attach_commentary(payload["seq"],payload))
        except asyncio.CancelledError: raise
        except Exception: logger.exception("Demo simulator iteration failed")
        await asyncio.sleep(max(1.0,settings.simulator_interval_seconds))
