"""Deterministic analysis tools shared by UI and AgentCore. No LLM arithmetic."""
import bisect,datetime,functools,json,math
from pathlib import Path
P=Path(__file__).resolve().parents[1]
DATA=json.loads((P/'data/explorer.json').read_text());PLAYERS={p['id']:p for p in DATA['players']};MODELS=DATA['models'];FEATURES=DATA['features']
LABELS=['Minutes per game','Effective FG%','Prior-year team strength','Missing playing history','High-school height','Log recruiting rank','Missing recruiting rank']
for p in PLAYERS.values():
 p['_dates']=[g['date'] for g in p['games']];acc=[0.]*10;p['_sums']=[acc[:]]
 for g in p['games']:acc=[x+y for x,y in zip(acc,g['values'])];p['_sums'].append(acc[:])
def player(pid):
 if pid not in PLAYERS:raise ValueError('Unknown player / cohort')
 return PLAYERS[pid]
def date(value):
 try:return datetime.date.fromisoformat(value).isoformat()
 except (TypeError,ValueError):raise ValueError('Expected a calendar date in YYYY-MM-DD format')
def clamp(p,day):return min(max(date(day),f'{p["cohort"]-1}-07-01'),p['cutoff'])
def stats(p,day):
 day=clamp(p,day);n=bisect.bisect_left(p['_dates'],day);v=p['_sums'][n];mins,points,fg,fga,three,reb,ast,stl,blk,to=v
 return {'games':n,'minutes':round(mins,1),'mpg':mins/n if n else None,'efg':100*(fg+.5*three)/fga if fga else None,'ppg':points/n if n else None,'rebounds_per40':40*reb/mins if mins else None,'assists_per40':40*ast/mins if mins else None,'blocks_per40':40*blk/mins if mins else None,'last_game':p['_dates'][n-1] if n else None,'cutoff':day,'units':{'mpg':'minutes per game','ppg':'points per game','efg':'percent','rebounds_per40':'rebounds per 40 minutes (NOT per game)','assists_per40':'assists per 40 minutes (NOT per game)','blocks_per40':'blocks per 40 minutes (NOT per game)'}}
def features(p,s):return [s['mpg'],s['efg'],p['rating'],int(s['games']==0),p['height'],p['log_recruit_rank'],p['recruit_missing']]
def terms(p,s,m):return [((v if v is not None else m['impute'][i])-m['mean'][i])/m['scale'][i]*m['coef'][i] for i,v in enumerate(features(p,s))]
def logit(p,s,m):return m['intercept']+sum(terms(p,s,m))
def rank(p,s,m,day):
 score=logit(p,s,m);pool=[q for q in PLAYERS.values() if q['cohort']==p['cohort']];r=1+sum(logit(q,stats(q,day),m)>score+1e-12 for q in pool)
 return {'rank':r,'of':len(pool),'percentile':round(100*(len(pool)-r)/(len(pool)-1),1)}
def public(p):return {k:p[k] for k in ['id','name','origin','cohort','entry','cutoff','source','height','recruit_rank','rating','fold','excluded_games']}
def catalog():return {'players':[public(p) for p in PLAYERS.values()],'metadata':DATA['metadata']}
@functools.lru_cache(maxsize=256)
def snapshot(pid,day):
 p=player(pid);day=clamp(p,day);s=stats(p,day);m=MODELS[p['fold']]
 return {'player':public(p),'stats':s,'ranking':rank(p,s,m,day),'thin_sample':s['games']<10,'model_version':DATA['metadata']['version'],'scope':'Retrospective model; selected athlete excluded from training. Peers scored using the same fixed model and calendar cutoff. Not a calibrated draft probability.'}
def explain(pid,day,baseline):
 p=player(pid);m=MODELS[p['fold']];day=clamp(p,day);baseline=min(clamp(p,baseline),day);a=snapshot(pid,baseline);b=snapshot(pid,day);ta=terms(p,a['stats'],m);tb=terms(p,b['stats'],m);fa=features(p,a['stats']);fb=features(p,b['stats']);cs=[]
 for i,label in enumerate(LABELS):cs.append({'feature':FEATURES[i],'label':label,'before':fa[i],'after':fb[i],'imputed_before':fa[i] is None,'imputed_after':fb[i] is None,'delta_log_odds':tb[i]-ta[i]})
 total=sum(x['delta_log_odds'] for x in cs);assert abs(total-(logit(p,b['stats'],m)-logit(p,a['stats'],m)))<1e-9
 cs.sort(key=lambda c:abs(c['delta_log_odds']),reverse=True)
 return {'from':baseline,'to':day,'before':a,'after':b,'contributions':cs,'total_delta_log_odds':total,'rank_change':a['ranking']['rank']-b['ranking']['rank'],'note':'Bars explain the model-score change exactly in log-odds units. Rank also depends on changes in peers. These associations are not causal effects.'}
def similar(pid,day,limit=5):
 p=player(pid);day=clamp(p,day);m=MODELS[p['fold']];s=stats(p,day);f=features(p,s);matches=[]
 if s['games']<5:return {'players':[],'note':'At least five observed games are needed for a useful playing-style comparison.'}
 for q in PLAYERS.values():
  if q['cohort']!=p['cohort'] or q['athlete_id']==p['athlete_id']:continue
  t=stats(q,day)
  if t['games']<5:continue
  fq=features(q,t);common=[i for i in [0,1,2,4,5] if f[i] is not None and fq[i] is not None]
  if len(common)<3:continue
  dist=math.sqrt(sum(((f[i]-fq[i])/m['scale'][i])**2 for i in common)/len(common));matches.append({'player':public(q),'stats':t,'distance':round(dist,3),'shared_dimensions':len(common),'shared_features':[LABELS[i] for i in common]})
 matches.sort(key=lambda r:(r['distance'],r['player']['name']))
 return {'players':matches[:max(1,min(int(limit),10))],'note':'Nearest players in this retrospective cohort, using stats before the same calendar cutoff (capped at each player’s entry). Standardized distance in MPG, eFG%, prior-year team strength, HS height and recruiting rank; at least three shared dimensions, five games. Draft outcomes are not used.'}
@functools.lru_cache(maxsize=128)
def timeline(pid):
 p=player(pid);start=f'{p["cohort"]-1}-11-01';days=sorted(set([start,p['cutoff']]+[(datetime.date.fromisoformat(g['date'])+datetime.timedelta(days=1)).isoformat() for g in p['games']]))
 return [{'date':day,'games':snapshot(pid,day)['stats']['games'],'percentile':snapshot(pid,day)['ranking']['percentile']} for day in days if day<=p['cutoff']]
def overview(pid,day=None,baseline=None):
 p=player(pid);day=clamp(p,day or p['cutoff']);baseline=min(baseline or f'{p["cohort"]}-01-01',day)
 return {'snapshot':snapshot(pid,day),'explanation':explain(pid,day,baseline),'similar':similar(pid,day),'timeline':timeline(pid),'games':[g for g in p['games'] if g['date']<day][-8:][::-1]}
def dispatch(action,args):
 if action=='snapshot':return snapshot(args['player_id'],args['date'])
 if action=='similar':return similar(args['player_id'],args['date'],args.get('limit',5))
 if action=='explain':return explain(args['player_id'],args['date'],args['baseline'])
 if action=='overview':return overview(args['player_id'],args.get('date'),args.get('baseline'))
 raise ValueError('Unknown analysis tool')
