import sys,re; sys.path.insert(0,'/workspace/operator-ai'); sys.path.insert(0,'/workspace/operator-ai/prospects/audit')
from variants_v3 import L, pick
from operator_ai.guardrails import check
BAN=re.compile(r'\b(adds|will add|guarantee\w*|promise\w*|going to)\b',re.I)
def apply(brands,p='/workspace/operator-ai/prospects/shortlist.md'):
    s=open(p).read(); total=blocked=0; rep={}
    for b in brands:
        vs,w,bk=pick(b)
        for _,t,_,_ in vs:
            total+=1; blocked+=check(t)['blocked']
            assert t.count('$')==1 and re.match(r'~?\$\d+k a month',t) and not BAN.search(t) and '?' not in t, t
        rep[b]=(w,bk)
        hdr=re.search(r'### \d+\. '+re.escape(b)+r'.*?\n',s).group(0)
        start=s.index(hdr); wl=s.index('- **Winning line:**',start)
        end=min([i for i in [s.find('\n### ',wl), s.find('\n## ',wl)] if i!=-1])
        block=[f"- **Winning line:** {w[1]}  (score {w[0]}/25)", f"- **Backup line:** {bk[1]}  (score {bk[0]}/25; different leak phrasing)",
               "- **Variants** (figure-first, no guarantee wording; the only $ figure is the target; S/C/M/B/V 1–5 each):\n",
               "| # | Variant | Words | S | C | M | B | V | Total |","|---|---|---|---|---|---|---|---|---|"]
        for i,(tot,t,(a,c,m,bv,v),_) in enumerate(vs,1): block.append(f"| {i} | {t} | {len(t.split())} | {a} | {c} | {m} | {bv} | {v} | {tot} |")
        s=s[:wl]+"\n".join(block)+"\n"+s[end:]
        row=re.search(r'\n\| \d+ \| '+re.escape(b)+r' \|.*?\n',s).group(0)
        cells=row.strip('\n').split(' | ')
        idx=[i for i,c in enumerate(cells) if re.fullmatch(r'\$\d+k',c.strip())][0]+1
        cells[idx]=w[1]; s=s.replace(row,"\n"+" | ".join(cells)+"\n")
    open(p,'w').write(s); return total,blocked,rep
if __name__=='__main__':
    t,b,rep=apply(list(L))
    print('variants',t,'blocked',b)
    for k,(w,bk) in rep.items(): print(k,'\n  W:',w[1],'\n  B:',bk[1])
