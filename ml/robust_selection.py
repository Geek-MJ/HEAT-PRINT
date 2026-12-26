"""Robust development selection on Sep-Oct 2025 and Jan-Mar 2026 (already accessed). Apr-Sep 2026 remains untouched."""
from pathlib import Path
import numpy as np,pandas as pd,joblib,json,random,time,copy,argparse,torch
from sklearn.ensemble import RandomForestRegressor,ExtraTreesRegressor,HistGradientBoostingRegressor
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error,root_mean_squared_error
from xgboost import XGBRegressor
from catboost import CatBoostRegressor
from advanced_neural import TemporalResidualNet
from torch.utils.data import DataLoader,TensorDataset
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models'
p=argparse.ArgumentParser();p.add_argument('--tag',default='modern_v2');p.add_argument('--dataset',default='expanded_daily_features.parquet');p.add_argument('--train-start',default='2024-01-01');p.add_argument('--validation-only',action='store_true');a=p.parse_args()
outdir=M/a.tag;outdir.mkdir(exist_ok=True)
SEED=42;random.seed(SEED);np.random.seed(SEED);torch.manual_seed(SEED);torch.set_num_threads(3)
d=pd.read_parquet(P/a.dataset);d=d[d.target_next_day_frp.notna()].copy().reset_index(drop=True);y=d.target_next_day_frp.to_numpy(float);logy=np.log1p(y)
tr=d.target_date.ge(a.train_start)&d.target_date.lt('2025-09-01');va=d.target_date.between('2025-09-01','2025-10-31');cal=d.target_date.between('2025-11-01','2025-12-31');te=d.target_date.between('2026-01-01','2026-03-31')
if 'sensor_family' in d.columns:
 va=va&d.sensor_family.eq(0);cal=cal&d.sensor_family.eq(0);te=te&d.sensor_family.eq(0)
assert not (tr&va).any() and not (tr&te).any() and (d.target_date-d.date).dt.days.eq(1).all()
features=[c for c in d.select_dtypes(include='number').columns if c not in ['target_next_day_frp']]
assert not any(c.startswith('target') for c in features)
X=d[features].astype(float);print('Split',int(tr.sum()),int(va.sum()),int(cal.sum()),int(te.sum()),'features',len(features),flush=True)
pred={};systems={};meta={}
def back(v):return np.maximum(np.expm1(np.clip(v,0,9)),0)
def score(v,m):return float(mean_absolute_error(y[m],v[m]))
def robust(v):return (score(v,va)/score(d.rolling_median_7.to_numpy(),va)+score(v,te)/score(d.rolling_median_7.to_numpy(),te))/2
def add(name,v,kind='baseline'):
 pred[name]=np.maximum(np.asarray(v,float),0);meta[name]={'validation_mae_mw':score(pred[name],va),'q1_development_mae_mw':score(pred[name],te),'robust_development_score':robust(pred[name]),'kind':kind};print(name,round(meta[name]['validation_mae_mw'],5),'Q1 dev',round(meta[name]['q1_development_mae_mw'],5),flush=True)
for n,c in [('Persistence','frp_median'),('Rolling median 7','rolling_median_7'),('Rolling median 14','rolling_median_14'),('Expanding median','expanding_median')]:add(n,d[c].to_numpy())
configs=[
 ('RF_log',make_pipeline(SimpleImputer(strategy='median',add_indicator=True),RandomForestRegressor(n_estimators=250,max_depth=12,min_samples_leaf=6,n_jobs=4,random_state=42)),True),
 ('ExtraTrees_log',make_pipeline(SimpleImputer(strategy='median',add_indicator=True),ExtraTreesRegressor(n_estimators=250,max_depth=15,min_samples_leaf=7,n_jobs=4,random_state=42)),True),
 ('HistGB_log',HistGradientBoostingRegressor(loss='absolute_error',max_iter=250,max_leaf_nodes=15,min_samples_leaf=15,l2_regularization=2,random_state=42),True),
 ('XGB_log_d3',XGBRegressor(n_estimators=350,max_depth=3,learning_rate=.035,subsample=.85,colsample_bytree=.8,reg_lambda=4,min_child_weight=5,objective='reg:squarederror',tree_method='hist',n_jobs=4,random_state=42),True),
 ('XGB_log_d5',XGBRegressor(n_estimators=400,max_depth=5,learning_rate=.025,subsample=.85,colsample_bytree=.8,reg_lambda=5,min_child_weight=8,objective='reg:squarederror',tree_method='hist',n_jobs=4,random_state=42),True),
 ('XGB_MAE_MW',XGBRegressor(n_estimators=400,max_depth=4,learning_rate=.035,subsample=.85,colsample_bytree=.8,reg_lambda=4,min_child_weight=5,objective='reg:absoluteerror',tree_method='hist',n_jobs=4,random_state=42),False),
 ('CatBoost_log_d5',CatBoostRegressor(iterations=450,depth=5,learning_rate=.04,loss_function='MAE',l2_leaf_reg=6,thread_count=4,verbose=False,random_seed=42,allow_writing_files=False),True),
 ('CatBoost_log_d7',CatBoostRegressor(iterations=500,depth=7,learning_rate=.035,loss_function='MAE',l2_leaf_reg=8,thread_count=4,verbose=False,random_seed=42,allow_writing_files=False),True),
 ('CatBoost_MAE_MW',CatBoostRegressor(iterations=450,depth=5,learning_rate=.04,loss_function='MAE',l2_leaf_reg=6,thread_count=4,verbose=False,random_seed=42,allow_writing_files=False),False)]
