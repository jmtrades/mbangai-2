import re,json,subprocess,time,os
ids={'uIOx59e9NEmJtPx7VFTA':'getting-started','87NWqE6p2inUjH1LwCvf':'calling','m5Ul3q9EpoR3N645yMlW':'skills','oKO5PqXa2YBHy9Plb8Kb':'create-worker','IAplHjHrKWdQQHRosECF':'bottleneck-worker','OEVuDRTIxHY5sjuQLSc3':'ad-creative-worker','3t03g992cQPwthkhcVvN':'uc-first-bottleneck','mpCZOEDqpsaW2AmFM1Lr':'uc-creative-variations','eTqfWdfpQopP8nqb1GAu':'uc-vsl-constraint','i0f8MvzIisRtoxzKFce0':'uc-pricing-profile','gTy8L3NqsPhF86e85IPi':'uc-sales-call','hWC4xjQ8zZhvMTzhZofm':'uc-lead-rescue'}
R='/workspace/operator-ai/docs/jeremy_ai_refs/'
out={}
for i,name in ids.items():
    f=f'arcade/{i}.html'
    if not os.path.exists(f) or os.path.getsize(f)<1000:
        subprocess.run(['curl','-sL','-A','Mozilla/5.0','-o',f,f'https://demo.arcade.software/{i}?embed']); time.sleep(1)
    s=open(f).read()
    m=re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',s,re.S)
    if not m: print('no data',i); continue
    flow=json.loads(m.group(1))['props']['pageProps'].get('_serializablePublicFlow',{})
    steps=[]
    for n,st in enumerate(flow.get('steps',[])):
        e={'n':n,'type':st.get('type'),'title':st.get('title'),'subtitle':st.get('subtitle'),'img':st.get('url') if st.get('url','').endswith(('.png','.jpg','.jpeg','.webp')) else None,
           'page':(st.get('pageContext') or {}).get('url'),'labels':[h.get('label') for h in st.get('hotspots',[]) or [] if h.get('label')],
           'click':((st.get('clickContext') or {}).get('text') or '').replace('\n',' ')[:80]}
        if st.get('type')=='VIDEO' or 'videoUrl' in st or 'mp4' in json.dumps(st)[:5000]:
            e['video']=True
        if e['img']:
            fn=f"arcade_{name}_{n:02d}.png"; e['file']=fn
            if not os.path.exists(R+fn): subprocess.run(['curl','-sL','-o',R+fn,e['img']]); time.sleep(0.2)
        steps.append(e)
    out[name]={'id':i,'name':flow.get('name'),'steps':steps}
    print(name, flow.get('name'), len(steps), sum(1 for s in steps if s.get('file')))
json.dump(out,open('arcade_steps.json','w'),indent=1)
