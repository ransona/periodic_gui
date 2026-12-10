#!/usr/bin/env python3
"""PySide6 GUI for periodic retinotopy analysis."""
import getpass, json, os, pwd, sys
from pathlib import Path
import numpy as np
from PIL import Image
from matplotlib import colormaps
import imageio.v2 as imageio
from PySide6.QtCore import QElapsedTimer, QUrl, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSlider, QSpinBox, QSplitter, QTabWidget, QTextEdit, QVBoxLayout, QWidget, QGridLayout, QCheckBox, QSizePolicy)
import imageio.v3 as iio
from periodic_gui import experiment_info, generate_complete_dff, run_analysis


class AnalysisWorker(QThread):
    progress = Signal(int, int, str); finished_run = Signal(str); failed = Signal(str)
    def __init__(self, cfg): super().__init__(); self.cfg=cfg
    def run(self):
        try: out=run_analysis(self.cfg, lambda done,total,kind:self.progress.emit(done,total,kind)); self.finished_run.emit(str(out))
        except Exception as e: self.failed.emit(str(e))


class CompleteMovieWorker(QThread):
    progress = Signal(int, int, str); finished_run = Signal(str); failed = Signal(str)
    def __init__(self,cfg,out): super().__init__(); self.cfg=cfg; self.out=out
    def run(self):
        try: generate_complete_dff(self.cfg,self.out,lambda done,total,stage:self.progress.emit(done,total,stage)); self.finished_run.emit(str(self.out))
        except Exception as e: self.failed.emit(str(e))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('periodicGUI · Frequency-encoded retinotopy'); self.resize(1024,656); self.setMinimumSize(720,500); self.conditions=[]; self.runs=[]; self.worker=None; self._style(); self.build()
    def _style(self):
        self.setStyleSheet('''QMainWindow { background:#f4f6f8; } QWidget { color:#24313d; font-size:10pt; } QGroupBox { background:white; border:1px solid #dce4e8; border-radius:8px; margin-top:12px; padding:12px; font-weight:600; } QGroupBox::title { subcontrol-origin:margin; left:12px; padding:0 5px; } QPushButton { padding:8px 14px; border-radius:5px; background:#e7eef1; } QPushButton:hover { background:#d5e3e6; } QPushButton#run { background:#1d8f82; color:white; font-weight:600; } QLineEdit, QDoubleSpinBox, QSpinBox, QTextEdit, QListWidget, QComboBox { background:white; border:1px solid #cbd7dc; border-radius:4px; padding:5px; } QListWidget::item:selected { background:#bfe5df; color:#162534; } QProgressBar { border:0; background:#dce4e8; height:12px; border-radius:6px; } QProgressBar::chunk { background:#1d8f82; border-radius:6px; }''')
    def machine_users(self):
        users=[]
        for account in pwd.getpwall():
            home=Path(account.pw_dir)
            if account.pw_dir.startswith('/home/') and home.is_dir(): users.append(account.pw_name)
        current=getpass.getuser()
        return sorted(set(users),key=lambda name:(name!=current,name.lower()))
    def build(self):
        root=QWidget(); self.setCentralWidget(root); outer=QVBoxLayout(root); load=QWidget(); lf=QHBoxLayout(load); lf.setContentsMargins(0,0,0,0); self.user=QComboBox(); self.user.addItems(self.machine_users()); self.user.setMaxVisibleItems(20); self.user.setCurrentText(getpass.getuser() if self.user.findText(getpass.getuser())>=0 else 'adamranson'); self.exp=QComboBox(); self.exp.setEditable(True); self.exp.addItem('2026-09-23_06_ESYB190'); self.load_btn=QPushButton('Load experiment'); self.load_btn.clicked.connect(self.load); self.run_dropdown=QComboBox(); self.run_dropdown.currentIndexChanged.connect(self.show_output_run); lf.addWidget(QLabel('User')); lf.addWidget(self.user); lf.addWidget(QLabel('Experiment')); lf.addWidget(self.exp,1); lf.addWidget(self.load_btn); lf.addWidget(QLabel('Cached run')); lf.addWidget(self.run_dropdown,1); outer.addWidget(load)
        self.tabs=QTabWidget(); self.tabs.currentChanged.connect(self.on_tab_changed); outer.addWidget(self.tabs,1); analysis_tab=QWidget(); self.tabs.addTab(analysis_tab,'Analysis'); analysis_outer=QVBoxLayout(analysis_tab)
        split=QSplitter(Qt.Horizontal); analysis_outer.addWidget(split); left=QWidget(); ll=QVBoxLayout(left); self.sources=QListWidget(); self.conds=QListWidget(); self.runsbox=QListWidget(); self.conds.currentRowChanged.connect(self.show_condition); self.runsbox.currentRowChanged.connect(self.show_run); ll.addWidget(QLabel('Recording sources')); ll.addWidget(self.sources); ll.addWidget(QLabel('Stimulus conditions')); ll.addWidget(self.conds); ll.addWidget(QLabel('Cached runs')); ll.addWidget(self.runsbox); split.addWidget(left)
        right=QWidget(); rl=QVBoxLayout(right); self.info=QTextEdit(); self.info.setReadOnly(True); rl.addWidget(self.info,1); settings=QGroupBox('Analysis settings'); form=QFormLayout(settings); self.period=self.ds(5); self.duration=self.ds(300); self.exclude=self.ds(0); self.frequency=self.ds(0); self.minimum_video_value=self.ds(10); self.sigma=self.ds(5); self.temporal=self.ispin(5); self.detrend=self.ds(30); self.downsample=self.ispin(1); self.circular=QComboBox(); self.circular.addItems(['Circular','Non-circular']);
        for label,w in [('Stimulus period (s)',self.period),('Stimulus duration (s)',self.duration),('Exclude initial stimulus (s)',self.exclude),('Analysis frequency (Hz; 0=period)',self.frequency),('Minimum video value after offset',self.minimum_video_value),('Spatial Gaussian sigma (pixels)',self.sigma),('Temporal smoothing (frames)',self.temporal),('Detrend window (s; 0=off)',self.detrend),('Spatial downsample factor',self.downsample),('Temporal boundary',self.circular)]: form.addRow(label,w)
        self.run_btn=QPushButton('Run FFT analysis'); self.run_btn.setObjectName('run'); self.run_btn.clicked.connect(self.run); form.addRow('',self.run_btn); rl.addWidget(settings); self.progress=QProgressBar(); rl.addWidget(self.progress); self.status=QLabel('Load an experiment to begin.'); rl.addWidget(self.status); actions=QHBoxLayout(); rename=QPushButton('Rename run'); rename.clicked.connect(self.rename); delete=QPushButton('Delete run'); delete.clicked.connect(self.delete); clear_all=QPushButton('Clear all runs'); clear_all.clicked.connect(self.clear_all_runs); openb=QPushButton('Open run folder'); openb.clicked.connect(self.open_run); actions.addWidget(rename); actions.addWidget(delete); actions.addWidget(clear_all); actions.addWidget(openb); actions.addStretch(); rl.addLayout(actions); split.addWidget(right); split.setSizes([350,900])
        self.complete_btn=QPushButton('Generate complete DFF movie'); self.complete_btn.clicked.connect(self.generate_complete_movie); form.addRow('',self.complete_btn)
        outputs=QWidget(); self.tabs.addTab(outputs,'Outputs'); ol=QVBoxLayout(outputs)
        self.output_grid=QGridLayout(); self.output_grid.setHorizontalSpacing(6); self.output_grid.setVerticalSpacing(6); self.output_grid.setColumnStretch(0,1); self.output_grid.setColumnStretch(1,1); self.output_grid.setRowStretch(0,1); self.output_grid.setRowStretch(1,1); ol.addLayout(self.output_grid,1); self.power_view=self.panel('Power map','ΔF/F'); self.phase_view=self.panel('Preferred phase','Phase (rad)'); self.mean_view=self.panel('Mean frame','Pixel'); self.movie_view=self.panel('Average cycle','ΔF/F'); self.output_grid.addWidget(self.power_view,0,0); self.output_grid.addWidget(self.phase_view,0,1); self.output_grid.addWidget(self.mean_view,1,0); self.output_grid.addWidget(self.movie_view,1,1)
        for panel in (self.power_view,self.mean_view,self.movie_view): panel.low.valueChanged.connect(self.refresh_preview); panel.high.valueChanged.connect(self.refresh_preview)
        for widget in (self.phase_view.high_text,self.phase_view.high,self.phase_view.low,self.phase_view.low_text): widget.hide()
        phase_controls=QHBoxLayout(); self.phase_scale=QCheckBox('Scale brightness by power'); self.phase_scale.toggled.connect(self.refresh_preview); phase_controls.addWidget(self.phase_scale); self.phase_view.panel_layout.addLayout(phase_controls)
        controls=QHBoxLayout(); self.raw_switch=QCheckBox('Show raw movie'); self.complete_switch=QCheckBox('Show complete movie'); self.raw_switch.toggled.connect(self.refresh_movie); self.complete_switch.toggled.connect(self.refresh_movie); self.play_btn=QPushButton('Play'); self.play_btn.setFixedWidth(72); self.play_btn.clicked.connect(self.toggle_video); self.time_slider=QSlider(Qt.Horizontal); self.time_slider.valueChanged.connect(self.seek_video); self.fps=QSpinBox(); self.fps.setRange(1,240); self.fps.setValue(60); self.fps.valueChanged.connect(self.update_fps); controls.addWidget(self.raw_switch); controls.addWidget(self.complete_switch); controls.addWidget(self.play_btn); controls.addWidget(self.time_slider,1); controls.addWidget(QLabel('FPS')); controls.addWidget(self.fps); self.movie_time=QLabel('0.00 s'); controls.addWidget(self.movie_time); self.movie_view.panel_layout.addLayout(controls); self.video_frames=None; self.video_index=0; self.video_cache={}; self.video_timer=QTimer(); self.playback_clock=QElapsedTimer(); self.playback_start_index=0; self.video_timer.timeout.connect(self.next_video_frame)
    def ds(self,v): w=QLineEdit(str(v)); w.setFixedHeight(28); return w
    def ispin(self,v): w=QLineEdit(str(v)); w.setFixedHeight(28); return w
    def number(self,widget,integer=False):
        value=float(widget.text())
        return int(value) if integer else value
    def panel(self,title,color_label):
        box=QWidget(); layout=QVBoxLayout(box); layout.setContentsMargins(2,2,2,2); heading=QLabel(title); heading.setAlignment(Qt.AlignCenter); layout.addWidget(heading); row=QHBoxLayout(); ranges=QVBoxLayout(); box.high_text=QLabel(''); box.low_text=QLabel(''); box.high=QSlider(Qt.Vertical); box.low=QSlider(Qt.Vertical); box.high.setRange(0,100); box.low.setRange(0,100); box.high.setValue(95); box.low.setValue(5); ranges.addWidget(box.high_text,0,Qt.AlignCenter); ranges.addWidget(box.high,1); ranges.addWidget(box.low,1); ranges.addWidget(box.low_text,0,Qt.AlignCenter); row.addLayout(ranges); label=QLabel('No cached output'); label.setAlignment(Qt.AlignCenter); label.setMinimumSize(40,40); label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored); label.setStyleSheet('background:white;border:1px solid #dce4e8;'); label.setContextMenuPolicy(Qt.CustomContextMenu); label.customContextMenuRequested.connect(lambda position,panel=box:self.show_export_menu(panel,position)); row.addWidget(label,1); bar=QVBoxLayout(); box.colorbar=QLabel(); box.colorbar.setFixedWidth(18); box.colorbar.setMinimumHeight(80); box.color_label=QLabel(color_label); box.color_label.setWordWrap(True); box.color_label.setMaximumWidth(55); bar.addWidget(box.colorbar,1); bar.addWidget(box.color_label); row.addLayout(bar); layout.addLayout(row,1); box.view=label; box.panel_layout=layout; return box
    def load(self):
        try:
            p,r,s,c=experiment_info(self.user.currentText(),self.exp.currentText()); self.sources.clear(); self.sources.addItems(s); self.conditions=c; self.conds.clear(); self.conds.addItems([f'{i+1}: {x.get("F1_type","stimulus")} | x={x.get("F1_x")} y={x.get("F1_y")}' for i,x in enumerate(c)]); self.info.setPlainText(f'Processed: {p}\nRaw: {r}\nConditions: {len(c)}'); self.refresh_runs(p); self.apply_condition(0); self.status.setText('Experiment loaded.')
        except Exception as e: QMessageBox.critical(self,'Load failed',str(e))
    def show_condition(self,row):
        if 0<=row<len(self.conditions): self.apply_condition(row)
    def apply_condition(self,row):
        if not (0<=row<len(self.conditions)): return
        condition=self.conditions[row]
        try:
            speed=float(condition.get('F1_speed',''))
            if speed > 0:
                period=1/speed; self.period.setText(f'{period:g}'); self.exclude.setText(f'{period:g}')
                summary=f"Stimulus: {condition.get('F1_type','unknown')}\nSpeed: {speed:g} cycles/s\nEstimated period: {period:g} s\n\n"
            else: summary='Stimulus speed unavailable.\n\n'
        except (TypeError,ValueError): summary='Stimulus speed unavailable.\n\n'
        self.info.setPlainText(summary+json.dumps(condition,indent=2))
    def refresh_runs(self,p):
        self.runs=sorted((x for x in (p/'periodic').iterdir() if x.is_dir()),key=lambda x:x.name) if (p/'periodic').exists() else []
        self.runsbox.clear(); self.runsbox.addItems([x.name for x in self.runs]); self.run_dropdown.clear(); self.run_dropdown.addItems([x.name for x in self.runs])
        QTimer.singleShot(0,lambda: self.show_output_run(self.run_dropdown.currentIndex()))
    def on_tab_changed(self,index):
        if self.tabs.tabText(index)=='Outputs': QTimer.singleShot(0,self.refresh_output_layout)
    def show_run(self,row):
        if 0<=row<len(self.runs):
            f=self.runs[row]/'config.json'; self.info.setPlainText(f.read_text() if f.exists() else 'No configuration file.'); self.populate_outputs(self.runs[row])
    def populate_outputs(self,run):
        self.current_run=run; self.video_cache={}; self.video_index=0
        config_path=run/'config.json'; self.current_run_config=json.loads(config_path.read_text()) if config_path.exists() else {}
        maps=run/'fft_maps.npz'; raw=run/'average_cycle_raw.npy'
        if not maps.exists() or not raw.exists():
            for view in (self.power_view,self.phase_view,self.mean_view,self.movie_view): view.view.setPixmap(QPixmap()); view.view.setText('Incomplete cached output')
            return
        fft=np.load(maps); self.power_data=fft['power_over_f0']; self.phase_data=fft['phase']; self.mean_data=np.load(raw).mean(axis=0)
        self.render_static_outputs(); self.refresh_movie()
    def set_image(self,view,image):
        image=np.ascontiguousarray(image); view.image_data=image; h,w=image.shape[:2]; fmt=QImage.Format_RGB888 if image.ndim==3 else QImage.Format_Grayscale8; q=QImage(image.data,w,h,image.strides[0],fmt); side=max(1,min(view.view.width(),view.view.height())); view.view.setPixmap(QPixmap.fromImage(q).scaled(side,side,Qt.KeepAspectRatio,Qt.SmoothTransformation)); view.view.setText('')
    def normalize(self,data,low,high):
        lo,hi=np.percentile(data,[low,high]); return np.clip((data-lo)/max(hi-lo,1e-12),0,1)
    def panel_normalize(self,data,panel):
        low,high=panel.low.value(),panel.high.value()
        if low>=high:
            if self.sender() is panel.low: panel.high.setValue(min(100,low+1))
            else: panel.low.setValue(max(0,high-1))
            low,high=panel.low.value(),panel.high.value()
        lo,hi=np.percentile(data,[low,high]); panel.high_text.setText(f'{hi:+.3f}'); panel.low_text.setText(f'{lo:+.3f}'); return np.clip((data-lo)/max(hi-lo,1e-12),0,1)
    def set_colorbar(self,panel,cmap,low,high):
        gradient=np.linspace(1,0,256)[:,None]; rgb=(colormaps[cmap](gradient)[...,:3]*255).astype('uint8'); rgb=np.repeat(rgb,18,axis=1); h,w=rgb.shape[:2]; q=QImage(np.ascontiguousarray(rgb).data,w,h,rgb.strides[0],QImage.Format_RGB888); panel.colorbar.setPixmap(QPixmap.fromImage(q).scaled(18,max(80,panel.view.height()),Qt.IgnoreAspectRatio,Qt.SmoothTransformation))
    def render_static_outputs(self):
        power_norm=self.panel_normalize(self.power_data,self.power_view); self.set_image(self.power_view,(colormaps['magma'](power_norm)[...,:3]*255).astype('uint8')); self.set_colorbar(self.power_view,'magma',0,1)
        phase_norm=self.panel_normalize(self.phase_data,self.phase_view); phase_rgb=(colormaps['hsv'](phase_norm)[...,:3]*255)
        if self.phase_scale.isChecked(): phase_rgb*=power_norm[...,None]
        self.set_image(self.phase_view,phase_rgb.astype('uint8')); self.set_colorbar(self.phase_view,'hsv',0,1)
        mean_norm=self.panel_normalize(self.mean_data,self.mean_view); self.set_image(self.mean_view,(mean_norm*255).astype('uint8')); self.set_colorbar(self.mean_view,'gray',0,1)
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
        if self.complete_switch.isChecked() and self.raw_switch.isChecked(): self.raw_switch.blockSignals(True); self.raw_switch.setChecked(False); self.raw_switch.blockSignals(False)
        name=self.movie_name(); path=run/name
        if name=='complete_dff.npy' and not path.exists():
            if QMessageBox.question(self,'Generate complete movie','The complete DFF movie is not cached. Generate it now?')==QMessageBox.Yes:
                self.complete_switch.blockSignals(True); self.complete_switch.setChecked(False); self.complete_switch.blockSignals(False); self.tabs.setCurrentIndex(0); self.generate_complete_movie()
            else: self.complete_switch.blockSignals(True); self.complete_switch.setChecked(False); self.complete_switch.blockSignals(False)
            return
        if path.exists():
            if name not in self.video_cache: self.video_cache[name]=np.load(path)
            self.video_index=0; self.time_slider.setMaximum(max(0,len(self.video_cache[name])-1)); self.update_movie_range(); self.next_video_frame()
        else: self.movie_view.view.setPixmap(QPixmap()); self.movie_view.view.setText(f'Missing {name}')
    def seek_video(self,value):
        self.video_index=value
        if self.video_timer.isActive(): self.playback_start_index=value; self.playback_clock.restart()
        self.next_video_frame()
    def movie_name(self): return 'complete_dff.npy' if self.complete_switch.isChecked() else ('average_cycle_raw.npy' if self.raw_switch.isChecked() else 'average_cycle_dff.npy')
    def next_video_frame(self):
        run=self.output_selected_run(); name=self.movie_name(); arr=self.video_cache.get(name)
        if arr is None or len(arr)==0: return
        if self.video_timer.isActive(): self.video_index=(self.playback_start_index+int(self.playback_clock.elapsed()*self.fps.value()/1000))%len(arr)
        self.video_index=min(self.video_index,len(arr)-1); lo,hi=self.movie_range; movie_norm=np.clip((arr[self.video_index]-lo)/max(hi-lo,1e-12),0,1); self.set_image(self.movie_view,(movie_norm*255).astype('uint8')); self.set_colorbar(self.movie_view,'gray',0,1); self.movie_view.color_label.setText('Pixel' if self.raw_switch.isChecked() else 'ΔF/F'); duration=float(self.current_run_config.get('duration',5.0)) if name=='complete_dff.npy' else 5.0; self.movie_time.setText(f'{self.video_index/max(len(arr)-1,1)*duration:.2f} s'); self.time_slider.blockSignals(True); self.time_slider.setValue(self.video_index); self.time_slider.blockSignals(False)
    def update_movie_range(self):
        name=self.movie_name(); arr=self.video_cache.get(name)
        if arr is None: return
        low,high=self.movie_view.low.value(),self.movie_view.high.value()
        if low>=high: high=min(100,low+1); self.movie_view.high.setValue(high)
        lo,hi=np.percentile(arr,[low,high]); self.movie_range=(lo,hi); self.movie_view.high_text.setText(f'{hi:+.3f}'); self.movie_view.low_text.setText(f'{lo:+.3f}')
    def refresh_preview(self):
        if hasattr(self,'power_data'): self.render_static_outputs()
        if hasattr(self,'video_cache') and self.video_cache: self.update_movie_range(); self.next_video_frame()
    def toggle_video(self):
        if self.video_timer.isActive(): self.video_timer.stop(); self.play_btn.setText('Play')
        else: self.playback_start_index=self.video_index; self.playback_clock.start(); self.video_timer.start(10); self.play_btn.setText('Pause')
    def update_fps(self):
        if self.video_timer.isActive(): self.playback_start_index=self.video_index; self.playback_clock.restart()
    def show_export_menu(self,panel,position):
        if not hasattr(panel,'image_data'): return
        menu=QMenu(self); image_action=menu.addAction('Export displayed image…'); movie_action=None
        if panel is self.movie_view: movie_action=menu.addAction('Export displayed movie…')
        chosen=menu.exec(panel.view.mapToGlobal(position))
        if chosen is image_action: self.export_panel_image(panel)
        elif chosen is movie_action: self.export_displayed_movie()
    def export_panel_image(self,panel):
        path,_=QFileDialog.getSaveFileName(self,'Export displayed image','displayed_output.png','PNG image (*.png)')
        if not path: return
        if not path.lower().endswith('.png'): path+='.png'
        iio.imwrite(path,panel.image_data)
        self.status.setText(f'Exported image: {path}')
    def export_displayed_movie(self):
        name=self.movie_name(); movie=self.video_cache.get(name)
        if movie is None:
            QMessageBox.warning(self,'No movie loaded','Select a displayed movie before exporting.')
            return
        path,_=QFileDialog.getSaveFileName(self,'Export displayed movie','displayed_movie.mp4','MP4 video (*.mp4)')
        if not path: return
        if not path.lower().endswith('.mp4'): path+='.mp4'
        lo,hi=self.movie_range
        try:
            with imageio.get_writer(path,format='FFMPEG',fps=self.fps.value(),codec='libx264',quality=8) as writer:
                for frame in movie: writer.append_data(np.clip((frame-lo)/max(hi-lo,1e-12)*255,0,255).astype('uint8'))
            self.status.setText(f'Exported movie: {path}')
        except Exception as error: QMessageBox.critical(self,'Movie export failed',str(error))
    def generate_complete_movie(self):
        run=self.selected_run() or self.output_selected_run()
        if not run:
            QMessageBox.information(self,'No cached run','Run the FFT analysis first, then select its cached run.')
            return
        config_path=run/'config.json'
        if not config_path.exists():
            QMessageBox.warning(self,'Missing configuration','The selected cached run has no configuration file.')
            return
        cfg=json.loads(config_path.read_text()); self.complete_btn.setEnabled(False); self.status.setText('Preparing complete DFF movie…'); self.info.setPlainText('Preparing complete DFF movie…\n\nThe full trial is processed in chunks; baseline, detrending, and video writing will report progress here.')
        self.complete_worker=CompleteMovieWorker(cfg,run); self.complete_worker.progress.connect(self.update_progress); self.complete_worker.finished_run.connect(self.complete_movie_done); self.complete_worker.failed.connect(self.complete_movie_failed); self.complete_worker.start()
    def complete_movie_done(self,path):
        self.complete_btn.setEnabled(True); self.status.setText('Complete DFF movie saved.'); self.populate_outputs(Path(path)); self.tabs.setCurrentIndex(1); self.complete_switch.setChecked(True)
    def complete_movie_failed(self,message):
        self.complete_btn.setEnabled(True); QMessageBox.critical(self,'Complete movie failed',message)
    def resizeEvent(self,event):
        super().resizeEvent(event); QTimer.singleShot(0,self.refresh_output_layout)
    def refresh_output_layout(self):
        if hasattr(self,'power_data'): self.render_static_outputs()
        if hasattr(self,'video_cache') and self.video_cache: self.next_video_frame()
    def run(self):
        if not self.exp.currentText(): return
        source=self.sources.currentItem().text() if self.sources.currentItem() else 'P1/R001/suite2p/plane0'
        try: cfg={'user_id':self.user.currentText(),'experiment_id':self.exp.currentText(),'source':source,'period':self.number(self.period),'duration':self.number(self.duration),'exclude':self.number(self.exclude),'frequency':self.number(self.frequency) or None,'minimum_video_value':self.number(self.minimum_video_value),'spatial_sigma':self.number(self.sigma),'temporal':self.number(self.temporal,True),'circular':self.circular.currentText()=='Circular','detrend':self.number(self.detrend),'downsample':self.number(self.downsample,True),'baseline_floor':10.0}
        except ValueError: QMessageBox.warning(self,'Invalid analysis setting','Enter numeric values in all analysis-setting fields.'); return
        self.run_btn.setEnabled(False); self.worker=AnalysisWorker(cfg); self.worker.progress.connect(self.update_progress); self.worker.finished_run.connect(self.done); self.worker.failed.connect(self.fail); self.worker.start()
    def update_progress(self,done,total,stage):
        self.progress.setMaximum(max(1,total)); self.progress.setValue(done); self.status.setText(f'{stage}: {done}/{total}')
        if stage.startswith('saving') or stage.startswith('complete movie'): self.info.setPlainText(f'{stage.title()}…\n\nWriting cached analysis outputs. The interface will update automatically when complete.')
    def done(self,path):
        self.run_btn.setEnabled(True); self.load()
        index=self.run_dropdown.findText(Path(path).name)
        if index >= 0:
            self.run_dropdown.setCurrentIndex(index)
            self.runsbox.setCurrentRow(index)
        self.status.setText(f'Finished: {path}')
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
    def clear_all_runs(self):
        if not self.runs: return
        count=len(self.runs)
        if QMessageBox.question(self,'Clear all cached runs',f'Permanently delete all {count} cached runs for this experiment?') != QMessageBox.Yes: return
        import shutil
        cache_root=self.runs[0].parent
        for run in self.runs: shutil.rmtree(run)
        self.refresh_runs(cache_root.parent)
        self.status.setText(f'Cleared {count} cached runs.')
    def open_run(self):
        run=self.selected_run()
        if run: os.system(f'xdg-open "{run}"')


if __name__=='__main__':
    app=QApplication(sys.argv); w=MainWindow(); w.show(); sys.exit(app.exec())
