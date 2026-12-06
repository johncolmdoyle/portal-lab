"""Generate API lookup files from the checked-in data, without AWS or build ZIPs."""
import json,sys
from pathlib import Path
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P))
from engine import catalog,PLAYERS

def build():
 (P/'cloud/catalog.json').write_text(json.dumps(catalog()))
 (P/'cloud/outcomes.json').write_text(json.dumps({p['id']:{'drafted':p['drafted'],'window':[p['cohort'],p['cohort']+1],'note':'Later outcome, explicitly revealed for retrospective research. Never a model input.'} for p in PLAYERS.values()}))
if __name__=='__main__':build()