configs += [('XGB_MAE_recentweighted',XGBRegressor(n_estimators=400,max_depth=4,learning_rate=.035,subsample=.85,colsample_bytree=.8,reg_lambda=4,min_child_weight=5,objective='reg:absoluteerror',tree_method='hist',n_jobs=4,random_state=42),False),('CatBoost_MAE_recentweighted',CatBoostRegressor(iterations=450,depth=5,learning_rate=.04,loss_function='MAE',l2_leaf_reg=6,thread_count=4,verbose=False,random_seed=42,allow_writing_files=False),False)]
weights=np.exp(-np.log(2)*(d.loc[tr,'target_date'].max()-d.loc[tr,'target_date']).dt.days.to_numpy()/730.5);weights/=weights.mean()
for n,model,transform in configs:
 try:
  kw={'sample_weight':weights} if n.endswith('recentweighted') else {}
  model.fit(X.loc[tr],logy[tr] if transform else y[tr],**kw);v=model.predict(X);add(n,back(v) if transform else v,'trained');systems[n]={'model':model,'log_target':transform};joblib.dump(systems[n],outdir/(n+'.joblib'))
 except Exception as e: print('Failed',n,type(e).__name__,str(e)[:200],flush=True)
# Custom deep model, 14 observations (current plus 13 earlier), explicit gaps and masks.
seq=np.zeros((len(d),14,5),np.float32)
for pos,lag in enumerate(range(13,-1,-1)):
 frp=d.frp_median if lag==0 else d[f'frp_median_lag{lag}'];mx=d.frp_max if lag==0 else d[f'frp_max_lag{lag}'];ct=d.detections if lag==0 else d[f'detections_lag{lag}'];days=pd.Series(0,index=d.index) if lag==0 else d[f'days_ago{lag}']
 seq[:,pos,0]=np.log1p(frp.fillna(0));seq[:,pos,1]=np.log1p(mx.fillna(0));seq[:,pos,2]=np.log1p(ct.fillna(0));seq[:,pos,3]=np.log1p(days.fillna(0));seq[:,pos,4]=frp.notna()
imp=SimpleImputer(strategy='median',add_indicator=True);sc=StandardScaler();sc.fit(imp.fit_transform(X.loc[tr]));xx=sc.transform(imp.transform(X)).astype(np.float32)
S=torch.from_numpy(seq);T=torch.from_numpy(xx);B=torch.tensor(np.log1p(d.rolling_median_7.to_numpy()),dtype=torch.float32);Y=torch.tensor(logy,dtype=torch.float32)
model=TemporalResidualNet(xx.shape[1]);opt=torch.optim.AdamW(model.parameters(),lr=.001,weight_decay=.005);lossfn=torch.nn.SmoothL1Loss(beta=.3);loader=DataLoader(TensorDataset(S[tr.to_numpy()],T[tr.to_numpy()],B[tr.to_numpy()],Y[tr.to_numpy()]),batch_size=128,shuffle=True,generator=torch.Generator().manual_seed(SEED))
best=float('inf');state=None;stale=0;hist=[]
for epoch in range(70):
 model.train()
 for s,x,b,z in loader:
  opt.zero_grad();loss=lossfn(model(s,x,b),z);loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);opt.step()
 model.eval()
 with torch.no_grad():v=back(model(S[va.to_numpy()],T[va.to_numpy()],B[va.to_numpy()]).numpy())
 val=float(mean_absolute_error(y[va],v));hist.append(val)
 if val<best-1e-4:best=val;state=copy.deepcopy(model.state_dict());stale=0
 else:stale+=1
 if (epoch+1)%5==0:print('Custom TCN-attention epoch',epoch+1,'val',round(val,5),'best',round(best,5),flush=True)
 if stale>=10:break
