#!/usr/bin/env python3
from __future__ import annotations
import csv, hashlib, json, os, threading, queue
from datetime import date
from pathlib import Path
import tkinter as tk
from tkinter import simpledialog
from tkinter import ttk, messagebox
import numpy as np
import scipy.io as sio
from scipy.ndimage import gaussian_filter, uniform_filter1d
import matplotlib
matplotlib.use('Agg')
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
    pipeline_version=9
    cache_key=hashlib.sha1(json.dumps({**cfg,'pipeline_version':pipeline_version},sort_keys=True).encode()).hexdigest()[:10]
    cache_root=processed/'periodic'; cache_root.mkdir(parents=True,exist_ok=True)
    cached=None
    for candidate in cache_root.iterdir():
        config_file=candidate/'config.json'
        if candidate.is_dir() and config_file.exists():
            try:
                if json.loads(config_file.read_text()).get('cache_key') == cache_key: cached=candidate; break
            except (OSError,json.JSONDecodeError): pass
    required_cache = ['config.json','fft_maps.npz','spectrum.npz','average_cycle_raw.npy','average_cycle_dff.npy','average_cycle_dff.mp4','phase_map.png','power_over_f0_map.png','spectrum_0to1hz.png']
    if cached and all((cached/name).exists() for name in required_cache):
        progress(0, 0, 'cached')
        return cached
    source=processed/cfg['source']; ops=np.load(source/'ops.npy',allow_pickle=True).item(); ly,lx=int(ops['Ly']),int(ops['Lx']); times=np.load(source/'timeline_frame_times.npy'); n=min(len(times),(source/'data.bin').stat().st_size//(2*ly*lx)); times=times[:n]; fs=1/float(np.median(np.diff(times))); movie=np.memmap(source/'data.bin',dtype=np.int16,mode='r',shape=(n,ly,lx)); minimum_video_value=float(cfg.get('minimum_video_value',10.0)); progress(0,1,'determining video offset'); source_minimum=float(movie.min()); video_offset=max(0.0,minimum_video_value-source_minimum)
    tl=sio.loadmat(raw/f"{cfg['experiment_id']}_Timeline.mat",simplify_cells=True)['timelineSession']; names=list(tl['chNames']); b=tl['daqData'][:,names.index('Bonvision')]; bt=tl['time']; th=(b.min()+b.max())/2; ix=np.where((b[1:]>th)&(b[:-1]<=th))[0]+1; onset=cfg.get('onset') or float(bt[ix[0]])
    period=float(cfg['period']); start=onset+float(cfg['exclude']); duration=float(cfg['duration'])-float(cfg['exclude']); ncyc=int(duration//period); ncycle=max(2,int(round(period*fs))); rel=np.arange(ncycle)/fs; starts=start+np.arange(ncyc)*period; starts=starts[starts+rel[-1]<=times[-1]]; raw_cycle=np.zeros((ncycle,ly,lx),np.float32)
    for j,s in enumerate(starts):
        fi=np.abs(times[:,None]-(s+rel)[None,:]).argmin(axis=0); raw_cycle+=movie[fi].astype(np.float32)+video_offset; progress(j+1,len(starts),'cycles')
    raw_cycle/=len(starts); mean=raw_cycle.mean(0); baseline_floor=float(cfg.get('baseline_floor',10.0)); denominator=np.maximum(np.abs(mean),baseline_floor); dff=(raw_cycle-mean)/denominator;
    fft_cycle=raw_cycle.copy()
    spatial_sigma=float(cfg.get('spatial_sigma',cfg.get('spatial_window',0)))
    spatial_radius=int(np.ceil(3*spatial_sigma))
    if spatial_sigma > 0:
        dff=gaussian_filter(dff,sigma=(0,spatial_sigma,spatial_sigma),radius=(0,spatial_radius,spatial_radius),mode='nearest')
        fft_cycle=gaussian_filter(fft_cycle,sigma=(0,spatial_sigma,spatial_sigma),radius=(0,spatial_radius,spatial_radius),mode='nearest')
    if cfg['temporal']>1:
        if cfg['circular']:
            h=cfg['temporal']//2
            p=np.concatenate([dff[-h:],dff,dff[:h]]); dff=np.stack([p[i:i+cfg['temporal']].mean(0) for i in range(len(dff))])
            p=np.concatenate([fft_cycle[-h:],fft_cycle,fft_cycle[:h]]); fft_cycle=np.stack([p[i:i+cfg['temporal']].mean(0) for i in range(len(fft_cycle))])
        else:
            dff=uniform_filter1d(dff,size=cfg['temporal'],axis=0,mode='nearest')
            fft_cycle=uniform_filter1d(fft_cycle,size=cfg['temporal'],axis=0,mode='nearest')
    # A one-cycle average is often shorter than the requested trend window.
    # Skipping an overlong edge-padded trend estimate avoids corrupting the
    # first and last cycle frames; shorter windows wrap at the cycle boundary.
    detrend_frames=max(3,int(round(cfg['detrend']*fs)))
    if cfg['detrend']>0 and detrend_frames < len(dff): dff-=uniform_filter1d(dff,size=detrend_frames,axis=0,mode='wrap')
    if cfg['downsample']>1:
        ds=cfg['downsample']; h,w=dff.shape[1]//ds,dff.shape[2]//ds; dff=dff[:,:h*ds,:w*ds].reshape(len(dff),h,ds,w,ds).mean((2,4)); raw_cycle=raw_cycle[:,:h*ds,:w*ds].reshape(len(raw_cycle),h,ds,w,ds).mean((2,4))
    freq=np.fft.rfftfreq(len(fft_cycle),1/fs); raw_ft=np.fft.rfft(fft_cycle,axis=0); target=cfg.get('frequency') or 1/period; k=int(np.argmin(abs(freq-target))); amp=abs(raw_ft[k]); phase=np.angle(raw_ft[k]); f0_amplitude=abs(raw_ft[0]); response_dff=2*amp/np.maximum(f0_amplitude,baseline_floor*len(fft_cycle)); spectrum=np.mean(abs(raw_ft)**2,axis=(1,2));
    existing_numbers=[int(p.name.split('_',1)[0]) for p in cache_root.iterdir() if p.is_dir() and p.name.split('_',1)[0].isdigit()]
    progress(1,3,'saving data')
    out=cache_root/f'{max(existing_numbers,default=-1)+1:03d}_{date.today():%y%m%d}'; out.mkdir(parents=True,exist_ok=False); cfg={**cfg,'pipeline_version':pipeline_version,'cache_key':cache_key,'source_minimum':source_minimum,'applied_video_offset':video_offset,'resolved_spatial_sigma':spatial_sigma,'resolved_spatial_radius':spatial_radius,'resolved_onset':onset,'sampling_frequency':fs,'selected_frequency':float(freq[k]),'cycles':len(starts),'shape':list(dff.shape),'frequency_map':'2 * abs(filtered raw FFT target component) / abs(filtered raw FFT F0 component)'}; (out/'config.json').write_text(json.dumps(cfg,indent=2)); np.save(out/'average_cycle_raw.npy',raw_cycle); np.save(out/'average_cycle_dff.npy',dff); np.savez_compressed(out/'fft_maps.npz',phase=phase,amplitude=amp,power_over_f0=response_dff,frequencies_hz=freq,mean_power=spectrum); np.savez_compressed(out/'spectrum.npz',frequencies_hz=freq,mean_power=spectrum)
    progress(2,3,'saving video and figures')
    lo,hi=np.percentile(dff,[1,99]); with_writer=out/'average_cycle_dff.mp4'; frames=np.clip((dff-lo)/(hi-lo)*255,0,255).astype('uint8');
    with imageio.get_writer(with_writer,format='FFMPEG',fps=fs,codec='libx264',quality=8) as wr:
        for i,frame in enumerate(frames): wr.append_data(frame)
    fig,ax=plt.subplots(); ax.imshow(phase,cmap='hsv',vmin=-np.pi,vmax=np.pi); fig.colorbar(ax.images[0],ax=ax,label='Phase (rad)'); fig.savefig(out/'phase_map.png',dpi=180); plt.close(fig); fig,ax=plt.subplots(); ax.imshow(response_dff,cmap='magma'); fig.colorbar(ax.images[0],ax=ax,label='Periodic amplitude / F0 (ΔF/F)'); fig.savefig(out/'power_over_f0_map.png',dpi=180); plt.close(fig); pos=(freq>0)&(freq<=1); fig,ax=plt.subplots(); ax.plot(freq[pos],spectrum[pos]); ax.axvline(target,color='k',ls=':'); ax.set(xlim=(0,1),xlabel='Frequency (Hz)',ylabel='Mean raw power'); fig.savefig(out/'spectrum_0to1hz.png',dpi=180); plt.close(fig); (out/'README.txt').write_text('Configuration is in config.json. Outputs: average_cycle_raw.npy, average_cycle_dff.npy, average_cycle_dff.mp4, fft_maps.npz, spectrum.npz, phase_map.png, power_over_f0_map.png, spectrum_0to1hz.png.\n'); progress(3,3,'saving complete')
    return out


def generate_complete_dff(cfg, out, progress):
    """Generate a detrended DFF movie spanning the complete selected trial."""
    processed, _, _, _ = experiment_info(cfg['user_id'], cfg['experiment_id'])
    source=processed/cfg['source']; ops=np.load(source/'ops.npy',allow_pickle=True).item(); ly,lx=int(ops['Ly']),int(ops['Lx'])
    times=np.load(source/'timeline_frame_times.npy'); n=min(len(times),(source/'data.bin').stat().st_size//(2*ly*lx)); times=times[:n]
    fs=1/float(np.median(np.diff(times))); movie=np.memmap(source/'data.bin',dtype=np.int16,mode='r',shape=(n,ly,lx))
    onset=float(cfg['resolved_onset']); duration=float(cfg['duration']); indices=np.flatnonzero((times>=onset)&(times<onset+duration))
    if not len(indices): raise ValueError('No frames fall within the selected trial duration.')
    minimum_video_value=float(cfg.get('minimum_video_value',10.0)); video_offset=float(cfg.get('applied_video_offset',max(0.0,minimum_video_value-float(movie.min()))))
    total=len(indices)+5; progress(0,total,'complete movie: loading full trial into RAM')
    complete=movie[indices].astype(np.float32); complete+=video_offset
    mean=complete.mean(axis=0,dtype=np.float64).astype(np.float32); floor=float(cfg.get('baseline_floor',10.0)); denominator=np.maximum(np.abs(mean),floor)
    complete-=mean; complete/=denominator
    spatial_sigma=float(cfg.get('spatial_sigma',0))
    if spatial_sigma>0:
        progress(1,total,'complete movie: spatial filtering in RAM')
        gaussian_filter(complete,sigma=(0,spatial_sigma,spatial_sigma),radius=(0,int(np.ceil(3*spatial_sigma)),int(np.ceil(3*spatial_sigma))),mode='nearest',output=complete)
    temporal=int(cfg.get('temporal',1))
    if temporal>1:
        progress(2,total,'complete movie: temporal smoothing in RAM')
        smoothed=uniform_filter1d(complete,size=temporal,axis=0,mode='wrap' if cfg.get('circular',True) else 'nearest')
        complete[:]=smoothed; del smoothed
    progress(3,total,'complete movie: detrending in RAM')
    detrend_frames=max(3,int(round(float(cfg.get('detrend',30.0))*fs)))
    if detrend_frames>1:
        trend=uniform_filter1d(complete,size=min(detrend_frames,len(complete)),axis=0,mode='nearest')
        complete-=trend; del trend
    progress(4,total,'complete movie: saving data')
    destination=Path(out)/'complete_dff.npy'; disk_movie=np.lib.format.open_memmap(destination,mode='w+',dtype='float32',shape=complete.shape); disk_movie[:]=complete; disk_movie.flush(); del disk_movie
    samples=np.concatenate([complete[i].ravel()[::64] for i in range(0,len(indices),max(1,len(indices)//100))]); lo,hi=np.percentile(samples,[1,99]); writer=Path(out)/'complete_dff.mp4'
    with imageio.get_writer(writer,format='FFMPEG',fps=fs,codec='libx264',quality=8) as wr:
        for i in range(len(indices)):
            wr.append_data(np.clip((complete[i]-lo)/max(hi-lo,1e-12)*255,0,255).astype('uint8'))
            if i%10==0: progress(i+5,total,'complete movie: saving video')
    (Path(out)/'complete_dff.json').write_text(json.dumps({'frames':len(indices),'duration_s':len(indices)/fs,'sampling_frequency_hz':fs,'detrend_window_s':cfg.get('detrend',30.0),'baseline_offset':video_offset,'baseline_floor':floor,'processing_mode':'full trial in RAM'},indent=2))
    progress(total,total,'complete movie: complete')


class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('periodicGUI · Frequency-encoded retinotopy'); self.geometry('1240x820'); self.minsize(1000,680); self.configure(bg='#f4f6f8'); self.q=queue.Queue(); self.runs=[]; self.conditions=[]; self._style(); self._build()
    def _style(self):
        s=ttk.Style(self); s.theme_use('clam'); s.configure('.',font=('DejaVu Sans',10),background='#f4f6f8',foreground='#24313d'); s.configure('TFrame',background='#f4f6f8'); s.configure('Card.TFrame',background='#ffffff'); s.configure('Header.TFrame',background='#162534'); s.configure('Title.TLabel',font=('DejaVu Sans',22,'bold'),background='#162534',foreground='white'); s.configure('Subtitle.TLabel',background='#162534',foreground='#b9c9d6'); s.configure('CardTitle.TLabel',font=('DejaVu Sans',11,'bold'),background='#ffffff',foreground='#162534'); s.configure('Muted.TLabel',font=('DejaVu Sans',9),background='#ffffff',foreground='#71808d'); s.configure('Accent.TButton',font=('DejaVu Sans',10,'bold'),background='#1d8f82',foreground='white',padding=(16,9)); s.map('Accent.TButton',background=[('active','#167467')]); s.configure('TEntry',padding=6); s.configure('TProgressbar',thickness=10,background='#1d8f82',troughcolor='#dce4e8')
    def _build(self):
        header=ttk.Frame(self,style='Header.TFrame'); header.pack(fill='x'); ttk.Label(header,text='periodicGUI',style='Title.TLabel').pack(anchor='w',padx=26,pady=(18,0)); ttk.Label(header,text='Frequency-encoded retinotopy analysis',style='Subtitle.TLabel').pack(anchor='w',padx=28,pady=(0,18))
        top=ttk.Frame(self,style='Card.TFrame'); top.pack(fill='x',padx=18,pady=16); ttk.Label(top,text='Experiment',style='CardTitle.TLabel').grid(row=0,column=0,columnspan=5,sticky='w',padx=16,pady=(13,4)); ttk.Label(top,text='User ID',style='Muted.TLabel').grid(row=1,column=0,sticky='w',padx=16); ttk.Label(top,text='Experiment ID',style='Muted.TLabel').grid(row=1,column=2,sticky='w',padx=8); self.user=self._entry(top,'','adamranson',0,2); self.exp=self._entry(top,'','',2,2); ttk.Button(top,text='Load experiment',style='Accent.TButton',command=self.load).grid(row=2,column=4,padx=16,pady=(0,10)); self.status=ttk.Label(top,text='Enter an experiment ID to inspect recordings and stimuli',style='Muted.TLabel'); self.status.grid(row=3,column=0,columnspan=5,sticky='w',padx=16,pady=(0,13))
        main=ttk.Frame(self); main.pack(fill='both',expand=True,padx=18,pady=(0,18)); left=ttk.Frame(main,style='Card.TFrame'); left.pack(side='left',fill='y',padx=(0,12)); right=ttk.Frame(main,style='Card.TFrame'); right.pack(side='left',fill='both',expand=True)
        ttk.Label(left,text='Experiment contents',style='CardTitle.TLabel').pack(anchor='w',padx=14,pady=(14,2)); ttk.Label(left,text='Recording sources',style='Muted.TLabel').pack(anchor='w',padx=14,pady=(8,2)); self.sources=tk.Listbox(left,height=7,width=35,relief='flat',highlightthickness=1,highlightcolor='#1d8f82',selectbackground='#bfe5df',selectforeground='#162534'); self.sources.pack(padx=14,fill='x'); ttk.Label(left,text='Stimulus conditions',style='Muted.TLabel').pack(anchor='w',padx=14,pady=(14,2)); self.conds=tk.Listbox(left,height=11,width=35,relief='flat',highlightthickness=1,highlightcolor='#1d8f82',selectbackground='#bfe5df',selectforeground='#162534'); self.conds.pack(padx=14,fill='x'); self.conds.bind('<<ListboxSelect>>',self.show_condition); ttk.Label(left,text='Cached runs',style='Muted.TLabel').pack(anchor='w',padx=14,pady=(14,2)); self.runsbox=tk.Listbox(left,height=7,width=35,relief='flat',highlightthickness=1,highlightcolor='#1d8f82',selectbackground='#bfe5df',selectforeground='#162534'); self.runsbox.pack(padx=14,pady=(0,14),fill='x'); self.runsbox.bind('<<ListboxSelect>>',self.show_run)
        ttk.Label(right,text='Analysis workspace',style='CardTitle.TLabel').pack(anchor='w',padx=16,pady=(14,2)); self.info=tk.Text(right,height=8,relief='flat',background='#f7fafb',foreground='#40515e',font=('DejaVu Sans Mono',9),padx=10,pady=8); self.info.pack(fill='x',padx=16,pady=(8,12)); form=ttk.LabelFrame(right,text='  Analysis settings  ',padding=12); form.pack(fill='x',padx=16,pady=(0,12)); self.fields={}; specs=[('period','Stimulus period (s)','5'),('duration','Stimulus duration (s)','300'),('exclude','Exclude initial stimulus time (s)','0'),('frequency','Analysis frequency (Hz)',''),('spatial_sigma','Gaussian sigma (pixels)','0'),('spatial_radius','Gaussian radius (pixels)','0'),('temporal','Temporal window (frames)','1'),('detrend','Detrend window (s)','30'),('downsample','Spatial downsample factor','1'),('baseline_floor','Baseline floor','100')]
        for i,(key,label,val) in enumerate(specs): self.fields[key]=self._entry(form,label,val,i%2*2,i//2)
        self.circular=tk.BooleanVar(value=True); ttk.Checkbutton(form,text='Circular temporal smoothing',variable=self.circular).grid(row=5,column=0,columnspan=2,sticky='w',pady=(8,0)); ttk.Button(form,text='Run FFT analysis',style='Accent.TButton',command=self.run).grid(row=5,column=2,padx=8,pady=(8,0)); self.progress=ttk.Progressbar(right,mode='determinate'); self.progress.pack(fill='x',padx=16,pady=(4,2)); ttk.Label(right,text='Progress is reported by completed stimulus cycles; cached results are listed on the left.',style='Muted.TLabel').pack(anchor='w',padx=16); actions=ttk.Frame(right); actions.pack(anchor='e',padx=16,pady=12); ttk.Button(actions,text='Rename run',command=self.rename_run).pack(side='left',padx=4); ttk.Button(actions,text='Delete run',command=self.delete_run).pack(side='left',padx=4); ttk.Button(actions,text='Open selected run folder',command=self.open_run).pack(side='left',padx=4)
    def _entry(self,parent,label,value,col,row=0): ttk.Label(parent,text=label).grid(row=row,column=col,sticky='w'); e=ttk.Entry(parent,width=20); e.insert(0,value); e.grid(row=row+1,column=col, padx=4,pady=2); return e
    def load(self):
        try: p,r,s,c=experiment_info(self.user.get(),self.exp.get()); self.sources.delete(0,'end'); [self.sources.insert('end',x) for x in s]; self.conditions=c; self.conds.delete(0,'end'); [self.conds.insert('end',f"{i+1}: x={x.get('F1_x')} y={x.get('F1_y')} stim={x.get('stim')}") for i,x in enumerate(c)]; self.info.delete('1.0','end'); self.info.insert('end',f'Processed: {p}\nRaw: {r}\nConditions: {len(c)}\n'); self.refresh_runs(p); self.status.config(text='Loaded')
        except Exception as e: messagebox.showerror('Load failed',str(e))
    def show_condition(self,*_):
        if self.conds.curselection(): self.info.delete('1.0','end'); self.info.insert('end',json.dumps(self.conditions[self.conds.curselection()[0]],indent=2))
    def refresh_runs(self,p):
        self.runsbox.delete(0,'end'); self.runs=[]; root=p/'periodic'; root.mkdir(exist_ok=True); self.runs=sorted(x for x in root.iterdir() if x.is_dir()); [self.runsbox.insert('end',x.name) for x in self.runs]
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
    def rename_run(self):
        if not self.runsbox.curselection(): return
        old=self.runs[self.runsbox.curselection()[0]]; name=simpledialog.askstring('Rename cached run','New display name:',initialvalue=old.name,parent=self)
        if name and name != old.name:
            new=old.parent/name
            if new.exists(): messagebox.showerror('Rename failed','That run name already exists.'); return
            old.rename(new); self.refresh_runs(old.parent.parent); self.status.config(text=f'Renamed to {name}')
    def delete_run(self):
        if not self.runsbox.curselection(): return
        target=self.runs[self.runsbox.curselection()[0]]
        if not messagebox.askyesno('Delete cached run',f'Delete {target.name}?',parent=self): return
        import shutil; shutil.rmtree(target); self.refresh_runs(target.parent.parent); self.status.config(text='Cached run deleted')


if __name__=='__main__': App().mainloop()
