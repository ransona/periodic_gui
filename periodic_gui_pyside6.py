#!/usr/bin/env python3
"""PySide6 GUI for periodic retinotopy analysis."""
import json, os, sys
from pathlib import Path
import numpy as np
from PIL import Image
from PySide6.QtCore import QUrl, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSlider, QSpinBox, QSplitter, QTabWidget, QTextEdit, QVBoxLayout, QWidget, QGridLayout, QCheckBox)
import imageio.v3 as iio
from periodic_gui import experiment_info, run_analysis


class AnalysisWorker(QThread):
    progress = Signal(int, int, str); finished_run = Signal(str); failed = Signal(str)
    def __init__(self, cfg): super().__init__(); self.cfg=cfg
    def run(self):
        try: out=run_analysis(self.cfg, lambda done,total,kind:self.progress.emit(done,total,kind)); self.finished_run.emit(str(out))
        except Exception as e: self.failed.emit(str(e))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('periodicGUI · Frequency-encoded retinotopy'); self.resize(1280,820); self.conditions=[]; self.runs=[]; self.worker=None; self._style(); self.build()
    def _style(self):
        self.setStyleSheet('''QMainWindow { background:#f4f6f8; } QWidget { color:#24313d; font-size:10pt; } QGroupBox { background:white; border:1px solid #dce4e8; border-radius:8px; margin-top:12px; padding:12px; font-weight:600; } QGroupBox::title { subcontrol-origin:margin; left:12px; padding:0 5px; } QPushButton { padding:8px 14px; border-radius:5px; background:#e7eef1; } QPushButton:hover { background:#d5e3e6; } QPushButton#run { background:#1d8f82; color:white; font-weight:600; } QLineEdit, QDoubleSpinBox, QSpinBox, QTextEdit, QListWidget, QComboBox { background:white; border:1px solid #cbd7dc; border-radius:4px; padding:5px; } QListWidget::item:selected { background:#bfe5df; color:#162534; } QProgressBar { border:0; background:#dce4e8; height:12px; border-radius:6px; } QProgressBar::chunk { background:#1d8f82; border-radius:6px; }''')
    def build(self):
        root=QWidget(); self.setCentralWidget(root); outer=QVBoxLayout(root); load=QWidget(); lf=QHBoxLayout(load); lf.setContentsMargins(0,0,0,0); self.user=QComboBox(); self.user.setEditable(True); self.user.addItem('adamranson'); self.exp=QComboBox(); self.exp.setEditable(True); self.load_btn=QPushButton('Load experiment'); self.load_btn.clicked.connect(self.load); self.run_dropdown=QComboBox(); self.run_dropdown.currentIndexChanged.connect(self.show_output_run); lf.addWidget(QLabel('User')); lf.addWidget(self.user); lf.addWidget(QLabel('Experiment')); lf.addWidget(self.exp,1); lf.addWidget(self.load_btn); lf.addWidget(QLabel('Cached run')); lf.addWidget(self.run_dropdown,1); outer.addWidget(load)
        self.tabs=QTabWidget(); outer.addWidget(self.tabs,1); analysis_tab=QWidget(); self.tabs.addTab(analysis_tab,'Analysis'); analysis_outer=QVBoxLayout(analysis_tab)
        split=QSplitter(Qt.Horizontal); analysis_outer.addWidget(split); left=QWidget(); ll=QVBoxLayout(left); self.sources=QListWidget(); self.conds=QListWidget(); self.runsbox=QListWidget(); self.conds.currentRowChanged.connect(self.show_condition); self.runsbox.currentRowChanged.connect(self.show_run); ll.addWidget(QLabel('Recording sources')); ll.addWidget(self.sources); ll.addWidget(QLabel('Stimulus conditions')); ll.addWidget(self.conds); ll.addWidget(QLabel('Cached runs')); ll.addWidget(self.runsbox); split.addWidget(left)
        right=QWidget(); rl=QVBoxLayout(right); self.info=QTextEdit(); self.info.setReadOnly(True); rl.addWidget(self.info,1); settings=QGroupBox('Analysis settings'); form=QFormLayout(settings); self.period=self.ds(5); self.duration=self.ds(300); self.exclude=self.ds(0); self.frequency=self.ds(0); self.sigma=self.ds(0); self.radius=self.ispin(0); self.temporal=self.ispin(1); self.detrend=self.ds(30); self.downsample=self.ispin(1); self.circular=QComboBox(); self.circular.addItems(['Circular','Non-circular']);
        for label,w in [('Stimulus period (s)',self.period),('Stimulus duration (s)',self.duration),('Exclude initial stimulus (s)',self.exclude),('Analysis frequency (Hz; 0=period)',self.frequency),('Spatial Gaussian sigma',self.sigma),('Gaussian radius',self.radius),('Temporal smoothing (frames)',self.temporal),('Detrend window (s; 0=off)',self.detrend),('Spatial downsample factor',self.downsample),('Temporal boundary',self.circular)]: form.addRow(label,w)
        self.run_btn=QPushButton('Run FFT analysis'); self.run_btn.setObjectName('run'); self.run_btn.clicked.connect(self.run); form.addRow('',self.run_btn); rl.addWidget(settings); self.progress=QProgressBar(); rl.addWidget(self.progress); self.status=QLabel('Load an experiment to begin.'); rl.addWidget(self.status); actions=QHBoxLayout(); rename=QPushButton('Rename run'); rename.clicked.connect(self.rename); delete=QPushButton('Delete run'); delete.clicked.connect(self.delete); openb=QPushButton('Open run folder'); openb.clicked.connect(self.open_run); actions.addWidget(rename); actions.addWidget(delete); actions.addWidget(openb); actions.addStretch(); rl.addLayout(actions); split.addWidget(right); split.setSizes([350,900])
        outputs=QWidget(); self.tabs.addTab(outputs,'Outputs'); ol=QVBoxLayout(outputs); self.output_run=QLabel('No cached run selected.'); ol.addWidget(self.output_run)
        self.output_grid=QGridLayout(); ol.addLayout(self.output_grid,1); self.power_view=self.panel('Power map'); self.phase_view=self.panel('Phase map'); self.mean_view=self.panel('Mean frame'); self.movie_view=self.panel('Average cycle'); self.output_grid.addWidget(self.power_view,0,0); self.output_grid.addWidget(self.phase_view,0,1); self.output_grid.addWidget(self.mean_view,1,0); self.output_grid.addWidget(self.movie_view,1,1)
        controls=QHBoxLayout(); self.power_low=self.contrast_slider(5); self.power_high=self.contrast_slider(95); self.phase_scale=QCheckBox('Scale phase brightness by power'); self.phase_scale.toggled.connect(self.refresh_preview); self.raw_switch=QCheckBox('Show raw movie'); self.raw_switch.toggled.connect(self.refresh_movie); self.play_btn=QPushButton('Play'); self.play_btn.setFixedWidth(72); self.play_btn.clicked.connect(self.toggle_video); self.time_slider=QSlider(Qt.Horizontal); self.time_slider.valueChanged.connect(self.seek_video); controls.addWidget(QLabel('Power low')); controls.addWidget(self.power_low); controls.addWidget(QLabel('high')); controls.addWidget(self.power_high); controls.addWidget(self.phase_scale); controls.addWidget(self.raw_switch); controls.addWidget(self.play_btn); controls.addWidget(self.time_slider); self.movie_time=QLabel('0.00 s'); controls.addWidget(self.movie_time); ol.addLayout(controls); self.video_frames=None; self.video_index=0; self.video_cache={}; self.video_timer=QTimer(); self.video_timer.timeout.connect(self.next_video_frame)
    def ds(self,v): w=QDoubleSpinBox(); w.setRange(0,100000); w.setDecimals(4); w.setValue(v); return w
    def ispin(self,v): w=QSpinBox(); w.setRange(1,10000); w.setValue(v); return w
    def contrast_slider(self,value): w=QSlider(Qt.Horizontal); w.setRange(0,100); w.setValue(value); w.valueChanged.connect(lambda _: self.refresh_preview()); return w
    def panel(self,title):
        box=QGroupBox(title); layout=QVBoxLayout(box); label=QLabel('No cached output'); label.setAlignment(Qt.AlignCenter); label.setMinimumSize(420,260); label.setStyleSheet('background:white;border:1px solid #dce4e8;'); layout.addWidget(label); box.view=label; return box
    def load(self):
        try:
            p,r,s,c=experiment_info(self.user.currentText(),self.exp.currentText()); self.sources.clear(); self.sources.addItems(s); self.conditions=c; self.conds.clear(); self.conds.addItems([f'{i+1}: x={x.get("F1_x")} y={x.get("F1_y")} stim={x.get("stim")}' for i,x in enumerate(c)]); self.info.setPlainText(f'Processed: {p}\nRaw: {r}\nConditions: {len(c)}'); self.refresh_runs(p); self.status.setText('Experiment loaded.')
        except Exception as e: QMessageBox.critical(self,'Load failed',str(e))
    def show_condition(self,row):
        if 0<=row<len(self.conditions): self.info.setPlainText(json.dumps(self.conditions[row],indent=2))
    def refresh_runs(self,p): self.runs=sorted((p/'periodic').glob('run_*')) if (p/'periodic').exists() else []; self.runsbox.clear(); self.runsbox.addItems([x.name for x in self.runs]); self.run_dropdown.clear(); self.run_dropdown.addItems([x.name for x in self.runs])
    def show_run(self,row):
        if 0<=row<len(self.runs):
            f=self.runs[row]/'config.json'; self.info.setPlainText(f.read_text() if f.exists() else 'No configuration file.'); self.populate_outputs(self.runs[row])
    def populate_outputs(self,run):
        self.output_run.setText(f'Outputs for {run.name}'); self.current_run=run; self.video_cache={}
        for view,name in ((self.power_view,'power_over_f0_map.png'),(self.phase_view,'phase_map.png')):
            path=run/name
            if path.exists() and view is self.phase_view and self.phase_scale.isChecked() and (run/'fft_maps.npz').exists():
                rgb=iio.imread(path)[...,:3].astype(float); power=np.load(run/'fft_maps.npz')['power_over_f0']; scale=np.clip((power-np.percentile(power,self.power_low.value()))/max(np.percentile(power,self.power_high.value())-np.percentile(power,self.power_low.value()),1e-9),0,1); scale=np.asarray(Image.fromarray(scale.astype('float32'),mode='F').resize((rgb.shape[1],rgb.shape[0]),Image.Resampling.BILINEAR)); rgb=(rgb*scale[...,None]).astype('uint8'); h,w=rgb.shape[:2]; q=QImage(rgb.data,w,h,rgb.strides[0],QImage.Format_RGB888); view.view.setPixmap(QPixmap.fromImage(q).scaled(560,360,Qt.KeepAspectRatio,Qt.SmoothTransformation))
            else: view.view.setPixmap(QPixmap(str(path)).scaled(view.view.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation) if path.exists() else QPixmap())
            view.view.setText('' if path.exists() else 'Missing output')
        mean=run/'average_cycle_raw.npy'; self.mean_view.view.setPixmap(self.array_pixmap(mean, self.power_low.value(), self.power_high.value()) if mean.exists() else QPixmap()); self.mean_view.view.setText('' if mean.exists() else 'Missing output'); self.refresh_movie()
    def show_output_run(self,row):
        if 0<=row<len(self.runs): self.populate_outputs(self.runs[row])
    def output_selected_run(self): return self.runs[self.run_dropdown.currentIndex()] if 0<=self.run_dropdown.currentIndex()<len(self.runs) else None
    def output_path(self,item):
        run=self.output_selected_run() or self.selected_run(); return run/item.text() if run and item else None
    def array_pixmap(self,path,low=5,high=95,frame=0):
        arr=np.load(path, mmap_mode='r'); image=arr if arr.ndim==2 else arr[min(frame,len(arr)-1)]; image=image.astype(float); lo,hi=np.percentile(image,[low,high]); image=np.clip((image-lo)/max(hi-lo,1e-9)*255,0,255).astype('uint8'); h,w=image.shape; q=QImage(image.data,w,h,image.strides[0],QImage.Format_Grayscale8); return QPixmap.fromImage(q).scaled(560,360,Qt.KeepAspectRatio,Qt.SmoothTransformation)
    def refresh_movie(self):
        run=self.output_selected_run()
        if not run: return
        name='average_cycle_raw.npy' if self.raw_switch.isChecked() else 'average_cycle_dff.npy'; path=run/name
        if path.exists(): self.video_cache[name]=np.load(path); self.time_slider.setMaximum(max(0,len(self.video_cache[name])-1)); self.next_video_frame()
    def seek_video(self,value): self.video_index=value; self.next_video_frame()
    def next_video_frame(self):
        run=self.output_selected_run(); name='average_cycle_raw.npy' if self.raw_switch.isChecked() else 'average_cycle_dff.npy'; arr=self.video_cache.get(name)
        if arr is None or len(arr)==0: return
        self.video_index=min(self.video_index,len(arr)-1); image=arr[self.video_index].astype(float); lo,hi=np.percentile(image,[self.power_low.value(),self.power_high.value()]); image=np.clip((image-lo)/max(hi-lo,1e-9)*255,0,255).astype('uint8'); h,w=image.shape; q=QImage(image.data,w,h,image.strides[0],QImage.Format_Grayscale8); self.movie_view.view.setPixmap(QPixmap.fromImage(q).scaled(560,360,Qt.KeepAspectRatio,Qt.SmoothTransformation)); self.movie_time.setText(f'{self.video_index/max(len(arr)-1,1)*5:.2f} s'); self.time_slider.blockSignals(True); self.time_slider.setValue(self.video_index); self.time_slider.blockSignals(False)
    def preview_figure(self,item,previous=None):
        path=self.output_path(item)
        if not path: return
        self.preview.show(); self.output_details.setPlainText(str(path)); self.refresh_preview()
        if path.suffix.lower() == '.svg': self.preview.setText('SVG figure selected. Use “Open selected file” to view it.')
        else:
            self.preview.setText(''); self.refresh_preview()
    def select_video(self,item,previous=None):
        path=self.output_path(item)
        if path and path.suffix.lower()=='.mp4': self.preview.show(); self.video_frames=iio.imiter(path,index=None); self.video_index=0; self.output_details.setPlainText(str(path)); self.play_btn.setText('Play')
    def refresh_preview(self):
        if hasattr(self,'current_run'): self.populate_outputs(self.current_run)
    def toggle_video(self):
        if self.video_timer.isActive(): self.video_timer.stop(); self.play_btn.setText('Play')
        else: self.video_timer.start(100); self.play_btn.setText('Pause')
    def next_video_frame(self):
        if self.video_frames is None: return
        try: frame=next(self.video_frames)
        except StopIteration: self.video_frames=iio.imiter(self.output_path(self.video_list.currentItem()),index=None); frame=next(self.video_frames)
        frame=frame.astype('uint8'); h,w=frame.shape[:2]; image=QImage(frame.data,w,h,frame.strides[0],QImage.Format_RGB888); self.preview.setPixmap(QPixmap.fromImage(image).scaled(self.preview.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def open_selected_output(self):
        item=self.figure_list.currentItem() or self.video_list.currentItem(); path=self.output_path(item)
        if path: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    def open_output_folder(self):
        run=self.selected_run()
        if run: QDesktopServices.openUrl(QUrl.fromLocalFile(str(run)))
    def run(self):
        if not self.exp.currentText(): return
        source=self.sources.currentItem().text() if self.sources.currentItem() else 'P1/R001/suite2p/plane0'; cfg={'user_id':self.user.currentText(),'experiment_id':self.exp.currentText(),'source':source,'period':self.period.value(),'duration':self.duration.value(),'exclude':self.exclude.value(),'frequency':self.frequency.value() or None,'spatial_sigma':self.sigma.value(),'spatial_radius':self.radius.value(),'temporal':self.temporal.value(),'circular':self.circular.currentText()=='Circular','detrend':self.detrend.value(),'downsample':self.downsample.value(),'baseline_offset':10.0}; self.run_btn.setEnabled(False); self.worker=AnalysisWorker(cfg); self.worker.progress.connect(lambda d,t,k:(self.progress.setMaximum(t),self.progress.setValue(d),self.status.setText(f'{k}: {d}/{t}'))); self.worker.finished_run.connect(self.done); self.worker.failed.connect(self.fail); self.worker.start()
    def done(self,path): self.run_btn.setEnabled(True); self.status.setText(f'Finished: {path}'); self.load()
    def fail(self,msg): self.run_btn.setEnabled(True); QMessageBox.critical(self,'Analysis failed',msg)
    def selected_run(self): return self.runs[self.runsbox.currentRow()] if 0<=self.runsbox.currentRow()<len(self.runs) else None
    def rename(self):
        run=self.selected_run()
        if run:
            from PySide6.QtWidgets import QInputDialog
            name,ok=QInputDialog.getText(self,'Rename run','New name:',text=run.name)
            if ok and name: new=run.parent/name; run.rename(new); self.refresh_runs(run.parent.parent)
    def delete(self):
        run=self.selected_run()
        if run and QMessageBox.question(self,'Delete run',f'Delete {run.name}?')==QMessageBox.Yes:
            import shutil; shutil.rmtree(run); self.refresh_runs(run.parent.parent)
    def open_run(self):
        run=self.selected_run()
        if run: os.system(f'xdg-open "{run}"')


if __name__=='__main__':
    app=QApplication(sys.argv); w=MainWindow(); w.show(); sys.exit(app.exec())
