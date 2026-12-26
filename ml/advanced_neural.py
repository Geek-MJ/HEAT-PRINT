import torch
from torch import nn
class TemporalResidualNet(nn.Module):
    """Custom temporal dilated convolutions, masked attention pooling, tabular fusion, residual log-FRP."""
    def __init__(self,n_features,hidden=48):
        super().__init__()
        self.inp=nn.Conv1d(5,hidden,1)
        self.blocks=nn.ModuleList(nn.Sequential(nn.Conv1d(hidden,hidden,3,padding=d,dilation=d),nn.GroupNorm(6,hidden),nn.GELU(),nn.Dropout(.10)) for d in (1,2,4))
        self.attn=nn.Linear(hidden,1)
        self.tab=nn.Sequential(nn.Linear(n_features,96),nn.LayerNorm(96),nn.GELU(),nn.Dropout(.15),nn.Linear(96,48),nn.GELU())
        self.head=nn.Sequential(nn.Linear(hidden+48,64),nn.LayerNorm(64),nn.GELU(),nn.Dropout(.1),nn.Linear(64,1))
    def forward(self,seq,x,base):
        h=self.inp(seq.transpose(1,2))
        for b in self.blocks:h=h+b(h)
        h=h.transpose(1,2)
        score=self.attn(h).squeeze(-1).masked_fill(seq[:,:,4]==0,-1e4)
        pooled=(h*torch.softmax(score,dim=1).unsqueeze(-1)).sum(dim=1)
        return base+self.head(torch.cat([pooled,self.tab(x)],1)).squeeze(-1)