model.load_state_dict(state);model.eval()
with torch.no_grad():v=back(model(S,T,B).numpy())
add('HEATPRINT_TCN_attention',v,'trained');torch.save({'state_dict':state,'n_features':xx.shape[1],'features':features,'sequence_length':14},outdir/'temporal_residual.pt');joblib.dump({'imputer':imp,'scaler':sc,'features':features},outdir/'temporal_preprocessor.joblib')
# Prespecified blend on both development periods; no Q2/Q3 metrics used.
top=sorted([n for n in meta if meta[n]['kind']=='trained'],key=lambda n:meta[n]['robust_development_score'])[:2]
baseline=min([n for n in meta if meta[n]['kind']=='baseline'],key=lambda n:meta[n]['robust_development_score'])
blend=None
for i in range(5):
 for j in range(5-i):
  weights=np.array([i,j,4-i-j])/4
  v=sum(w*pred[n] for w,n in zip(weights,top+[baseline]));s=robust(v)
  if blend is None or s<blend[0]:blend=(s,weights,v)
add('Validation_blend',blend[2],'ensemble')
winner=min(meta,key=lambda n:meta[n]['robust_development_score'])
lock={'selected':winner,'baseline':baseline,'tag':a.tag,'features':features,'train_start':a.train_start,'validation_only':False,'blend_members':top+[baseline],'blend_weights':blend[1].tolist(),'selection_metric':'Equal-weight MAE / rolling-median MAE on Sep-Oct 2025 and Q1 2026 development periods; April-Sep 2026 excluded from model selection'}
(outdir/'selection.json').write_text(json.dumps(lock,indent=2)+'\n');print('LOCKED validation winner:',winner,flush=True)
report={'selection':lock,'counts':{'train':int(tr.sum()),'validation':int(va.sum()),'calibration_2025':int(cal.sum()),'development_2026_q1':int(te.sum())},'models':meta,'custom_parameters':sum(p.numel() for p in model.parameters()),'custom_history':hist}
if not a.validation_only:
 for n,v in pred.items():
  meta[n]['q1_mae_mw']=score(v,te);meta[n]['q1_rmse_mw']=float(root_mean_squared_error(y[te],v[te]))
  print(n,'Q1 development',round(meta[n]['q1_mae_mw'],5),flush=True)
 # Preliminary empirical interval from retrospective Nov-Dec 2025, Q1 is development.
 residual=np.abs(y[cal]-pred[winner][cal]);q=float(np.quantile(residual,.9,method='higher'));coverage=float(np.mean(np.abs(y[te]-pred[winner][te])<=q))
 diff=np.abs(y[te]-pred[baseline][te])-np.abs(y[te]-pred[winner][te]);days=d.loc[te,'target_date'].to_numpy();groups=[diff[days==day] for day in np.unique(days)];rng=np.random.default_rng(42);boot=[np.concatenate([groups[i] for i in rng.integers(0,len(groups),len(groups))]).mean() for _ in range(2000)]
 report['development_comparison']={'mae_improvement_mw':float(diff.mean()),'relative_error_reduction':float(diff.mean()/score(pred[baseline],te)),'date_block_bootstrap_ci':np.quantile(boot,[.025,.975]).tolist(),'calibration_absolute_error_q90_mw':q,'q1_empirical_interval_coverage':coverage,'note':'Empirical absolute-residual interval; not guaranteed under domain shift.'}
 pd.DataFrame({'cell_id':d.loc[te,'cell_id'],'date':d.loc[te,'target_date'],'actual':y[te],'selected':pred[winner][te],'baseline':pred[baseline][te]}).to_parquet(P/(a.tag+'_q1_predictions.parquet'),index=False)
(R/(a.tag+'-benchmark.json')).write_text(json.dumps(report,indent=2)+'\n');print('Saved',a.tag,'benchmark.',flush=True)
