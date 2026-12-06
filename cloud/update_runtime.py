from common import session, CONFIG
"""Update the existing authorized runtime without creating a second runtime."""
import json,hashlib,zipfile
from pathlib import Path
import boto3
P=Path(__file__).resolve().parents[1];d=json.loads((P/'.aws-state.json').read_text());deployment=json.loads((P/'.deployment.json').read_text());s=session();assert s.client('sts').get_caller_identity()['Account']==CONFIG['account_id']
artifact=P/'dist/agentcore.zip';temporary=artifact.with_suffix('.new.zip')
with zipfile.ZipFile(artifact) as src,zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as out:
 for n in src.namelist():out.writestr(n,(P/n).read_bytes() if n in ['agent.py','engine.py','services.py','context_graph.py'] else src.read(n))
with zipfile.ZipFile(temporary,'a',zipfile.ZIP_DEFLATED) as out:
 if 'context_graph.py' not in out.namelist():out.write(P/'context_graph.py','context_graph.py')
temporary.replace(artifact);digest=hashlib.sha256(artifact.read_bytes()).hexdigest();key=f'portal-lab/{digest}/agentcore.zip';s.client('s3').upload_file(str(artifact),d['bucket'],key)
c=s.client('bedrock-agentcore-control');old=c.get_agent_runtime(agentRuntimeId=deployment['agentRuntimeId']);params={k:old[k] for k in ['roleArn','networkConfiguration','lifecycleConfiguration','environmentVariables']};params['environmentVariables'].update(AGENTCORE_MEMORY_ID=d['memoryId'],AGENTCORE_GATEWAY_URL=d['gatewayUrl'],OTEL_SERVICE_NAME='PortalLabAnalyst',AWS_AGENT_CONTEXT_ID=d['agentContextId']);r=c.update_agent_runtime(agentRuntimeId=deployment['agentRuntimeId'],agentRuntimeArtifact={'codeConfiguration':{'code':{'s3':{'bucket':d['bucket'],'prefix':key}},'runtime':'PYTHON_3_13','entryPoint':['opentelemetry-instrument','agent.py']}},**params)
deployment.update(status=r['status'],agentRuntimeVersion=r['agentRuntimeVersion']);(P/'.deployment.json').write_text(json.dumps(deployment,indent=2));m=json.loads((P/'dist/manifest.json').read_text());m.update(sha256=digest,bytes=artifact.stat().st_size,cloud_deployed=True);(P/'dist/manifest.json').write_text(json.dumps(m,indent=2));print(json.dumps(deployment))
