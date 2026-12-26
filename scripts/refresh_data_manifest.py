"""Inventory verified local raw files without recording secret-bearing URLs."""
from pathlib import Path
import hashlib, json, csv, datetime
root=Path(__file__).resolve().parents[1]; manifest=root/'docs/data-manifest.json'
old={e['path']:e for e in json.loads(manifest.read_text())} if manifest.exists() else {}
entries=[]
for p in sorted((root/'data/raw').rglob('*')):
    if not p.is_file() or p.name.endswith('.part'): continue
    rel=str(p.relative_to(root)); e=dict(old.get(rel,{})); h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    e.update(path=rel, size_bytes=p.stat().st_size, sha256=h.hexdigest())
    e.setdefault('retrieved_utc',datetime.datetime.fromtimestamp(p.stat().st_mtime,datetime.timezone.utc).isoformat())
    if rel.startswith('data/raw/firms/') and p.suffix=='.csv':
        with p.open() as f:
            reader=csv.DictReader(f); required={'latitude','longitude','acq_date','frp'}
            if not required.issubset(reader.fieldnames or []): raise ValueError('Invalid FIRMS CSV: '+rel)
            rows=list(reader)
        dates=[r['acq_date'] for r in rows]; e.update(source_url='https://firms.modaps.eosdis.nasa.gov/api/area/',kind='thermal_detections',rows=len(rows),acq_date_min=min(dates,default=None),acq_date_max=max(dates,default=None))
    entries.append(e)
manifest.write_text(json.dumps(entries,indent=2)+'\n'); print('Manifest updated:',len(entries),'files')
