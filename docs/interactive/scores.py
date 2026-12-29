import sys, numpy as np
from multiprocessing import Pool
sys.path.insert(0,"src")
from hce import spotter as s
if __name__=="__main__":
    rows,lead=s.test_set(); out={}
    with Pool(5) as p:
        for n in (50,5000,20000):
            g=np.empty(len(rows))
            for i,part in enumerate(p.imap(s.quick_leads,[(n,rows[i::60]) for i in range(60)])): g[i::60]=part
            out[str(n)]=g; print(n, s.figures(g,lead)["all"],flush=True)
    np.savez("data/critical/spotters/stockfish-scores.npz",**out)
