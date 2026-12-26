"""Convolutional or gated history encoder with a compact tabular branch."""
import torch
from torch import nn
import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler
from sklearn.pipeline import make_pipeline

def history_columns():
    return [f'{c}_lag{i}' for i in range(1,15) for c in ('frp_median','frp_max','detections')]+[
        f'days_ago{i}' for i in range(1,15)]+['frp_median','frp_max','detections','trigger_mw']

def sequence(x):
    channels=[]
    for i in range(14,-1,-1):
        col='' if i==0 else f'_lag{i}'
        mw=x['frp_median'+col].to_numpy()
        hi=x['frp_max'+col].to_numpy()
        count=x['detections'+col].to_numpy()
        days=x['days_ago'+str(i)].to_numpy() if i else np.zeros(len(x))
        threshold=x.trigger_mw.to_numpy()
        channels.append(np.stack([np.log1p(mw)-np.log1p(threshold),np.log1p(hi)-np.log1p(threshold),
                    np.log1p(count),np.log1p(days)/4,np.isfinite(mw).astype(float),(mw>=threshold).astype(float)],axis=1))
    seq=np.stack(channels,axis=1)
    return torch.as_tensor(np.clip(np.nan_to_num(seq),-6,6),dtype=torch.float32)

class EventNet(nn.Module):
    def __init__(self,n,mode):
        super().__init__()
        self.mode=mode
        if mode=='tcn':
            self.net=nn.Sequential(nn.Conv1d(6,24,3,padding=1),nn.GELU(),
                          nn.Conv1d(24,24,3,padding=2,dilation=2),nn.GELU(),
                          nn.Conv1d(24,24,3,padding=4,dilation=4),nn.GELU())
        else:
            self.net=nn.GRU(6,24,batch_first=True)
        self.attn=nn.Linear(24,1)
        self.small=nn.Sequential(nn.Linear(n,48),nn.LayerNorm(48),nn.SiLU(),nn.Dropout(.25))
        self.output=nn.Sequential(nn.Linear(48+48,32),nn.SiLU(),nn.Dropout(.20),nn.Linear(32,1))

    def forward(self,s,x):
        h=self.net(s.transpose(1,2)).transpose(1,2) if self.mode=='tcn' else self.net(s)[0]
        weights=self.attn(h).masked_fill(s[:,:,4:5]<.5,-1e4).softmax(dim=1)
        pooled=(weights*h).sum(1)
        return self.output(torch.cat([pooled,h[:,-1],self.small(x)],dim=1)).squeeze(1)

class NeuralRisk:
    def __init__(self,cols,mode,seed=421,epochs=12):
        self.cols=cols
        self.mode=mode
        self.seed=seed
        self.epochs=epochs
        self.scale=make_pipeline(SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True),
                                 RobustScaler(quantile_range=(10,90)))
    def data(self,x):
        f=self.scale.transform(x[self.cols]).clip(-4,4)
        return sequence(x),torch.as_tensor(f,dtype=torch.float32)
    def fit(self,x,y):
        torch.set_num_threads(3)
        torch.manual_seed(self.seed)
        self.scale.fit(x[self.cols])
        s,m=self.data(x)
        y=torch.as_tensor(y.copy(),dtype=torch.float32)
        net=EventNet(m.shape[1],self.mode)
        opt=torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.008)
        sched=torch.optim.lr_scheduler.CosineAnnealingLR(opt,T_max=self.epochs,eta_min=.0002)
        loss=nn.BCEWithLogitsLoss(pos_weight=torch.tensor(2.))
        for epoch in range(self.epochs):
            for ix in torch.randperm(len(x)).split(384):
                val=loss(net(s[ix],m[ix]),y[ix])
                opt.zero_grad()
                val.backward()
                nn.utils.clip_grad_norm_(net.parameters(),2)
                opt.step()
            sched.step()
        self.network=net.eval()
        return self
    def predict_proba(self,x):
        with torch.no_grad():
            s,m=self.data(x)
            p=torch.cat([self.network(a,b).sigmoid() for a,b in zip(s.split(512),m.split(512))]).numpy()
        return np.stack([1-p,p],axis=1)
