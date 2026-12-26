"""Learn an exceedance curve from measured MW. Evaluation always uses the V1 event."""
import numpy as np
import pandas as pd
from scipy.special import logit
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier
from catboost import CatBoostClassifier

class Exceedance:
    def __init__(self,kind,seed):
        self.kind=kind
        self.seed=seed

    def transform(self,x,m):
        cut=x.trigger_mw*m
        cols=['frp_median','frp_max','frp_last','frp_min','rolling_mean_7','rolling_mean_30',
            'rolling_max_7','rolling_std_7','rolling_std_30','rolling_median_3','rolling_median_14',
            'rolling_median_30','expanding_median','neighbor_median_frp','ewm_median_proxy','night_mw']
        f={c:x[c] for c in ['night_share','area','high_conf_share','n20_share','sensor_count',
                   'ti4_median','thermal_band_difference','obs_rate_14','days_since_prev','prior_count',
                   'neighbor_observed_cells','detections','geom_1_scan_median','diff_area',
                   'varlog_7','varlog_30','event_rate_30','phase','year_sin','year_cos','edge_min']}
        for c in cols:
            f['frac_'+c]=x[c]/cut
        f['cut']=cut
        hist=np.column_stack([x.frp_median]+[x[f'frp_median_lag{i}'] for i in range(1,15)])
        for k in [3,7,15]:
            val=hist[:,:k]
            f[f'exceed_{k}']=(val>=cut.to_numpy()[:,None]).sum(1)
            f[f'near_{k}']=(val>=.7*cut.to_numpy()[:,None]).sum(1)
            f[f'max_{k}']=np.nanmax(val,axis=1)/cut
        return pd.DataFrame(f,index=x.index)
    def fit(self,x,frp):
        factors=[.60,.78,1.,1.24,1.6]
        expanded=pd.concat([self.transform(x,m) for m in factors],ignore_index=True)
        yy=np.concatenate([(frp>=x.trigger_mw.to_numpy()*m).astype(int) for m in factors])
        # Do not let the additional cutoffs dominate the intended probability.
        w=np.repeat([.3,.5,1.5,.5,.3],len(x))
        if self.kind=='xgb':
            model=XGBClassifier(n_estimators=380,max_depth=4,learning_rate=.04,reg_lambda=10,
                min_child_weight=15,colsample_bytree=.8,subsample=.82,tree_method='hist',
                random_state=self.seed,n_jobs=3)
        else:
            model=CatBoostClassifier(iterations=370,depth=5,learning_rate=.045,l2_leaf_reg=12,
                random_seed=self.seed,thread_count=3,verbose=False,allow_writing_files=False)
        model.fit(expanded,yy,sample_weight=w)
        self.model=model
        return self
    def predict_proba(self,x):
        return self.model.predict_proba(self.transform(x,1.))
