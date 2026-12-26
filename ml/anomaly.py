"""Unsupervised anomaly ranking with separate synthetic perturbation sensitivity benchmark."""
from pathlib import Path
import json,copy,random
import numpy as np,pandas as pd,joblib,torch
from sklearn.preprocessing import RobustScaler
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score,average_precision_score
from torch import nn
from torch.utils.data import DataLoader,TensorDataset
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models';M.mkdir(exist_ok=True)
SEED=42;np.random.seed(SEED);random.seed(SEED);torch.manual_seed(SEED);torch.set_num_threads(2)
d=pd.read_parquet(P/'daily_cell_features.parquet');d=d[d.date.dt.year.eq(2025)&d.prior_median_14.notna()&d.prior_count.ge(5)].copy().reset_index(drop=True)
tr=d.date.lt('2025-09-01').to_numpy();va=(d.date.ge('2025-09-01')&d.date.lt('2025-11-01')).to_numpy();te=d.date.ge('2025-11-01').to_numpy()
feature_names=['log_current_median','log_current_max','log_count','log_ratio_baseline','log_max_to_median','log_history_median','log_days_since_previous','night_share']
def feature(frame,factor=1.):
 med=frame.frp_median.to_numpy()*factor; mx=frame.frp_max.to_numpy()*factor; base=frame.prior_median_14.to_numpy();return np.column_stack([np.log1p(med),np.log1p(mx),np.log1p(frame.detections),np.log1p(med)-np.log1p(base),np.log1p(mx)-np.log1p(med),np.log1p(base),np.log1p(frame.days_since_prev.fillna(0)),frame.night_share])
X=feature(d); scaler=RobustScaler(quantile_range=(10,90)).fit(X[tr]); Z=scaler.transform(X).astype(np.float32)
isof=IsolationForest(n_estimators=350,contamination=.05,random_state=SEED,n_jobs=2).fit(Z[tr]);joblib.dump({'scaler':scaler,'model':isof,'feature_names':feature_names},M/'isolation_forest.joblib')
# Denoising bottleneck autoencoder. Fit on historic unlabelled observations; not assumed all truly normal.
net=nn.Sequential(nn.Linear(Z.shape[1],32),nn.LayerNorm(32),nn.GELU(),nn.Linear(32,12),nn.GELU(),nn.Linear(12,3),nn.Linear(3,12),nn.GELU(),nn.Linear(12,32),nn.GELU(),nn.Linear(32,Z.shape[1]));opt=torch.optim.AdamW(net.parameters(),lr=.0015,weight_decay=.001);lossfn=nn.SmoothL1Loss();tensor=torch.from_numpy(Z);loader=DataLoader(TensorDataset(tensor[tr]),batch_size=256,shuffle=True,generator=torch.Generator().manual_seed(SEED));history=[];best=float('inf');stale=0;state=None
for epoch in range(120):
 net.train();ls=[]
 for (x,) in loader:
  opt.zero_grad();noise=torch.randn_like(x)*.04;loss=lossfn(net(x+noise),x);loss.backward();opt.step();ls.append(loss.item())
 net.eval()
 with torch.no_grad(): vl=float(lossfn(net(tensor[va]),tensor[va]).item())
 history.append({'epoch':epoch+1,'train_loss':float(np.mean(ls)),'validation_loss':vl})
 if vl<best-1e-5:best=vl;state=copy.deepcopy(net.state_dict());stale=0
 else:stale+=1
 if (epoch+1)%15==0:print('Autoencoder epoch',epoch+1,'validation loss:',round(vl,5),flush=True)
 if stale>=16:break
net.load_state_dict(state);net.eval();torch.save({'state_dict':state,'input_dim':Z.shape[1],'feature_names':feature_names},M/'anomaly_autoencoder.pt');joblib.dump(scaler,M/'anomaly_scaler.joblib')
def scores(frame,factor=1.):
 z=feature(frame,factor);zs=scaler.transform(z).astype(np.float32); t=torch.from_numpy(zs)
 with torch.no_grad(): ae=((net(t)-t)**2).mean(dim=1).numpy()
 return {'Historical_log_ratio':z[:,3],'IsolationForest':-isof.score_samples(zs),'DenoisingAutoencoder':ae}
base=scores(d); names=list(base); thresholds={n:float(np.quantile(base[n][va],.95)) for n in names};report={'task':'Unsupervised prioritization of unusual observed cell activity. No verified ground-truth anomaly labels. Perturbation benchmark measures sensitivity, not real-world precision or accuracy.','counts':{'train':int(tr.sum()),'validation':int(va.sum()),'test':int(te.sum())},'model_parameters':sum(p.numel() for p in net.parameters()),'synthetic_protocol':'For every heldout original observation, create a paired copy with current-day median and max FRP multiplied by factors 2,3,5; all prior history unchanged. Originals are unlabelled, not verified negatives. Two-dimensional labels are original-vs-perturbed only. Threshold = 95th percentile on unmodified validation observations.','models':{},'production_recommendation':'Use historical_log_ratio as a transparent initial priority signal. IsolationForest and autoencoder are candidate complementary signals; no actual anomaly labels to justify ranking from synthetic scores alone.'}
for name in names:
 v=base[name][te]; summary={'validation_threshold':thresholds[name],'original_unlabelled_test_flag_rate':float(np.mean(v>=thresholds[name])),'synthetic':{}}
 for factor in [2,3,5]:
  changed=scores(d.loc[te],factor)[name];truth=np.r_[np.zeros(len(v)),np.ones(len(changed))];all_scores=np.r_[v,changed];summary['synthetic'][str(factor)]={'auroc_original_vs_perturbed':float(roc_auc_score(truth,all_scores)),'average_precision_balanced_synthetic':float(average_precision_score(truth,all_scores)),'paired_score_increase_rate':float(np.mean(changed>v)),'fraction_perturbed_flagged':float(np.mean(changed>=thresholds[name]))}
 report['models'][name]=summary; print(name,'2x synthetic AUROC',round(summary['synthetic']['2']['auroc_original_vs_perturbed'],3),'3x',round(summary['synthetic']['3']['auroc_original_vs_perturbed'],3),'5x',round(summary['synthetic']['5']['auroc_original_vs_perturbed'],3),flush=True)
(R/'training_history').mkdir(parents=True, exist_ok=True)
(R/'anomaly-benchmark.json').write_text(json.dumps(report,indent=2)+'\n');(R/'training_history'/'autoencoder-training-history.json').write_text(json.dumps(history,indent=2)+'\n');(M/'anomaly-thresholds.json').write_text(json.dumps(thresholds,indent=2)+'\n');out=d.loc[te,['cell_id','date','frp_median','prior_median_14','prior_count','lon','lat']].copy()
for name in names:out[name]=base[name][te];out[name+'_flag']=base[name][te]>=thresholds[name]
out.to_parquet(P/'anomaly_holdout_scores.parquet',index=False); print('Top historical review candidates:'); print(out.nlargest(5,'Historical_log_ratio')[['cell_id','date','frp_median','prior_median_14','Historical_log_ratio']].to_string(index=False),flush=True);print('Anomaly benchmark saved.',flush=True)
