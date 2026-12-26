from sequence_model import NeuralRisk,history_columns
from train import sets,run

def configs(d):
    _,_,small=sets(d)
    cols=sorted(set(small+history_columns()))
    for net,seed in [('tcn',42),('gru',77),('tcn',193)]:
        yield f'{net}_{seed}',NeuralRisk(small,net,seed),cols,'flat'

if __name__=='__main__':
    run(configs,'neural')
