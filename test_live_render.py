#!/usr/bin/env python3
"""Checks for live.py: every size and state fits, hover areas sit on real tiles, keys and pointer parse,
and how many rows are rewritten a frame. Run: python3 test_live_render.py"""
import sys,time,re,io,random,datetime as D; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__))); import live as L
W=lambda r: len(re.sub(r"\x1b\[[0-9;]*m","",r))
u=L.Usage(start=False)
def mk(state="writing",speed=180,t=None,eng="basalt"):
    l=L.Live(start=False); l.engine,l.ctx_max=eng,262144; l.gpu=dict(used=7050,total=8151,temp=62,power=94); l.ram=dict(used=40,total=125)
    l.d.update(state=state,speed=speed if state=="writing" else 0,read_speed=8000 if state=="reading" else 0,ctx=85513,prompt=85270,done=40000,reused=84000,first=.8,written=1200,accept=.8,queue=1,total_read=9e6,total_cached=8e6,total_written=1e5)
    n=t or time.time(); [l.hist.append((n-60+i/2,l.d["speed"]*random.uniform(.9,1.1),l.d["read_speed"])) for i in range(120)]; return l
# 1. every size, every state, chooser and hover: exact width and height, no crash
n=0
c=L.Chooser(); c.show()
for w,h in [(200,50),(160,45),(123,36),(122,37),(122,36),(100,30),(96,24),(80,24),(80,60),(70,18),(60,20),(50,16),(40,12),(30,6),(25,5),(20,3)]:
    for st in("writing","reading","idle","offline"):
        for ch in(None,c):
            s=L.build(mk(st),u,w,h,ch); r=s.rows(); assert len(r)==h and all(W(x)==w for x in r),(w,h,st); n+=1
        for a in s.hot[:0] or L.build(mk(st),u,w,h).hot[::7]:
            r=L.build(mk(st),u,w,h,None,(a[0],a[1])).rows(); assert len(r)==h and all(W(x)==w for x in r); n+=1
print("sizes ok",n)
# 2. every hover area lights only its own tile and names the right day
s=L.build(mk(),u,122,37); seen=0
for x,y,w,h,tip,m in s.hot:
    if callable(tip): assert s.ch[m[1]+m[3]-1][m[0]] in "░▒▓█▁▂▃▄▅▆▇·" ,(m,s.ch[m[1]][m[0]]); seen+=1
print("hover areas on real tiles",seen)
# 2a. no text is ever drawn over other text, at any size or state (this caught the totals added on 24 Dec 2026)
_put=L.Screen.put
def strict(self,x,y,text,style="",width=None):
    if width is not None: text=text[:width-1]+"…" if len(text)>width>0 else text
    for i,ch in enumerate(text):
        if ch!=" " and 0<=y<self.h:
            assert 0<=x+i<self.w,("off the edge",self.w,self.h,text); old=self.ch[y][x+i]
            assert old in " ─" or ch in "╭╮╰╯│─" and old==ch,("drawn over",old,text,self.w,self.h)
    _put(self,x,y,text,style)
L.Screen.put=strict
for W1 in(200,160,123,122,110,100,96,80,70,60):
    for H1 in(50,45,37,36,30,24):
        for eng in("basalt","extensa","llamacpp"):
            for hour in(0,7,13,20,23): L.build(mk("writing",eng=eng),u,W1,H1,now=D.datetime(2026,12,24,hour,13).timestamp())
L.Screen.put=_put; print("no text over text")
# 2b. a hover box never covers what it explains, and says so for every area at your usual window size
n=0
for W1,H1 in((122,37),(160,45),(80,60)):
    base=L.build(mk(),u,W1,H1,now=1e9*1.8)
    for x,y,w,h,tip,m in base.hot:
        q=L.Screen(W1,H1); q.hot=[(x,y,w,h,tip,m)]; q.hover(x,y); m=m if m[2] else (x,y,w,h); n+=1
        assert all(q.ch[r][c]==" " for r in range(m[1],m[1]+m[3]) for c in range(m[0],min(W1,m[0]+m[2]))),("covered",W1,x,y)
        assert any(c=="╭" for r in q.ch for c in r),("no box",W1,x,y)
