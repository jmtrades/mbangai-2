# Fixes (13:51): dollar figure FIRST; no guarantee wording ('could add', '~$X', 'is sitting in').
# Shape A: '~$X a month is sitting in <Brand>: <leak>.'   Shape B: '$X a month could be added to <Brand>: <leak>.'
import re, importlib.util, os
spec=importlib.util.spec_from_file_location('v2',os.path.join(os.path.dirname(__file__),'variants_v2.py'))
v2=importlib.util.module_from_spec(spec); spec.loader.exec_module(v2)
L=dict(v2.L)
KEEP_CAP={'Wealthy','Meta','Facebook','YouTube','Quantum','Instagram'}
def low(leak):
    w=leak.split()[0]
    return leak if (w in KEEP_CAP or w[0].isdigit() or w.isupper()) else leak[0].lower()+leak[1:]
def variants(b):
    brand,lever,fig,leaks=L[b]
    B=brand[0].upper()+brand[1:]
    out=[]
    for leak,s,c,v in leaks:
        for k,t in enumerate([f"~{fig} a month is sitting in {B}: {low(leak)}.",
                              f"{fig} a month could be added to {B}: {low(leak)}."]):
            n=len(t.split()); bv=5 if n<20 else 4 if n<=22 else 3 if n<=25 else 2
            out.append((s+c+5+bv+v,t,(s,c,5,bv,v),leak))
    return sorted(out,key=lambda x:-x[0])
def pick(b):
    vs=variants(b); w=vs[0]; bk=[x for x in vs if x[3]!=w[3]][0]; return vs,w,bk
