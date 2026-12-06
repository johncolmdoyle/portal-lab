"""Build the Lambda proxy package using the runtime's pinned boto3 dependency tree."""
import json,sys,zipfile
from pathlib import Path
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P))
from engine import catalog,PLAYERS
(P/'cloud/runtime-version.json').write_text(json.dumps({'version':json.loads((P/'.deployment.json').read_text())['agentRuntimeVersion']}))
from build_api_data import build
build()
with zipfile.ZipFile(P/'dist/agentcore.zip') as src,zipfile.ZipFile(P/'dist/web-api.zip','w',zipfile.ZIP_DEFLATED) as out:
 for name in src.namelist():
  if name.startswith(('boto3/','botocore/','s3transfer/','jmespath/','dateutil/','urllib3/')) or name=='six.py':out.writestr(name,src.read(name))
 for name in ['handler.py','analytics.py','catalog.json','outcomes.json','runtime-version.json']:out.write(P/'cloud'/name,name)
print('Built dist/web-api.zip')