print("hover boxes beside their tile",n)
# 2c. engine box: every choice shows its own facts under the pointer, a click selects it, and nothing switches by itself
c.show(); s=L.build(mk(),u,122,37,c); assert len(c.spots)==sum(len(e["contexts"]) for _,e in c.engines)
for x,y,w,where in list(c.spots):
    k,e=c.engines[where[0]]; txt="\n".join("".join(r) for r in L.build(mk(),u,122,37,c,(x+2,y)).ch)
    assert f" {e['name']} {L.ctx_k(e['contexts'][where[1]])}" in txt and "New chat, first answer" in txt
    L.MOUSE.update(x=x+2,y=y); c.key("click"); assert c.choice()==(k,e["contexts"][where[1]]) and c.open and not c.ask
print("engine box ok"); c.show()
# 3. keys and pointer, split across reads
k,b=L.parse_input(b"\x1b[<35;10;5M\x1b[Aq\x1b[<35;1"); assert k==["up","q"] and (L.MOUSE["x"],L.MOUSE["y"])==(9,4) and b; k,b=L.parse_input(b+b"2;7M"); assert (L.MOUSE["x"],L.MOUSE["y"])==(11,6) and not b
k,b=L.parse_input(b"\x1b"); assert k==["esc"]; k,b=L.parse_input(b"\x1b[<0;3;4M\x1b[<0;3;4m"); assert k==["click"]; print("input ok")
# 4. steadiness: 60 s of jittery generation; how many rows are rewritten and does any label move
t0=time.time(); l=mk(t=t0); prev=[]; tot=0; pos=set(); out=io.StringIO()
for i in range(120):
    t=t0+i/2; l.d["speed"]=180*random.uniform(.8,1.2); l.d["written"]+=90; l.d["ctx"]+=90; l.hist.append((t,l.d["speed"],0))
    s=L.build(l,u,122,37,now=t); r=s.rows(); tot+=L.paint(r,prev,out) if prev else 0; prev=r
    txt=["".join(q) for q in s.ch]; pos.add(tuple(q.find(z) for z in("tokens a second","Written","Graphics","400","300") for q in txt if z in q))
print(f"rows rewritten a frame {tot/119:.1f} of 37, {len(out.getvalue())/60/1024:.1f} KB/s, label layouts seen {len(pos)}")

import importlib.util
sp=importlib.util.spec_from_file_location("mouse_agent",__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)),"mouse-agent.py")); M=importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
g=(-1502.0,70.0,12.0,24.0)      # measured in a real Terminal window: 12 x 24 cells, text starting 10 and 5 points inside
assert [M.cell_at(x,y,g,122,37) for x,y in((-1502,70),(-1496,82),(-1490.1,93.9),(-1490,94),(-62,934),(-1503,70),(-1502,69),(-38,934),(-1502,958))]==[(0,0),(0,0),(0,0),(1,1),(120,36),(-1,-1),(-1,-1),(-1,-1),(-1,-1)]
print("pointer cells ok")

