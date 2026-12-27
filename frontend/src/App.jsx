import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, MessageCircle, Radio, Send, Trophy, Zap, RefreshCw, Play, Pause, RotateCcw, ShieldCheck } from "lucide-react";
const API = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
const MATCH_ID = "demo";
async function request(path, options = {}) {
  const response = await fetch(API + path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "Request failed (" + response.status + ")");
  return data;
}
export default function App() {
  const [balls,setBalls]=useState([]);
  const [realMatches,setRealMatches]=useState([]);
  const [selectedRealId,setSelectedRealId]=useState("");
  const [realError,setRealError]=useState("");
  const [score,setScore]=useState({runs:0,wickets:0,overs:"0.0",runRate:0,legalBalls:0});
  const [status,setStatus]=useState("Connecting");
  const [token,setToken]=useState(localStorage.getItem("krikbuzz_token")||"");
  const [user,setUser]=useState(null);
  const [email,setEmail]=useState(""); const [password,setPassword]=useState(""); const [name,setName]=useState("");
  const [authMode,setAuthMode]=useState("login"); const [chat,setChat]=useState([]); const [chatText,setChatText]=useState("");
  const [question,setQuestion]=useState(""); const [answer,setAnswer]=useState(""); const [bucket,setBucket]=useState("6-10");
  const [leaderboard,setLeaderboard]=useState([]); const [notice,setNotice]=useState(""); const [predictionPopup,setPredictionPopup]=useState(null);
  const pendingPredictionIds=useRef(new Set()); const seenPredictionIds=useRef(new Set());
  const lastSeq=useRef(0); const socketRef=useRef(null);
  const selectedReal=realMatches.find(m=>String(m.id)===String(selectedRealId))||null;
  const realScore=selectedReal?.score?.[selectedReal.score.length-1]||null;
  useEffect(()=>{let active=true;async function loadReal(){try{const responseData=await request("/api/cricket/matches");const rows=Array.isArray(responseData)?responseData:Array.isArray(responseData?.data)?responseData.data:[];const matches=rows.filter(m=>m&&m.id!=null).map(m=>({...m,id:String(m.id)}));if(active){setRealMatches(matches);setRealError(matches.length?"": "The provider returned no current matches.");setSelectedRealId(current=>current||String(matches.find(m=>m.matchStarted&&!m.matchEnded)?.id||matches[0]?.id||""));}}catch(e){if(active){setRealMatches([]);setRealError(e.message||"Unable to load match data.");}}}loadReal();const timer=setInterval(loadReal,60000);return()=>{active=false;clearInterval(timer);};},[]);
  const refreshScore=useCallback(async()=>{try{setScore(await request("/api/matches/"+MATCH_ID+"/score"));}catch(e){setNotice(e.message);}},[]);
  const addBall=useCallback(ball=>{if(!ball||!ball.seq||ball.seq<=lastSeq.current)return;lastSeq.current=ball.seq;setBalls(prev=>[...prev,ball].slice(-80));refreshScore();},[refreshScore]);
  useEffect(()=>{
    let stopped=false; let retryTimer;
    function connect(){
      if(stopped)return;
      const base=API?API.replace(/^http/,"ws"):((location.protocol==="https:"?"wss":"ws")+"://"+location.host);
      const socket=new WebSocket(base+"/ws?matchId="+MATCH_ID+"&since="+lastSeq.current); socketRef.current=socket;
      socket.onopen=()=>setStatus("Live");
      socket.onmessage=event=>{try{const m=JSON.parse(event.data);if(m.type==="match_reset"){lastSeq.current=0;setBalls([]);setChat([]);setAnswer("");refreshScore();}if(m.type==="ball")addBall(m);if(m.type==="commentary")setBalls(prev=>prev.map(b=>b.seq===m.seq?{...b,commentary:m.commentary}:b));if(m.type==="chat")setChat(prev=>[...prev.filter(x=>x.id!==m.id),m].slice(-100));}catch{/* replay repairs a sequence gap on reconnect */}};
      socket.onerror=()=>setStatus("Connection issue");
      socket.onclose=()=>{if(stopped)return;setStatus("Reconnecting");retryTimer=setTimeout(connect,2500);};
    }
    async function start(){try{const history=await request("/api/matches/"+MATCH_ID+"/balls?since=0");if(stopped)return;const all=(history.balls||[]).sort((a,b)=>a.seq-b.seq);const visible=all.slice(-80);setBalls(visible);lastSeq.current=visible.length?visible[visible.length-1].seq:0;await refreshScore();connect();}catch(e){setNotice(e.message);retryTimer=setTimeout(start,2500);}}
    start();return()=>{stopped=true;clearTimeout(retryTimer);socketRef.current?.close();};
  },[addBall,refreshScore]);
  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const results = await Promise.all([
          request("/api/matches/" + MATCH_ID + "/chat"),
          request("/api/matches/" + MATCH_ID + "/leaderboard"),
          token
            ? request("/api/matches/" + MATCH_ID + "/predictions/me", {
                headers: { Authorization: "Bearer " + token }
              })
            : Promise.resolve(null)
        ]);

        if (!active) return;
        setChat(results[0]);
        setLeaderboard(results[1]);

        if (results[2]) {
          for (const prediction of results[2]) {
            if (
              prediction.scored &&
              pendingPredictionIds.current.has(prediction.id) &&
              !seenPredictionIds.current.has(prediction.id)
            ) {
              seenPredictionIds.current.add(prediction.id);
              pendingPredictionIds.current.delete(prediction.id);
              setPredictionPopup({
                kind: prediction.points === 10 ? "success" : "result",
                title: prediction.points === 10 ? "Correct prediction!" : "Over completed",
                message:
                  prediction.points === 10
                    ? "Spot on! You earned 10 points."
                    : prediction.points === 3
                      ? "Not quite! Your prediction was close. You earned 3 points."
                      : "Not quite this time. You earned 0 points.",
                detail:
                  "Your pick: " + prediction.bucket +
                  " runs · Actual: " + prediction.actualBucket + " runs"
              });
            }
          }
        }
      } catch (error) {
        if (active) setNotice(error.message);
      }
    }

    load();
    const timer = setInterval(load, 3000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [token]);
  async function authenticate(e){e.preventDefault();try{const endpoint=authMode==="signup"?"signup":"login";const body=authMode==="signup"?{email,password,name}:{email,password};const data=await request("/api/auth/"+endpoint,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});localStorage.setItem("krikbuzz_token",data.token);setToken(data.token);setUser(data.user);setNotice("");}catch(err){setNotice(err.message);}}
  function logout(){localStorage.removeItem("krikbuzz_token");setToken("");setUser(null);}
  async function sendChat(e){e.preventDefault();if(!chatText.trim())return;try{const d=await request("/api/matches/"+MATCH_ID+"/chat",{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+token},body:JSON.stringify({text:chatText})});setChat(p=>[...p.filter(x=>x.id!==d.id),d].slice(-100));setChatText("");}catch(err){setNotice(err.message);}}
  async function submitPrediction(){try{const over=Math.floor((score.legalBalls||0)/6);const data=await request("/api/matches/"+MATCH_ID+"/predictions",{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+token},body:JSON.stringify({innings:1,over,bucket})});pendingPredictionIds.current.add(data.prediction.id);setPredictionPopup({kind:"success",title:"Prediction submitted!",message:"Your prediction has been locked successfully.",detail:"You picked "+bucket+" runs for over "+(over+1)+"."});}catch(err){setPredictionPopup({kind:"error",title:"Prediction not submitted",message:err.message,detail:"Please check the current over and try again."});}}
  async function askMatch(e){e.preventDefault();try{const d=await request("/api/matches/"+MATCH_ID+"/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question})});setAnswer(d.answer);}catch(err){setNotice(err.message);}}
  async function adminAction(action){
    const paths={
      simulate:"/api/matches/"+MATCH_ID+"/simulate",
      pause:"/api/admin/matches/"+MATCH_ID+"/stop",
      resume:"/api/admin/matches/"+MATCH_ID+"/resume",
      reset:"/api/admin/matches/"+MATCH_ID+"/reset"
    };
    try{
      const data=await request(paths[action],{method:"POST",headers:{Authorization:"Bearer "+token}});
      setNotice(data.message||"Action completed: "+action);
      if(action==="reset"){
        lastSeq.current=0;setBalls([]);setChat([]);setAnswer("");await refreshScore();
      }
    }catch(err){setNotice(err.message);}
  }
  const recent=[...balls].slice(-12).reverse();
  return <div className="app-shell"><header className="topbar"><a className="brand" href="#"><span className="brand-mark">K</span><span>krik<span className="brand-accent">buzz</span><small>LIVE MATCH CENTRE</small></span></a><div className={"live-pill "+(status==="Live"?"is-live":"")}><span className="pulse"/>{status}</div></header>
  <main className="layout"><section className="main-column"><div className="eyebrow"><Radio size={14}/> LIVE CRICKET DATA <span>·</span> CRICKETDATA</div>
  <section className="panel"><div className="panel-title"><div><Activity size={17}/><h2>Select a live match</h2></div><span className="muted">{realMatches.length} MATCHES</span></div><select className="match-select" value={selectedRealId} onChange={e=>setSelectedRealId(e.target.value)}><option value="">Choose a match</option>{realMatches.map(m=><option key={m.id} value={m.id}>{m.name} · {m.status}</option>)}</select>{realError&&<p className="muted">Live data unavailable: {realError}</p>}</section>
  <section className="score-card"><div className="score-heading"><div><span className="muted">{selectedReal?.matchType?.toUpperCase()||"MATCH"} · {selectedReal?.venue||"Venue unavailable"}</span><h1>{selectedReal?.teams?.join(" vs ")||"Select a match"}</h1></div><span className="innings-tag">{selectedReal?.status||"Awaiting selection"}</span></div>{selectedReal?.score?.length?selectedReal.score.map((s,i)=><div className="score-line" key={i}><strong>{s.r}<small>/{s.w}</small></strong><span className="overs">{s.o} <small>OVERS · {s.inning}</small></span></div>):<p className="muted">No score available for this match yet.</p>}<div className="score-meta"><span>Match date <b>{selectedReal?.date||"—"}</b></span><span>Venue <b>{selectedReal?.venue||"—"}</b></span><span>Data <b>Provider score</b></span></div></section>
  <section className="panel"><div className="panel-title"><div><Activity size={17}/><h2>Ball-by-ball</h2></div><span className="muted">DEMO FEED ONLY</span></div><p className="muted">Real ball-by-ball commentary is not available for this selected match from the current provider response.</p><div className="ball-strip">{recent.slice(0,10).map(b=><span key={b.seq} className={"ball-chip "+(b.wickets?"wicket":b.runs>=4?"boundary":"")}>{b.wickets?"W":b.runs+(b.extras?"+"+b.extras+"E":"")}</span>)}</div><div className="feed">{recent.map(b=><article className="delivery" key={b.seq}><div className="delivery-number">{b.over}.{b.ball}</div><div className="delivery-body"><b>{b.batter} · {b.bowler}</b><p>{b.commentary||(b.wickets?"Wicket!":(b.runs+b.extras)+" run(s) from the delivery.")}</p></div><strong className="delivery-runs">{b.wickets?"W":b.runs+(b.extras?"+"+b.extras:"")}</strong></article>)}</div>{balls.length===0&&<p className="empty"><RefreshCw size={15}/> Waiting for the first delivery…</p>}</section>
  <section className="panel ask-panel"><div className="panel-title"><div><Zap size={17}/><h2>Ask the match</h2></div><span className="ai-tag">AI · GROUNDED IN MATCH DATA</span></div><form onSubmit={askMatch} className="ask-form"><input value={question} onChange={e=>setQuestion(e.target.value)} placeholder="Who is the top scorer? What's the current run rate?" aria-label="Ask the match"/><button>Ask</button></form>{answer&&<p className="answer" role="status">{answer}</p>}</section></section>
  <aside className="side-column">{!token?<section className="panel auth-panel"><div className="panel-title"><h2>{authMode==="signup"?"Join the fans":"Welcome back"}</h2></div><form onSubmit={authenticate} className="stack-form">{authMode==="signup"&&<input value={name} onChange={e=>setName(e.target.value)} placeholder="Your name" aria-label="Name" required/>}<input type="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="Email address" aria-label="Email address" required/><input type="password" value={password} onChange={e=>setPassword(e.target.value)} placeholder="Password (8+ characters)" aria-label="Password" minLength={8} required/><button>{authMode==="signup"?"Create account":"Log in"}</button></form><button className="text-button" onClick={()=>setAuthMode(authMode==="signup"?"login":"signup")}>{authMode==="signup"?"Already a fan? Log in":"New here? Create an account"}</button></section>:<section className="panel auth-panel"><div className="panel-title"><h2>Welcome, {user?.name||"fan"}</h2></div><p className="muted">
  {user?.role === "admin"
    ? "Your admin account is active."
    : "Your fan account is active."}
</p>{user?.role==="admin"&&<div className="admin-panel">
  <div className="admin-panel-heading"><span className="admin-icon"><ShieldCheck size={16}/></span><div><b>Match controls</b><small>ADMINISTRATOR TOOLS</small></div></div>
  <button className="admin-action admin-action-primary" type="button" onClick={()=>adminAction("simulate")}><Play size={15} fill="currentColor"/><span><b>Simulate ball</b><small>Add one delivery to the live feed</small></span></button>
  <div className="admin-action-row">
    <button className="admin-action admin-action-muted" type="button" onClick={()=>adminAction("pause")}><Pause size={15}/><span><b>Pause match</b></span></button>
    <button className="admin-action admin-action-resume" type="button" onClick={()=>adminAction("resume")}><Play size={15}/><span><b>Resume match</b></span></button>
    <button className="admin-action admin-action-danger" type="button" onClick={()=>adminAction("reset")}><RotateCcw size={15}/><span><b>Reset</b></span></button>
  </div>
</div>}<button className="secondary-button" onClick={logout}>Log out</button></section>}
  <section className="panel prediction-panel"><div className="panel-title"><div><Trophy size={17}/><h2>Predict the over</h2></div></div><p className="muted">How many runs in the upcoming over?</p><div className="bucket-options">{["0-5","6-10","11+"].map(x=><button type="button" key={x} className={bucket===x?"selected":""} onClick={()=>setBucket(x)}>{x}</button>)}</div><button className="full-button" disabled={!token} onClick={submitPrediction}>{token?"Lock my prediction":"Log in to predict"}</button></section>
  <section className="panel leaderboard-panel"><div className="panel-title"><div><Trophy size={17}/><h2>Leaderboard</h2></div></div><div className="leaderboard">{leaderboard.slice(0,8).map((x,i)=><div className="leader-row" key={x.name}><span>{i+1}. {x.name}</span><b>{x.points} pts</b></div>)}{leaderboard.length===0&&<p className="muted">Predictions will appear here.</p>}</div></section>
  <section className="panel chat-panel"><div className="panel-title"><div><MessageCircle size={17}/><h2>Fan chat</h2></div><span className="muted">LIVE</span></div><div className="chat-list">{chat.slice(-12).map((x,i)=><p key={x.id||i}><b>{x.user||"Fan"}</b> {x.text}</p>)}{chat.length===0&&<p className="muted">Be the first to start the conversation.</p>}</div><form onSubmit={sendChat} className="chat-form"><input value={chatText} onChange={e=>setChatText(e.target.value)} placeholder={token?"Say something…":"Log in to chat"} aria-label="Fan chat message" disabled={!token}/><button disabled={!token} aria-label="Send message"><Send size={15}/></button></form></section></aside></main>
  {notice&&<div className="toast" role="status" onClick={()=>setNotice("")}>{notice} <button aria-label="Dismiss">×</button></div>}{predictionPopup&&<div className="prediction-modal-backdrop" role="presentation"><section className={"prediction-modal "+predictionPopup.kind} role="dialog" aria-modal="true" aria-labelledby="prediction-modal-title"><div className="prediction-modal-mark">{predictionPopup.kind==="success"?"✓":predictionPopup.kind==="error"?"!":"★"}</div><h2 id="prediction-modal-title">{predictionPopup.title}</h2><p>{predictionPopup.message}</p>{predictionPopup.detail&&<small>{predictionPopup.detail}</small>}<button type="button" onClick={()=>setPredictionPopup(null)}>Got it</button></section></div>}<footer>KRIKBUZZ LIVE · REAL MATCH SCORES · FAN EXPERIENCE</footer></div>;
}
