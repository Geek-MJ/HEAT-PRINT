"""One-hop spatial graph attention over actual observed neighbours, plus temporal and tabular residual branches."""
import numpy as np,pandas as pd,torch
from torch import nn
NODE=['frp_median','frp_max','detections','rolling_median_7','prior_count','days_since_prev','night_share','high_conf_share']
OFFSETS=[(x,y) for x in (-1,0,1) for y in (-1,0,1) if x or y]
def graph_inputs(rows,all_days):
 # Neighbour context contains all observed origin-day cells, including unlabeled ones.
 cols=['date','grid_x','grid_y'];src=all_days[cols+NODE].copy()
 assert not src.duplicated(cols).any()
 anchor=rows[cols].reset_index(drop=True);n=np.zeros((len(anchor),8,len(NODE)),np.float32);mask=np.zeros((len(anchor),8),bool)
 for j,(dx,dy) in enumerate(OFFSETS):
  a=anchor.copy();a['grid_x']+=dx;a['grid_y']+=dy
  matched=a.merge(src,on=cols,how='left',validate='many_to_one')
  mask[:,j]=matched.frp_median.notna().to_numpy();n[:,j]=np.log1p(np.maximum(matched[NODE].fillna(0).to_numpy(float),0))
 return n,mask
def sequences(d):
 seq=np.zeros((len(d),14,5),np.float32)
 for pos,lag in enumerate(range(13,-1,-1)):
  frp=d.frp_median if lag==0 else d[f'frp_median_lag{lag}'];mx=d.frp_max if lag==0 else d[f'frp_max_lag{lag}'];ct=d.detections if lag==0 else d[f'detections_lag{lag}'];days=pd.Series(0,index=d.index) if lag==0 else d[f'days_ago{lag}']
  seq[:,pos,0]=np.log1p(frp.fillna(0));seq[:,pos,1]=np.log1p(mx.fillna(0));seq[:,pos,2]=np.log1p(ct.fillna(0));seq[:,pos,3]=np.log1p(days.fillna(0));seq[:,pos,4]=frp.notna()
 return seq
class SpatialTemporalGraphNet(nn.Module):
 def __init__(self,n_features):
  super().__init__();self.gru=nn.GRU(5,32,batch_first=True);self.node=nn.Sequential(nn.Linear(8,32),nn.LayerNorm(32),nn.GELU());self.tab=nn.Sequential(nn.Linear(n_features,64),nn.LayerNorm(64),nn.GELU(),nn.Dropout(.15),nn.Linear(64,32),nn.GELU());self.query=nn.Linear(64,32);self.graph_value=nn.Linear(32,32);self.head=nn.Sequential(nn.Linear(96,64),nn.LayerNorm(64),nn.GELU(),nn.Dropout(.15),nn.Linear(64,1))
 def forward(self,seq,x,nbr,mask,base):
  _,h=self.gru(seq);t=h[-1];a=self.tab(x);nodes=self.node(nbr);q=self.query(torch.cat([t,a],1));score=(nodes*q[:,None]).sum(-1)/32**.5;w=torch.softmax(score.masked_fill(~mask,-1e4),1)*mask;v=(w[:,:,None]*self.graph_value(nodes)).sum(1);return base+self.head(torch.cat([t,a,v],1)).squeeze(-1)