# 5. repairs: engine figures, zeros at rest, graphics and memory apart, switch while running, token units, names
import os, json, tempfile, subprocess as SP
from pathlib import Path
def tips(s): return [t for *_, t, m in s.hot if isinstance(t, list)]
# 5a. a figure an engine does not report is never shown from another engine; a reported zero stays zero
old=dict(L.Live.FIELDS, total_read=9e6, total_cached=8e6, total_written=1e5, written=1200, reused=84000, state="idle")
new=dict(L.Live.FIELDS, total_read=None, total_cached=None, total_written=5, written=0, reused=0, state="idle")
r=L.keep_last(dict(new), old, same_engine=False); assert r["total_read"] is None and r["total_cached"] is None and r["total_written"]==5
assert r["written"]==0 and r["reused"]==0, "a reported zero at rest must stay zero"
r=L.keep_last(dict(new, total_written=None), old, same_engine=True); assert r["total_written"]==1e5 and r["total_read"]==9e6, "same engine: keep own last total"
r=L.keep_last(dict(L.Live.FIELDS, state="idle", written=None, ctx=None, prompt=None, done=None), old, True)
assert r["written"]==1200 and r["ctx"]==0 and r["prompt"]==0, "not reported at rest: keep the latest answer's figure"
r=L.keep_last(dict(L.Live.FIELDS, state="writing", written=None), old, True); assert r["written"]==0, "not reported while writing: 0, not an old answer"
print("engine figures ok")
# 5b. extensa does not report reads: no "0% remembered" line, and no read figure in Since start
l=mk(); l.engine="extensa"; l.d.update(total_read=None, total_cached=8e6)
s=L.build(l,u,122,37); txt=["".join(q) for q in s.ch]; t=tips(s)
assert not any("remembered" in " ".join(x) for x in t), t
since=[q for q in txt if "Since start" in q]; assert since and "written" in since[0] and "read" not in since[0].split("Since start")[1], since
l.d.update(total_read=0, total_cached=0)
assert not any("remembered" in " ".join(x) for x in tips(L.build(l,u,122,37))), "0 read gives no percentage either"
since0=[q for q in ("".join(q) for q in L.build(l,u,122,37).ch) if "Since start" in q]
assert since0 and "0 read" in since0[0], ("a reported zero must stay on screen", since0)
print("since start ok")
# 5c. the context fill is written in one unit, so 522 cannot read as more than 512k
assert L.fill(522)=="0.5k" and L.fill(512*1024)=="512k" and L.fill(1024*1024)=="1.0M" and L.fill(300*1024)=="300k"
l=mk(); l.d.update(ctx=522, prompt=522, done=522, state="idle"); l.ctx_max=512*1024
txt="\n".join("".join(q) for q in L.build(l,u,122,37).ch)
assert "0.5k / 512k" in txt and "522 / 512k" not in txt and " 522 / " not in txt
print("token units ok")
# 5d. graphics card fails: memory still shows; memory fails: graphics keeps its last value
l=mk(); l.gpu={}; real=SP.run
def boom(*a,**k): raise OSError("no nvidia-smi")
SP.run=boom
try: l.ram={}; L.Live._sample(l)
finally: SP.run=real
assert l.ram.get("total",0)>0 and l.gpu=={}, "memory must be read when the graphics card is not"
txt="\n".join("".join(q) for q in L.build(l,u,122,37).ch); assert "Memory" in txt and " GB" in txt
g0=dict(used=1.0,total=2.0,temp=3.0,power=4.0,util=5.0); l.gpu=dict(g0); SP.run=boom
try: L.Live._sample(l)
finally: SP.run=real
assert l.gpu==g0, "a failed graphics read keeps the last good value"
print("graphics and memory apart ok")
# 5e. y while a switch runs says so and does not start a second one
calls=[]; pr=L.PROGRESS; popen=SP.Popen
class FakePopen:
    def __init__(self,*a,**k): calls.append(a)
SP.Popen=FakePopen
tmp=tempfile.mkdtemp(); L.PROGRESS=Path_=__import__("pathlib").Path(tmp)/"progress.json"
try:
    e=dict(name="Test engine",contexts=[262144,524288],new=(10,100),full={},note="a note")
    def chooser():
        c=L.Chooser(); c.engines=[("basalt",e)]; c.cur=("",0); c.row=0; c.col=0; c.open=True; return c
    Path_.write_text(json.dumps({"state":"working","pid":os.getpid()}))
    c=chooser(); c.key("enter"); assert c.ask; c.key("y")
    assert calls==[] and c.open, "a running switch must not start another"
    assert any("already running" in "".join(r) for r in L.build(mk(),u,122,37,c).rows()), "the box must say why"
    Path_.write_text(json.dumps({"state":"done","pid":os.getpid()}))
    c=chooser(); c.key("enter"); c.key("y"); assert len(calls)==1 and not c.open and "set" in calls[0][0], calls
finally:
    SP.Popen=popen; L.PROGRESS=pr
print("switch while running ok")
# 5f. the chat programs' folder is found by its files, and no project name is written in the code
home=tempfile.mkdtemp(); os.makedirs(os.path.join(home,"chatapp","qwen")); open(os.path.join(home,"chatapp","state.db"),"w").close(); os.makedirs(os.path.join(home,"other"))
old_home=os.environ.get("HOME"); os.environ["HOME"]=home
try: assert __import__("who").app_home()==Path(home)/"chatapp"
finally: os.environ["HOME"]=old_home
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"live.py")).read()+open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"who.py")).read()
assert "/home/" not in src and "/Users/" not in src and os.path.basename(os.path.expanduser("~")) not in src  # no fixed home or user name
print("names ok")
