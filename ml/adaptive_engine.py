"""Portable residual forecasters and a causal, constrained mixture-of-experts gate."""
import numpy as np
from scipy.special import softmax
from scipy.optimize import minimize
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor
GATE_FEATURES=['rolling_median_7','prior_count','days_since_prev','rolling_std_7','neighbor_observed_cells','sensor_count','neighbor_median_frp','frp_median']
NAMES=['rolling','xgb_direct_mw','xgb_log','xgb_residual_log']
def back(x):return np.maximum(np.expm1(np.clip(x,0,9)),0)
def base_fit(d,features):
 X=d[features].astype(float);y=d.target_next_day_frp.to_numpy(float);b=np.log1p(d.rolling_median_7.to_numpy(float))
 kwargs=dict(n_estimators=300,max_depth=4,learning_rate=.035,subsample=.85,colsample_bytree=.8,reg_lambda=5,min_child_weight=7,tree_method='hist',n_jobs=4,random_state=42)
 models={}
 for n,objective,target in [('xgb_direct_mw','reg:absoluteerror',y),('xgb_log','reg:squarederror',np.log1p(y)),('xgb_residual_log','reg:absoluteerror',np.log1p(y)-b)]:
  m=XGBRegressor(**kwargs,objective=objective);m.fit(X,target);models[n]=m
 return models
def member_predictions(d,features,models):
 X=d[features].astype(float);base=d.rolling_median_7.to_numpy(float);return np.column_stack([base,np.maximum(models['xgb_direct_mw'].predict(X),0),back(models['xgb_log'].predict(X)),back(np.log1p(base)+models['xgb_residual_log'].predict(X))])
def gate_matrix(d):
 x=d[GATE_FEATURES].astype(float).to_numpy();return np.log1p(np.maximum(x,0))
def gate_fit(d,pred):
 imp=SimpleImputer(strategy='median');sc=StandardScaler();g=sc.fit_transform(imp.fit_transform(gate_matrix(d)));g=np.column_stack([np.ones(len(g)),np.clip(g,-5,5)]);y=d.target_next_day_frp.to_numpy(float)
 k=pred.shape[1];p=g.shape[1]
 def obj(flat):
  w=softmax(g@flat.reshape(p,k),axis=1);err=(pred*w).sum(1)-y;return np.sqrt(err**2+.03**2).mean()+.006*np.mean(flat**2)
 fit=minimize(obj,np.zeros(p*k),method='L-BFGS-B',options={'maxiter':250});return {'imputer':imp,'scaler':sc,'weights':fit.x.reshape(p,k),'converged':bool(fit.success)}
def gate_predict(d,pred,gate):
 g=gate['scaler'].transform(gate['imputer'].transform(gate_matrix(d)));g=np.column_stack([np.ones(len(g)),np.clip(g,-5,5)]);w=softmax(g@gate['weights'],axis=1);return (pred*w).sum(1),w
def predict_bundle(d,bundle,name):
 p=member_predictions(d,bundle['features'],bundle['members'])
 if name in NAMES:return p[:,NAMES.index(name)]
 if name=='uniform_blend':return p.mean(axis=1)
 if name=='adaptive_gate':return gate_predict(d,p,bundle['gate'])[0]
 raise ValueError(name)
