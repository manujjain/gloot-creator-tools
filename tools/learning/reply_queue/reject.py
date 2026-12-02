"""Usage: python reject.py POS NAME HH:MM  -> rejected.json + creators.csv declined + rebuild"""
import json,glob,csv,sys,subprocess,shutil,os
pos,name,hm=sys.argv[1],sys.argv[2],sys.argv[3]
B="C:/projects/Glootnu agent/gloot-influence-os/tools/learning/output/"
T={}
for f in glob.glob(B+'stage_batch*.json'):
  if 'raw' in f: continue
  for t in json.load(open(f,encoding='utf-8'))['threads']:
    if str(t['position'])==pos: T=t
em=(T.get('email') or '').lower(); print(em)
r=json.load(open('rejected.json',encoding='utf-8')); r[em]={"name":name,"card":"c"+pos,"at":"2026-11-10T"+hm+":00"}; json.dump(r,open('rejected.json','w',encoding='utf-8'),indent=1)
p="C:/projects/Glootnu agent/gloot-influence-os/data/creators.csv"
rows=list(csv.reader(open(p,encoding='utf-8',newline='')))
note='10 Nov: The user rejected her via the queue; no reply. Card archived.'
hit=[x for x in rows if x[4].lower()==em]
for x in hit: x[6]='declined'; x[13]='2026-11-10'; x[14]+=' '+note; print('updated',x[0])
if not hit:
  n=max(int(x[0][1:]) for x in rows[1:])+1
  rows.append([f'C{n:03d}',name,T.get('instagram') or '','instagram',em,'','declined','','','','0','','','2026-11-10',f'Reply queue #{pos}. '+note]); print('added',f'C{n:03d}')
csv.writer(open(p,'w',encoding='utf-8',newline='')).writerows(rows)
