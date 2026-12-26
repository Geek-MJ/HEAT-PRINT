"""Frozen extra-satellite-trained neural and tree ensemble, NOAA inference rows."""
import json,joblib,torch,numpy as np,pandas as pd
from advanced_neural import TemporalResidualNet
def predict_snpp(d,artifact):
    lock=json.loads((artifact/'selection.json').read_text())
    X=d[lock['features']].astype(float)
    def back(v):return np.maximum(np.expm1(np.clip(v,0,9)),0)
    def member(n):
        if n=='Rolling median 7':return d.rolling_median_7.to_numpy(float)
        if n=='HEATPRINT_TCN_attention':
            pre=joblib.load(artifact/'temporal_preprocessor.joblib')
            xx=pre['scaler'].transform(pre['imputer'].transform(X)).astype(np.float32)
            seq=np.zeros((len(d),14,5),np.float32)
            for pos,lag in enumerate(range(13,-1,-1)):
                frp=d.frp_median if lag==0 else d[f'frp_median_lag{lag}']
                mx=d.frp_max if lag==0 else d[f'frp_max_lag{lag}']
                ct=d.detections if lag==0 else d[f'detections_lag{lag}']
                days=pd.Series(0,index=d.index) if lag==0 else d[f'days_ago{lag}']
                for i,v in enumerate([frp,mx,ct,days]):seq[:,pos,i]=np.log1p(v.fillna(0))
                seq[:,pos,4]=frp.notna()
            ck=torch.load(artifact/'temporal_residual.pt',map_location='cpu',weights_only=True)
            net=TemporalResidualNet(ck['n_features']);net.load_state_dict(ck['state_dict']);net.eval()
            with torch.no_grad():return back(net(torch.from_numpy(seq),torch.from_numpy(xx),torch.tensor(np.log1p(d.rolling_median_7.to_numpy()),dtype=torch.float32)).numpy())
        b=joblib.load(artifact/(n+'.joblib'));v=b['model'].predict(X);return back(v) if b['log_target'] else np.maximum(v,0)
    return sum(w*member(n) for w,n in zip(lock['blend_weights'],lock['blend_members']) if w>0)
