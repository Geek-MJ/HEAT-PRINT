from pathlib import Path
import numpy as np,pandas as pd,torch,joblib,json,copy
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error,root_mean_squared_error
from torch.utils.data import DataLoader,TensorDataset
from spatial_neural import SpatialTemporalGraphNet,graph_inputs,sequences
ROOT=Path(__file__).resolve().parents[1];P=ROOT/'data/processed';R=ROOT/'reports';M=ROOT/'models/spatial_graph';M.mkdir(exist_ok=True)
torch.manual_seed(42);np.random.seed(42);torch.set_num_threads(3)
all_days=pd.read_parquet(P/'noaa_full_daily_features.parquet');all_days=all_days[all_days.date.lt('2026-04-01')&all_days.sensor_family.eq(0)].copy()
d=all_days[all_days.target_next_day_frp.notna()&all_days.target_date.lt('2026-04-01')].copy().reset_index(drop=True)
features=[c for c in d.select_dtypes(include='number') if c not in ('target_next_day_frp','grid_x','grid_y')]
tr=d.target_date.lt('2025-09-01').to_numpy();va=d.target_date.between('2025-09-01','2025-10-31').to_numpy();cal=d.target_date.between('2025-11-01','2025-12-31').to_numpy();dev=d.target_date.between('2026-01-01','2026-03-31').to_numpy()
X=d[features].astype(float);imp=SimpleImputer(strategy='median',add_indicator=True);sc=StandardScaler();sc.fit(imp.fit_transform(X.loc[tr]));x=sc.transform(imp.transform(X)).astype(np.float32);n,mask=graph_inputs(d,all_days);seq=sequences(d);base=d.rolling_median_7.to_numpy(float);y=d.target_next_day_frp.to_numpy(float)
S=torch.from_numpy(seq);T=torch.from_numpy(x);N=torch.from_numpy(n);A=torch.from_numpy(mask);B=torch.tensor(np.log1p(base),dtype=torch.float32);Y=torch.tensor(np.log1p(y),dtype=torch.float32)
net=SpatialTemporalGraphNet(x.shape[1]);opt=torch.optim.AdamW(net.parameters(),lr=.001,weight_decay=.005);lossfn=torch.nn.SmoothL1Loss(beta=.3);loader=DataLoader(TensorDataset(S[tr],T[tr],N[tr],A[tr],B[tr],Y[tr]),batch_size=256,shuffle=True,generator=torch.Generator().manual_seed(42));best=float('inf');stale=0;state=None
def back(z):return np.maximum(np.expm1(np.clip(z,0,9)),0)
for epoch in range(50):
 net.train()
 for s,t,n,a,b,z in loader:
  opt.zero_grad();loss=lossfn(net(s,t,n,a,b),z);loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),1);opt.step()
 net.eval()
 with torch.no_grad():p=back(net(S[va],T[va],N[va],A[va],B[va]).numpy())
 score=float(mean_absolute_error(y[va],p))
 if score<best-1e-4:best=score;state=copy.deepcopy(net.state_dict());stale=0
 else:stale+=1
 if (epoch+1)%5==0:print('graph epoch',epoch+1,'val',score,'best',best,flush=True)
 if stale>=8:break
net.load_state_dict(state);net.eval()
with torch.no_grad():v=back(net(S,T,N,A,B).numpy())
def stat(p):return {'validation_mae_mw':float(mean_absolute_error(y[va],p[va])),'q1_development_mae_mw':float(mean_absolute_error(y[dev],p[dev])),'q1_rmse_mw':float(root_mean_squared_error(y[dev],p[dev])),'robust_development_score':float((mean_absolute_error(y[va],p[va])/mean_absolute_error(y[va],base[va])+mean_absolute_error(y[dev],p[dev])/mean_absolute_error(y[dev],base[dev]))/2)}
metrics={'spatial_graph':stat(v),'Rolling median 7':stat(base)};winner=min(metrics,key=lambda n:metrics[n]['robust_development_score']);q=float(np.quantile(np.abs(y[cal]-(v if winner=='spatial_graph' else base)[cal]),.9,method='higher'))
torch.save({'state_dict':state,'n_features':x.shape[1]},M/'graph.pt');joblib.dump({'features':features,'imputer':imp,'scaler':sc},M/'graph_preprocessor.joblib');r={'selection':{'selected':winner,'baseline':'Rolling median 7','features':features,'selection_metric':'Normalized development MAE, no final holdout'},'models':metrics,'development_comparison':{'calibration_absolute_error_q90_mw':q},'parameters':sum(p.numel() for p in net.parameters()),'observed_neighbor_fraction':float(mask.any(axis=1).mean()),'note':'One-hop observed-cell graph, same origin day only, no absent-cell zero power assumptions.'};(R/'spatial_graph-benchmark.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2),flush=True)
