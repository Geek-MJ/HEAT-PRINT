"""Next-day observed cell-median FRP conditional regression. Chronological validation selection."""
from pathlib import Path
import json, random, copy, time, warnings
import numpy as np,pandas as pd,joblib,torch
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor,RandomForestRegressor
from sklearn.metrics import mean_absolute_error,root_mean_squared_error,r2_score
from neural import TemporalFusionGRU
from torch.utils.data import DataLoader,TensorDataset
import matplotlib;matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models';M.mkdir(exist_ok=True)
SEED=42;random.seed(SEED);np.random.seed(SEED);torch.manual_seed(SEED);torch.set_num_threads(3)
d=pd.read_parquet(P/'daily_cell_features.parquet');d=d[d.target_next_day_frp.notna()&d.date.dt.year.eq(2025)].copy().reset_index(drop=True); y=d.target_next_day_frp.to_numpy(float); logy=np.log1p(y)
train=d.target_date.lt('2025-09-01').to_numpy(); val=(d.target_date.ge('2025-09-01')&d.target_date.lt('2025-11-01')).to_numpy(); test=(d.target_date.ge('2025-11-01')&d.target_date.lt('2026-01-01')).to_numpy(); assert not (train&val).any() and not (train&test).any() and not (val&test).any(); assert (d.target_date-d.date).dt.days.eq(1).all()
features=['frp_median','frp_max','frp_mean','detections','night_share','high_conf_share','prior_count','days_since_prev','year_sin','year_cos','grid_x','grid_y']+[f'{c}_lag{i}' for i in range(1,7) for c in ('frp_median','detections')]+[f'days_ago{i}' for i in range(1,7)]+[f'rolling_{typ}_{w}' for w in (3,7,14) for typ in ('mean','median')]
X=d[features].astype(float); predictions={}; estimators={}; fit_times={}
def back(x):return np.maximum(np.expm1(np.clip(x,0,9)),0)
def metrics(actual,pred):return {'mae_mw':float(mean_absolute_error(actual,pred)),'rmse_mw':float(root_mean_squared_error(actual,pred)),'r2':float(r2_score(actual,pred)),'mae_log1p':float(mean_absolute_error(np.log1p(actual),np.log1p(pred)))}
def add(name,pred):
 predictions[name]=np.asarray(pred,float); print(name,'validation MAE MW:',round(mean_absolute_error(y[val],predictions[name][val]),4),flush=True)
add('Persistence',d.frp_median.to_numpy());add('Rolling median (7 observations)',d.rolling_median_7.to_numpy())
configs={
 'Ridge':make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler(),Ridge(alpha=10)),
 'HistGradientBoosting':HistGradientBoostingRegressor(loss='absolute_error',max_iter=180,max_leaf_nodes=15,min_samples_leaf=15,l2_regularization=1,random_state=SEED),
 'RandomForest':make_pipeline(SimpleImputer(strategy='median',add_indicator=True),RandomForestRegressor(n_estimators=150,max_depth=9,min_samples_leaf=8,n_jobs=3,random_state=SEED,criterion='absolute_error'))}
for name,model in configs.items():
 t=time.time(); model.fit(X.loc[train],logy[train]); pred=back(model.predict(X)); fit_times[name]=time.time()-t;estimators[name]=model;add(name,pred)
# Neural branch: 7 observations including current, with explicit gap and availability mask.
seq=np.zeros((len(d),7,4),np.float32)
for pos,lag in enumerate(range(6,-1,-1)):
 frp=d.frp_median if lag==0 else d[f'frp_median_lag{lag}']; count=d.detections if lag==0 else d[f'detections_lag{lag}']; days=pd.Series(0,index=d.index) if lag==0 else d[f'days_ago{lag}']; mask=frp.notna().to_numpy();seq[:,pos,0]=np.log1p(frp.fillna(0));seq[:,pos,1]=np.log1p(count.fillna(0));seq[:,pos,2]=np.log1p(days.fillna(0));seq[:,pos,3]=mask
imp=SimpleImputer(strategy='median',add_indicator=True); scale=StandardScaler();Xt=scale.fit_transform(imp.fit_transform(X.loc[train]));Xa=scale.transform(imp.transform(X)).astype(np.float32)
seqT=torch.from_numpy(seq);tabT=torch.from_numpy(Xa); targetT=torch.from_numpy(logy.astype(np.float32)); model=TemporalFusionGRU(Xa.shape[1]);opt=torch.optim.AdamW(model.parameters(),lr=.0015,weight_decay=.005);lossfn=torch.nn.SmoothL1Loss(beta=.3); loader=DataLoader(TensorDataset(seqT[train],tabT[train],targetT[train]),batch_size=128,shuffle=True,generator=torch.Generator().manual_seed(SEED));history=[];best=float('inf');best_state=None;stale=0;t=time.time()
for epoch in range(100):
 model.train(); losses=[]
 for ss,xx,yy in loader:
  opt.zero_grad(); loss=lossfn(model(ss,xx),yy);loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);opt.step();losses.append(loss.item())
 model.eval()
 with torch.no_grad(): pv=back(model(seqT[val],tabT[val]).numpy())
 score=mean_absolute_error(y[val],pv);history.append({'epoch':epoch+1,'train_loss':float(np.mean(losses)),'validation_mae_mw':float(score)})
 if score<best-1e-4:best=score;best_state=copy.deepcopy(model.state_dict());stale=0
 else:stale+=1
 if (epoch+1)%10==0:print('GRU epoch',epoch+1,'validation MAE',round(score,4),'best',round(best,4),flush=True)
 if stale>=14:break
