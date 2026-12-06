"""Deploy application artifacts to existing infrastructure from a clean checkout."""
import subprocess,sys,time,json,hashlib,os
from common import P,CONFIG,session
import state_store

def run(*args):subprocess.run([sys.executable,*args],cwd=P,check=True)
def wait_runtime():
 d=json.loads((P/'.deployment.json').read_text());c=session().client('bedrock-agentcore-control')
 for _ in range(120):
  r=c.get_agent_runtime(agentRuntimeId=d['agentRuntimeId'])
  if r['status']=='READY':d['status']='READY';(P/'.deployment.json').write_text(json.dumps(d,indent=2));return
  if r['status'] not in ['CREATING','UPDATING']:raise RuntimeError('Runtime status: '+r['status'])
  time.sleep(5)
 raise TimeoutError('Runtime did not become READY')
def release():
 state_store.restore()
 expected=(P/'data/sha256.txt').read_text().strip();assert hashlib.sha256((P/'data/explorer.json').read_bytes()).hexdigest()==expected
 run('cloud/build_api_data.py')
 run('-m','unittest','discover','-p','test_*.py')
 run('package_runtime.py')
 # Gateway Lambda code is released too; its IAM/configuration is infrastructure.
 import zipfile
 artifact=P/'dist/analysis-tools.zip'
 with zipfile.ZipFile(artifact,'w',zipfile.ZIP_DEFLATED) as z:
  for f in ['engine.py','data/explorer.json']:z.write(P/f,f)
  z.write(P/'cloud/tools_handler.py','tools_handler.py')
 s=session();s.client('s3').upload_file(str(artifact),CONFIG['bucket'],'code/analysis-tools.zip');lam=s.client('lambda');lam.update_function_code(FunctionName='PortalLabAnalysisTools',S3Bucket=CONFIG['bucket'],S3Key='code/analysis-tools.zip');lam.get_waiter('function_updated_v2').wait(FunctionName='PortalLabAnalysisTools')
 try:
  run('cloud/update_runtime.py');wait_runtime();state_store.save()
  run('cloud/package_api.py');run('cloud/deploy_web.py')
 finally:state_store.save()
 os.environ['PORTAL_URL']='https://'+CONFIG['domain']
 run('cloud/smoke.py')
if __name__=='__main__':release()
