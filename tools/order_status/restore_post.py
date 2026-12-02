import json,pathlib,sys
sys.path.insert(0,r"C:/projects/Glootnu agent/gloot-influence-os/tools/order_status")
import post_check as pc, story_check as sc
for code in sys.argv[1:]:
    seen=sc.load_json(pc.SEEN,{}); review=sc.load_json(pc.REVIEW,{})
    rec=dict(seen[code]); rec.pop('decision',None); new=[]
    for f in [rec.get('shot')]+list(rec.get('orig') or []):
        if not f: continue
        p=pathlib.Path(f)
        if '_rejected' in p.parts:
            dest=p.parent.parent.parent/p.parent.name/p.name
            if p.exists(): p.replace(dest)
            new.append(str(dest))
        else: new.append(f)
    rec['shot'],rec['orig']=new[0],new[1:]
    review[code]=rec; seen.pop(code)
    sc.save_json(pc.REVIEW,review); sc.save_json(pc.SEEN,seen); print('restored',code)