model.load_state_dict(best_state);model.eval()
with torch.no_grad(): pred=back(model(seqT,tabT).numpy())
fit_times['TemporalFusionGRU']=time.time()-t;add('TemporalFusionGRU',pred)
# Model choice locked on validation only. Report outer test once for comparisons, do not tune on test.
winner=min(predictions,key=lambda k:mean_absolute_error(y[val],predictions[k][val]));baseline=min(['Persistence','Rolling median (7 observations)'],key=lambda k:mean_absolute_error(y[val],predictions[k][val]));print('Validation-selected model:',winner,'; comparison baseline:',baseline,flush=True)
report={'task':'Forecast next calendar day observed cell median FRP (MW), conditional on at least one detection on both days; no forecast of actual gas volume or event occurrence','split_by':'target_date; train Jan-Aug, validation Sep-Oct, final test Nov-Dec 2025','features':features,'counts':{'train':int(train.sum()),'validation':int(val.sum()),'test':int(test.sum())},'model_selection':'minimum validation MAE in original MW units','winner':winner,'baseline':baseline,'models':{},'neural_parameters':sum(p.numel() for p in model.parameters()),'neural_best_epoch':int(min(history,key=lambda r:r['validation_mae_mw'])['epoch'])}
for name,pred in predictions.items():report['models'][name]={'validation':metrics(y[val],pred[val]),'test':metrics(y[test],pred[test]),'test_heldout':True,'fit_seconds':fit_times.get(name,0)};print(name,'TEST MAE/RMSE:',round(report['models'][name]['test']['mae_mw'],4),round(report['models'][name]['test']['rmse_mw'],4),flush=True)
# Date-block bootstrap comparison to account for same-day dependence.
err=np.abs(y[test]-predictions[baseline][test])-np.abs(y[test]-predictions[winner][test]);day=d.loc[test,'target_date'].to_numpy(); days=np.unique(day); groups=[err[day==x] for x in days];rng=np.random.default_rng(SEED); diffs=[np.concatenate([groups[j] for j in rng.integers(0,len(groups),len(groups))]).mean() for _ in range(1000)];report['test_mae_improvement_vs_baseline_mw']=float(err.mean());report['date_block_bootstrap_95pct_ci_mw']=[float(x) for x in np.quantile(diffs,[.025,.975])]; report['limitations']='Sample conditional on detections both days; no coverage/absence labels, fixed pilot only. Observed FRP is not flare volume. No temporal gas features due to insufficient aligned history. No test tuning.'
for name,est in estimators.items():joblib.dump(est,M/(name.lower()+'.joblib'))
joblib.dump({'imputer':imp,'scaler':scale,'features':features},M/'gru_preprocessor.joblib');torch.save({'state_dict':best_state,'n_features':Xa.shape[1],'hidden':48,'sequence_length':7,'features':features},M/'temporal_gru.pt')
(R/'training_history').mkdir(parents=True, exist_ok=True)
(R/'forecast-benchmark.json').write_text(json.dumps(report,indent=2)+'\n');(R/'training_history'/'gru-training-history.json').write_text(json.dumps(history,indent=2)+'\n');(M/'forecast-selection.json').write_text(json.dumps({'winner':winner,'baseline':baseline,'features':features,'target':report['task'],'validation_selected':True},indent=2)+'\n')
out=d.loc[test,['cell_id','date','target_date','target_next_day_frp']].copy()
for name,pred in predictions.items():out[name]=pred[test]
out.to_parquet(P/'forecast_test_predictions.parquet',index=False)
fig,ax=plt.subplots(figsize=(11,6));names=list(predictions);ax.barh(names,[report['models'][n]['test']['mae_mw'] for n in names],color=['#245bff' if n==winner else '#9aafbd' for n in names]);ax.set(title='Locked held-out forecast benchmark (lower is better)',xlabel='Next-day observed median FRP MAE (MW)');fig.tight_layout();fig.savefig(R/'forecast-benchmark.png',dpi=180);plt.close(fig)
print('Forecast benchmark saved; selected:',winner,flush=True)
