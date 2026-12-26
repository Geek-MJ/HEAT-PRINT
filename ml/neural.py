import torch
from torch import nn
class TemporalFusionGRU(nn.Module):
    """Small recurrent encoder + residual tabular branch; predicts log1p(MW)."""
    def __init__(self,n_features,hidden=48):
        super().__init__();self.gru=nn.GRU(4,hidden,batch_first=True,num_layers=2,dropout=.15)
        self.tabular=nn.Sequential(nn.Linear(n_features,64),nn.LayerNorm(64),nn.SiLU(),nn.Dropout(.15),nn.Linear(64,32),nn.SiLU())
        self.head=nn.Sequential(nn.Linear(hidden+32,48),nn.LayerNorm(48),nn.SiLU(),nn.Dropout(.15),nn.Linear(48,1))
    def forward(self,seq,x):
        _,h=self.gru(seq);return self.head(torch.cat([h[-1],self.tabular(x)],dim=-1)).squeeze(-1)

class TemporalFusionLSTM(nn.Module):
    """LSTM comparison: same feature branches and training protocol as GRU."""
    def __init__(self,n_features,hidden=48):
        super().__init__();self.lstm=nn.LSTM(4,hidden,batch_first=True,num_layers=2,dropout=.15)
        self.tabular=nn.Sequential(nn.Linear(n_features,64),nn.LayerNorm(64),nn.SiLU(),nn.Dropout(.15),nn.Linear(64,32),nn.SiLU())
        self.head=nn.Sequential(nn.Linear(hidden+32,48),nn.LayerNorm(48),nn.SiLU(),nn.Dropout(.15),nn.Linear(48,1))
    def forward(self,seq,x):
        _,(h,c)=self.lstm(seq);return self.head(torch.cat([h[-1],self.tabular(x)],dim=-1)).squeeze(-1)
