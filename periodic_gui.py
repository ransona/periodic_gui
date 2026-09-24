#!/usr/bin/env python3
from __future__ import annotations
import csv, hashlib, json, os, threading, queue
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
import numpy as np
import scipy.io as sio
from scipy.ndimage import gaussian_filter, uniform_filter1d
import matplotlib.pyplot as plt
import imageio.v2 as imageio


def resolve(user, exp):
    from preprocess_pipeline.shared import paths
    return paths.find_paths(user, exp)


def experiment_info(user, exp):
    _, _, _, processed, raw = resolve(user, exp)
    processed, raw = Path(processed), Path(raw)
    sources=[]
    for p in sorted(processed.glob("P*/R*/suite2p/plane*")):
        if (p/'ops.npy').exists() and (p/'data.bin').exists(): sources.append(str(p.relative_to(processed)))
    trial_file=raw/f'{exp}_all_trials.csv'
    with trial_file.open(newline='') as f: trials=list(csv.DictReader(f))
    groups={}
    for row in trials:
        key=json.dumps({k:v for k,v in row.items() if v not in ('',None)},sort_keys=True)
        groups.setdefault(key,row)
    return processed,raw,sources,list(groups.values())


def run_analysis(cfg, progress):
    processed, raw, _, trials = experiment_info(cfg['user_id'],cfg['experiment_id'])
    source=processed/cfg['source']; ops=np.load(source/'ops.npy',allow_pickle=True).item(); ly,lx=int(ops['Ly']),int(ops['Lx']); times=np.load(source/'timeline_frame_times.npy'); n=min(len(times),(source/'data.bin').stat().st_size//(2*ly*lx)); times=times[:n]; fs=1/float(np.median(np.diff(times))); movie=np.memmap(source/'data.bin',dtype=np.int16,mode='r',shape=(n,ly,lx))
    tl=sio.loadmat(raw/f"{cfg['experiment_id']}_Timeline.mat",simplify_cells=True)['timelineSession']; names=list(tl['chNames']); b=tl['daqData'][:,names.index('Bonvision')]; bt=tl['time']; th=(b.min()+b.max())/2; ix=np.where((b[1:]>th)&(b[:-1]<=th))[0]+1; onset=cfg.get('onset') or float(bt[ix[0]])
    period=float(cfg['period']); start=onset+float(cfg['exclude']); duration=float(cfg['duration'])-float(cfg['exclude']); ncyc=int(duration//period); ncycle=max(2,int(round(period*fs))); rel=np.arange(ncycle)/fs; starts=start+np.arange(ncyc)*period; starts=starts[starts+rel[-1]<=times[-1]]; raw_cycle=np.zeros((ncycle,ly,lx),np.float32)
    for j,s in enumerate(starts):
        fi=np.abs(times[:,None]-(s+rel)[None,:]).argmin(axis=0); raw_cycle+=movie[fi].astype(np.float32); progress(j+1,len(starts),'cycles')
    raw_cycle/=len(starts); mean=raw_cycle.mean(0); dff=(raw_cycle-mean)/np.maximum(mean,float(cfg['baseline_floor']));
    if cfg['spatial_sigma']>0: dff=gaussian_filter(dff,(0,cfg['spatial_sigma'],cfg['spatial_sigma']),radius=(0,cfg['spatial_radius'],cfg['spatial_radius']),mode='nearest')
    if cfg['temporal']>1:
        if cfg['circular']:
            h=cfg['temporal']//2; p=np.concatenate([dff[-h:],dff,dff[:h]]); dff=np.stack([p[i:i+cfg['temporal']].mean(0) for i in range(len(dff))])
        else: dff=uniform_filter1d(dff,size=cfg['temporal'],axis=0,mode='nearest')
    if cfg['detrend']>0: dff-=uniform_filter1d(dff,size=max(3,int(round(cfg['detrend']*fs))),axis=0,mode='nearest')
    if cfg['downsample']>1:
        ds=cfg['downsample']; h,w=dff.shape[1]//ds,dff.shape[2]//ds; dff=dff[:,:h*ds,:w*ds].reshape(len(dff),h,ds,w,ds).mean((2,4)); raw_cycle=raw_cycle[:,:h*ds,:w*ds].reshape(len(raw_cycle),h,ds,w,ds).mean((2,4))
    freq=np.fft.rfftfreq(len(dff),1/fs); ft=np.fft.rfft(dff,axis=0); target=cfg.get('frequency') or 1/period; k=int(np.argmin(abs(freq-target))); amp=abs(ft[k]); phase=np.angle(ft[k]); power=amp**2; f0=abs(ft[0])**2; spectrum=np.mean(abs(ft)**2,axis=(1,2));
    run_hash=hashlib.sha1(json.dumps(cfg,sort_keys=True).encode()).hexdigest()[:10]; out=processed/'periodic'/f'run_{run_hash}'; out.mkdir(parents=True,exist_ok=True); cfg={**cfg,'resolved_onset':onset,'sampling_frequency':fs,'selected_frequency':float(freq[k]),'cycles':len(starts),'shape':list(dff.shape)}; (out/'config.json').write_text(json.dumps(cfg,indent=2)); np.save(out/'average_cycle_raw.npy',raw_cycle); np.save(out/'average_cycle_dff.npy',dff); np.savez_compressed(out/'fft_maps.npz',phase=phase,amplitude=amp,power_over_f0=power/np.maximum(f0,1e-12),frequencies_hz=freq,mean_power=spectrum); np.savez_compressed(out/'spectrum.npz',frequencies_hz=freq,mean_power=spectrum)
    lo,hi=np.percentile(dff,[1,99]); with_writer=out/'average_cycle_dff.mp4'; frames=np.clip((dff-lo)/(hi-lo)*255,0,255).astype('uint8');
    with imageio.get_writer(with_writer,fps=fs,codec='libx264',quality=8) as wr:
        for i,frame in enumerate(frames): wr.append_data(frame)
    fig,ax=plt.subplots(); ax.imshow(phase,cmap='hsv',vmin=-np.pi,vmax=np.pi); fig.colorbar(ax.images[0],ax=ax,label='Phase (rad)'); fig.savefig(out/'phase_map.png',dpi=180); plt.close(fig); fig,ax=plt.subplots(); ax.imshow(power/np.maximum(f0,1e-12),cmap='magma'); fig.colorbar(ax.images[0],ax=ax,label='Power / F0'); fig.savefig(out/'power_over_f0_map.png',dpi=180); plt.close(fig); pos=(freq>0)&(freq<=1); fig,ax=plt.subplots(); ax.plot(freq[pos],spectrum[pos]); ax.axvline(target,color='k',ls=':'); ax.set(xlim=(0,1),xlabel='Frequency (Hz)',ylabel='Mean power'); fig.savefig(out/'spectrum_0to1hz.png',dpi=180); plt.close(fig); (out/'README.txt').write_text('Configuration is in config.json. Outputs: average_cycle_raw.npy, average_cycle_dff.npy, average_cycle_dff.mp4, fft_maps.npz, spectrum.npz, phase_map.png, power_over_f0_map.png, spectrum_0to1hz.png.\n')
    return out


class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('periodicGUI'); self.geometry('1100x760'); self.q=queue.Queue(); self.runs=[]; self.conditions=[]; self._build()
    def _build(self):
        top=ttk.Frame(self); top.pack(fill='x',padx=8,pady=8); self.user=self._entry(top,'User ID','adamranson',0); self.exp=self._entry(top,'Experiment ID','',2); ttk.Button(top,text='Load',command=self.load).grid(row=0,column=4,padx=8); self.status=ttk.Label(top,text='Enter an experiment and load it'); self.status.grid(row=1,column=0,columnspan=6,sticky='w')
        left=ttk.Frame(self); left.pack(side='left',fill='y',padx=8); ttk.Label(left,text='Sources / planes').pack(anchor='w'); self.sources=tk.Listbox(left,height=8,width=36); self.sources.pack(); ttk.Label(left,text='Stimulus conditions').pack(anchor='w',pady=(12,0)); self.conds=tk.Listbox(left,height=12,width=36); self.conds.pack(); self.conds.bind('<<ListboxSelect>>',self.show_condition); ttk.Label(left,text='Cached runs').pack(anchor='w',pady=(12,0)); self.runsbox=tk.Listbox(left,height=8,width=36); self.runsbox.pack(); self.runsbox.bind('<<ListboxSelect>>',self.show_run)
        right=ttk.Frame(self); right.pack(side='left',fill='both',expand=True,padx=8); self.info=tk.Text(right,height=12); self.info.pack(fill='x'); form=ttk.LabelFrame(right,text='Analysis settings'); form.pack(fill='x',pady=8); self.fields={}; specs=[('period','Stimulus period (s)','5'),('duration','Stimulus duration (s)','300'),('exclude','Exclude initial stimulus time (s)','0'),('frequency','Analysis frequency (Hz)',''),('spatial_sigma','Gaussian sigma (pixels)','0'),('spatial_radius','Gaussian radius (pixels)','0'),('temporal','Temporal window (frames)','1'),('detrend','Detrend window (s)','30'),('downsample','Spatial downsample factor','1'),('baseline_floor','Baseline floor','100')]
        for i,(key,label,val) in enumerate(specs): self.fields[key]=self._entry(form,label,val,i%2*2,i//2)
        self.circular=tk.BooleanVar(value=True); ttk.Checkbutton(form,text='Circular temporal smoothing',variable=self.circular).grid(row=5,column=0,columnspan=2,sticky='w'); ttk.Button(form,text='Run FFT analysis',command=self.run).grid(row=5,column=2,padx=8); self.progress=ttk.Progressbar(right,mode='determinate'); self.progress.pack(fill='x'); ttk.Button(right,text='Open selected run folder',command=self.open_run).pack(anchor='e',pady=5)
    def _entry(self,parent,label,value,col,row=0): ttk.Label(parent,text=label).grid(row=row,column=col,sticky='w'); e=ttk.Entry(parent,width=20); e.insert(0,value); e.grid(row=row+1,column=col, padx=4,pady=2); return e
    def load(self):
        try: p,r,s,c=experiment_info(self.user.get(),self.exp.get()); self.sources.delete(0,'end'); [self.sources.insert('end',x) for x in s]; self.conditions=c; self.conds.delete(0,'end'); [self.conds.insert('end',f"{i+1}: x={x.get('F1_x')} y={x.get('F1_y')} stim={x.get('stim')}") for i,x in enumerate(c)]; self.info.delete('1.0','end'); self.info.insert('end',f'Processed: {p}\nRaw: {r}\nConditions: {len(c)}\n'); self.refresh_runs(p); self.status.config(text='Loaded')
        except Exception as e: messagebox.showerror('Load failed',str(e))
    def show_condition(self,*_):
        if self.conds.curselection(): self.info.delete('1.0','end'); self.info.insert('end',json.dumps(self.conditions[self.conds.curselection()[0]],indent=2))
    def refresh_runs(self,p):
        self.runsbox.delete(0,'end'); self.runs=[]; root=p/'periodic'; root.mkdir(exist_ok=True); self.runs=sorted(root.glob('run_*')); [self.runsbox.insert('end',x.name) for x in self.runs]
    def show_run(self,*_):
        if self.runsbox.curselection():
            p=self.runs[self.runsbox.curselection()[0]]/'config.json'; self.info.delete('1.0','end'); self.info.insert('end',p.read_text() if p.exists() else 'No configuration')
    def run(self):
        cfg={'user_id':self.user.get(),'experiment_id':self.exp.get(),'source':self.sources.get(self.sources.curselection()[0]) if self.sources.curselection() else 'P1/R001/suite2p/plane0','period':float(self.fields['period'].get()),'duration':float(self.fields['duration'].get()),'exclude':float(self.fields['exclude'].get()),'frequency':float(self.fields['frequency'].get()) if self.fields['frequency'].get() else None,'spatial_sigma':float(self.fields['spatial_sigma'].get()),'spatial_radius':int(self.fields['spatial_radius'].get()),'temporal':int(self.fields['temporal'].get()),'circular':self.circular.get(),'detrend':float(self.fields['detrend'].get()),'downsample':int(self.fields['downsample'].get()),'baseline_floor':float(self.fields['baseline_floor'].get())}; self.progress['value']=0; self.status.config(text='Running…'); threading.Thread(target=self.worker,args=(cfg,),daemon=True).start(); self.after(100,self.poll)
    def worker(self,cfg):
        try: run_analysis(cfg,lambda done,total,kind:self.q.put(('progress',done,total,kind))); self.q.put(('done',None))
        except Exception as e: self.q.put(('error',str(e)))
    def poll(self):
        try:
            while True:
                x=self.q.get_nowait();
                if x[0]=='progress': self.progress['maximum']=x[2]; self.progress['value']=x[1]; self.status.config(text=f'{x[3]}: {x[1]}/{x[2]}')
                elif x[0]=='done': self.status.config(text='Finished; reload to see cached run'); messagebox.showinfo('Finished','Analysis complete and cached.')
                else: messagebox.showerror('Analysis failed',x[1])
        except queue.Empty: self.after(100,self.poll)
    def open_run(self):
        if self.runsbox.curselection(): os.system(f'xdg-open "{self.runs[self.runsbox.curselection()[0]]}"')


if __name__=='__main__': App().mainloop()
