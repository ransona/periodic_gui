import json
from pathlib import Path
import numpy as np
import sys
sys.path.insert(0, str(Path(__file__).parents[1]))
from periodic_gui import experiment_info, run_analysis

USER='adamranson'; EXP='2026-09-23_06_ESYB190'; SOURCE='P1/R001/suite2p/plane0'

def check(cfg):
    updates=[]
    out=run_analysis(cfg, lambda *x: updates.append(x))
    assert out.exists() and (out/'config.json').exists()
    for name in ['average_cycle_raw.npy','average_cycle_dff.npy','fft_maps.npz','spectrum.npz','phase_map.png','power_over_f0_map.png','spectrum_0to1hz.png']:
        assert (out/name).exists(), name
    raw=np.load(out/'average_cycle_raw.npy'); dff=np.load(out/'average_cycle_dff.npy'); z=np.load(out/'fft_maps.npz')
    assert raw.ndim==3 and dff.shape==raw.shape and z['phase'].shape==raw.shape[1:]
    return out

def main():
    processed,raw,sources,conditions=experiment_info(USER,EXP)
    assert sources and conditions
    base={'user_id':USER,'experiment_id':EXP,'source':SOURCE,'period':5.0,'duration':10.0,'exclude':0.0,'frequency':None,'spatial_sigma':0.0,'spatial_radius':0,'temporal':1,'circular':True,'detrend':30.0,'downsample':1,'baseline_floor':100.0}
    configs=[base, {**base,'spatial_sigma':1.0,'spatial_radius':2}, {**base,'temporal':5}, {**base,'temporal':10,'spatial_sigma':2.0,'spatial_radius':4}, {**base,'downsample':4,'frequency':0.2}]
    outs=[check(c) for c in configs]
    cached=check(configs[0]); assert cached == outs[0]
    print(json.dumps({'sources':len(sources),'conditions':len(conditions),'rounds':5,'cached_reuse':True,'runs':[str(x) for x in outs]}))

if __name__=='__main__': main()
