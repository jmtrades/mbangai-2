import sys,re,glob
from bs4 import BeautifulSoup
for f in sorted(glob.glob('*.html')):
    h=open(f,errors='ignore').read()
    s=BeautifulSoup(h,'lxml')
    for t in s(['script','style','noscript']): pass
    scripts=len(s.find_all('script')); ext=len([x for x in s.find_all('script') if x.get('src')])
    imgs=s.find_all('img'); noalt=len([i for i in imgs if not i.get('alt')])
    forms=s.find_all('form'); inputs=[i for i in s.find_all(['input','select','textarea']) if i.get('type') not in ('hidden','submit')]
    vp=s.find('meta',attrs={'name':'viewport'})
    title=s.title.get_text(strip=True) if s.title else ''
    desc=s.find('meta',attrs={'name':'description'})
    links=[a.get('href','') for a in s.find_all('a')]
    ctas=[a.get_text(' ',strip=True)[:40] for a in s.find_all(['a','button']) if re.search(r'(apply|book|join|enrol|enroll|register|start|buy|call|get|schedule|claim|reserve|sign)',a.get_text(' ',strip=True),re.I)]
    from collections import Counter
    c=Counter(ctas).most_common(6)
    tel=len([l for l in links if l.startswith('tel:')]); mail=[l for l in links if l.startswith('mailto:')][:3]
    cal=[l for l in links if re.search(r'calendly|hubspot.com/meetings|oncehub|acuityscheduling|leadconnector|typeform|jotform|/apply|/book',l)][:4]
    for t in s(['script','style','noscript']): t.decompose()
    text=s.get_text(' ',strip=True)
    print(f"== {f} title={title!r} bytes={len(h)} scripts={scripts}(ext {ext}) imgs={len(imgs)} noalt={noalt} forms={len(forms)} inputs={len(inputs)} viewport={'Y' if vp else 'N'} desc={'Y' if desc else 'N'} words={len(text.split())} tel={tel} mail={mail}")
    print("   ctas:",c); print("   booking/apply links:",cal)
