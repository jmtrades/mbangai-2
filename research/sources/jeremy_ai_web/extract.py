import sys,os,re,json
from bs4 import BeautifulSoup
out={}
for f in sorted(os.listdir('art')):
    s=BeautifulSoup(open('art/'+f,encoding='utf-8',errors='ignore'),'html.parser')
    art=s.find('article') or s.find('div',class_=re.compile('article')) or s.body
    title=(s.find('h1').get_text(strip=True) if s.find('h1') else f)
    imgs=[i.get('src') for i in art.find_all('img') if i.get('src') and 'intercomcdn' in i.get('src')]
    for i in art.find_all('img'):
        i.replace_with(f"\n[IMG: {i.get('src')} alt={i.get('alt','')}]\n")
    for t in art.find_all(['h1','h2','h3','h4']): t.insert_before('\n\n## ')
    for t in art.find_all('li'): t.insert_before('\n- ')
    txt=re.sub(r'\n\s*\n+','\n\n',art.get_text('\n'))
    m=re.search(r'"datePublished":"([^"]+)"|Updated ([^<]+)',str(s))
    open('art/'+f.replace('.html','.txt'),'w').write(f"URL: https://support.utari.ai/en/articles/{f[:-5]}\nTITLE: {title}\n\n{txt}")
    out[f[:-5]]={'title':title,'imgs':imgs,'chars':len(txt)}
json.dump(out,open('index.json','w'),indent=1)
for k,v in out.items(): print(k, v['chars'], len(v['imgs']))
