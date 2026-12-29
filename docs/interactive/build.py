"""Remakes the interactive page: Stockfish scores, then positions, curves and the 16-16 network put into template.html.

Needs data/critical. Run from the repository root:
    python docs/interactive/scores.py      # two minutes, once
    python docs/interactive/build.py OUT.json
"""
import sys,json; sys.path.insert(0,"src")
import numpy as np, torch, chess
from hce import spotter as s, critical
from hce.moves_data import board_of
rows,lead=s.test_set(); free=s.quiet(); y=lead>=.2
m=s.build(s.SHAPES["16-16"]); m.load_state_dict(torch.load(s.NETS/"16-16-3599171.pt",map_location="cpu"))
with torch.no_grad(): sc=m(s.inputs(torch.from_numpy(rows),True))[:,0].numpy()
ref=np.load(s.NETS/"16-16-3599171.npy"); print("match",abs(sc-ref).max())
def bal(q):
    c=np.quantile(q,np.linspace(0,1,4001)); a=[min((q[y]>=k).mean(),(q[~y]<k).mean()) for k in c]; return float(c[int(np.argmax(a))])
cut=bal(sc)
# rounded weights: per layer scale 100
L=[l for l in m if isinstance(l,torch.nn.Linear)]
W=[(np.round(l.weight.detach().numpy()*100).astype(int),np.round(l.bias.detach().numpy()*100).astype(int)) for l in L]
W[2]=(W[2][0][:1],W[2][1][:1])
x=s.inputs(torch.from_numpy(rows),True).numpy()
h=x
for i,(w,b) in enumerate(W):
    h=h@w.T/100+b/100
    if i<2:h=np.maximum(h,0)
r=h[:,0]; cutr=bal(r); print("rounded",s.figures(r,lead)["all"],"exact",s.figures(sc,lead)["all"],cut,cutr)
rng=np.random.default_rng(29)
# fair sample: 12 critical (half unforced), 12 ordinary with clear lead < .1
pick=[]
for mask,n in ((y&free,6),(y&~free,6),(~y&(lead<.1)&free,6),(~y&(lead<.1)&~free,6)): pick+=list(rng.choice(np.flatnonzero(mask),n,replace=False))
pick=rng.permutation(pick); boards=[board_of(rows[i]) for i in pick]
critical.NODES=60000; best=critical.leads(boards)
from hce.critical import win
P=[]
for i,b,g in zip(pick,boards,best):
    mv=chess.Move.from_uci(g[4])
    P.append(dict(fen=b.fen(),lead=round(float(lead[i]),3),critical=bool(y[i]),forced=bool(~free[i]),move=g[4],san=b.san(mv),net=round(float(r[i]),3)))
    assert abs(float(win(np.array([g[0]]))[0]-win(np.array([g[1]]))[0])-lead[i])<.12 , (i,lead[i],g)
# ROC curves
def curve(q):
    c=np.quantile(q[~y],1-np.arange(0,101)/100); return [round(float((q[y]>=k).mean()*100),1) for k in c]
sf=np.load(s.NETS/"stockfish-scores.npz")
R={n:curve(np.load(s.NETS/f"{f}-3599171.npy")) for n,f in (("2 units","2-units"),("Deutsch's 16-16","16-16"),("One block, used 6 times","loop-16x6-with-attacks"),("Largest network","conv-128x8-with-attacks"))}
R|={f"Stockfish, {int(k):,} positions":curve(sf[k]) for k in ("50","5000","20000")}
json.dump(dict(positions=P,roc=R,net=[[w.tolist(),b.tolist()] for w,b in W],cut=round(cutr,3)),open(sys.argv[1],"w"),separators=(",",":"))
print(json.dumps(P,indent=0)[:6000]); print({k:v[::10] for k,v in R.items()})
print("net right on the 24:",sum((p["net"]>=cutr)==p["critical"] for p in P))
page = open("docs/interactive/template.html").read().replace("/*DATA*/", open(sys.argv[1]).read())
open("docs/interactive/index.html", "w").write(page)
