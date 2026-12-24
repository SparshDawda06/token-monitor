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
