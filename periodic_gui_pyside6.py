#!/usr/bin/env python3
"""PySide6 GUI for periodic retinotopy analysis."""
import json, os, sys
from pathlib import Path
import numpy as np
from PySide6.QtCore import QUrl, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSlider, QSpinBox, QSplitter, QTabWidget, QTextEdit, QVBoxLayout, QWidget)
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
        root=QWidget(); self.setCentralWidget(root); outer=QVBoxLayout(root); header=QWidget(); header.setStyleSheet('background:#162534; border-radius:8px;'); hl=QVBoxLayout(header); title=QLabel('periodicGUI'); title.setStyleSheet('color:white;font-size:24pt;font-weight:700;'); sub=QLabel('Frequency-encoded retinotopy analysis'); sub.setStyleSheet('color:#b9c9d6;font-size:11pt;'); hl.addWidget(title); hl.addWidget(sub); outer.addWidget(header)
        load=QGroupBox('Experiment'); lf=QFormLayout(load); self.user=QComboBox(); self.user.setEditable(True); self.user.addItem('adamranson'); self.exp=QComboBox(); self.exp.setEditable(True); self.load_btn=QPushButton('Load experiment'); self.load_btn.clicked.connect(self.load); lf.addRow('User ID',self.user); lf.addRow('Experiment ID',self.exp); lf.addRow('',self.load_btn); outer.addWidget(load)
        self.tabs=QTabWidget(); outer.addWidget(self.tabs,1); analysis_tab=QWidget(); self.tabs.addTab(analysis_tab,'Analysis'); analysis_outer=QVBoxLayout(analysis_tab)
        split=QSplitter(Qt.Horizontal); analysis_outer.addWidget(split); left=QWidget(); ll=QVBoxLayout(left); self.sources=QListWidget(); self.conds=QListWidget(); self.runsbox=QListWidget(); self.conds.currentRowChanged.connect(self.show_condition); self.runsbox.currentRowChanged.connect(self.show_run); ll.addWidget(QLabel('Recording sources')); ll.addWidget(self.sources); ll.addWidget(QLabel('Stimulus conditions')); ll.addWidget(self.conds); ll.addWidget(QLabel('Cached runs')); ll.addWidget(self.runsbox); split.addWidget(left)
        right=QWidget(); rl=QVBoxLayout(right); self.info=QTextEdit(); self.info.setReadOnly(True); rl.addWidget(self.info,1); settings=QGroupBox('Analysis settings'); form=QFormLayout(settings); self.period=self.ds(5); self.duration=self.ds(300); self.exclude=self.ds(0); self.frequency=self.ds(0); self.sigma=self.ds(0); self.radius=self.ispin(0); self.temporal=self.ispin(1); self.detrend=self.ds(30); self.downsample=self.ispin(1); self.circular=QComboBox(); self.circular.addItems(['Circular','Non-circular']);
        for label,w in [('Stimulus period (s)',self.period),('Stimulus duration (s)',self.duration),('Exclude initial stimulus (s)',self.exclude),('Analysis frequency (Hz; 0=period)',self.frequency),('Spatial Gaussian sigma',self.sigma),('Gaussian radius',self.radius),('Temporal smoothing (frames)',self.temporal),('Detrend window (s; 0=off)',self.detrend),('Spatial downsample factor',self.downsample),('Temporal boundary',self.circular)]: form.addRow(label,w)
        self.run_btn=QPushButton('Run FFT analysis'); self.run_btn.setObjectName('run'); self.run_btn.clicked.connect(self.run); form.addRow('',self.run_btn); rl.addWidget(settings); self.progress=QProgressBar(); rl.addWidget(self.progress); self.status=QLabel('Load an experiment to begin.'); rl.addWidget(self.status); actions=QHBoxLayout(); rename=QPushButton('Rename run'); rename.clicked.connect(self.rename); delete=QPushButton('Delete run'); delete.clicked.connect(self.delete); openb=QPushButton('Open run folder'); openb.clicked.connect(self.open_run); actions.addWidget(rename); actions.addWidget(delete); actions.addWidget(openb); actions.addStretch(); rl.addLayout(actions); split.addWidget(right); split.setSizes([350,900])
        outputs=QWidget(); self.tabs.addTab(outputs,'Outputs'); ol=QVBoxLayout(outputs); self.output_run=QLabel('Select a cached run in the Analysis tab.'); ol.addWidget(self.output_run)
        output_split=QSplitter(Qt.Horizontal); ol.addWidget(output_split,1); lists=QWidget(); lists_layout=QVBoxLayout(lists); lists_layout.addWidget(QLabel('Cached runs')); self.output_runs=QListWidget(); self.output_runs.currentRowChanged.connect(self.show_output_run); lists_layout.addWidget(self.output_runs); lists_layout.addWidget(QLabel('Figures')); self.figure_list=QListWidget(); self.figure_list.currentItemChanged.connect(self.preview_figure); lists_layout.addWidget(self.figure_list); lists_layout.addWidget(QLabel('Videos')); self.video_list=QListWidget(); self.video_list.currentItemChanged.connect(self.select_video); lists_layout.addWidget(self.video_list); output_split.addWidget(lists)
        preview=QWidget(); preview_layout=QVBoxLayout(preview); self.preview=QLabel('Select a figure to preview'); self.preview.setAlignment(Qt.AlignCenter); self.preview.setMinimumSize(500,280); self.preview.setStyleSheet('background:white;border:1px solid #dce4e8;border-radius:6px;'); preview_layout.addWidget(self.preview,1); controls=QHBoxLayout(); self.play_btn=QPushButton('Play'); self.play_btn.clicked.connect(self.toggle_video); controls.addWidget(self.play_btn); self.low_slider=self.contrast_slider(5); self.high_slider=self.contrast_slider(95); controls.addWidget(QLabel('Low')); controls.addWidget(self.low_slider); controls.addWidget(QLabel('High')); controls.addWidget(self.high_slider); preview_layout.addLayout(controls); self.output_details=QTextEdit(); self.output_details.setReadOnly(True); self.output_details.setMaximumHeight(90); preview_layout.addWidget(self.output_details); buttons=QHBoxLayout(); open_file=QPushButton('Open selected file'); open_file.clicked.connect(self.open_selected_output); open_folder=QPushButton('Open output folder'); open_folder.clicked.connect(self.open_output_folder); buttons.addWidget(open_file); buttons.addWidget(open_folder); buttons.addStretch(); preview_layout.addLayout(buttons); output_split.addWidget(preview); output_split.setSizes([330,920]); self.video_frames=None; self.video_index=0; self.video_timer=QTimer(); self.video_timer.timeout.connect(self.next_video_frame)
    def ds(self,v): w=QDoubleSpinBox(); w.setRange(0,100000); w.setDecimals(4); w.setValue(v); return w
    def ispin(self,v): w=QSpinBox(); w.setRange(1,10000); w.setValue(v); return w
    def contrast_slider(self,value): w=QSlider(Qt.Horizontal); w.setRange(0,100); w.setValue(value); w.valueChanged.connect(lambda _: self.refresh_preview()); return w
    def load(self):
        try:
            p,r,s,c=experiment_info(self.user.currentText(),self.exp.currentText()); self.sources.clear(); self.sources.addItems(s); self.conditions=c; self.conds.clear(); self.conds.addItems([f'{i+1}: x={x.get("F1_x")} y={x.get("F1_y")} stim={x.get("stim")}' for i,x in enumerate(c)]); self.info.setPlainText(f'Processed: {p}\nRaw: {r}\nConditions: {len(c)}'); self.refresh_runs(p); self.status.setText('Experiment loaded.')
        except Exception as e: QMessageBox.critical(self,'Load failed',str(e))
    def show_condition(self,row):
        if 0<=row<len(self.conditions): self.info.setPlainText(json.dumps(self.conditions[row],indent=2))
    def refresh_runs(self,p): self.runs=sorted((p/'periodic').glob('run_*')) if (p/'periodic').exists() else []; self.runsbox.clear(); self.runsbox.addItems([x.name for x in self.runs]); self.output_runs.clear(); self.output_runs.addItems([x.name for x in self.runs])
    def show_run(self,row):
        if 0<=row<len(self.runs):
            f=self.runs[row]/'config.json'; self.info.setPlainText(f.read_text() if f.exists() else 'No configuration file.'); self.populate_outputs(self.runs[row])
    def populate_outputs(self,run):
        self.output_run.setText(f'Outputs for {run.name}'); self.figure_list.clear(); self.video_list.clear(); self.preview.clear(); self.preview.setText('Select a figure to preview.'); self.output_details.clear()
        for path in sorted(run.rglob('*')):
            if path.is_file() and path.suffix.lower() in {'.png','.jpg','.jpeg','.svg'}: self.figure_list.addItem(str(path.relative_to(run)))
            elif path.is_file() and path.suffix.lower() in {'.mp4','.npy'}: self.video_list.addItem(str(path.relative_to(run)))
    def show_output_run(self,row):
        if 0<=row<len(self.runs): self.populate_outputs(self.runs[row])
    def output_selected_run(self): return self.runs[self.output_runs.currentRow()] if 0<=self.output_runs.currentRow()<len(self.runs) else None
    def output_path(self,item):
        run=self.output_selected_run() or self.selected_run(); return run/item.text() if run and item else None
    def preview_figure(self,item,previous=None):
        path=self.output_path(item)
        if not path: return
        self.video_widget.hide(); self.preview.show(); self.output_details.setPlainText(str(path)); self.refresh_preview()
        if path.suffix.lower() == '.svg': self.preview.setText('SVG figure selected. Use “Open selected file” to view it.')
        else:
            self.preview.setText(''); self.refresh_preview()
    def select_video(self,item,previous=None):
        path=self.output_path(item)
        if path and path.suffix.lower()=='.mp4': self.preview.show(); self.video_frames=iio.imiter(path,index=None); self.video_index=0; self.output_details.setPlainText(str(path)); self.play_btn.setText('Play')
    def refresh_preview(self):
        item=self.figure_list.currentItem(); path=self.output_path(item)
        if not path or path.suffix.lower()=='.svg': return
        image=iio.imread(path)
        if image.ndim==2: image=np.repeat(image[...,None],3,axis=2)
        image=image[...,:3].astype(float); lo=np.percentile(image,self.low_slider.value()); hi=np.percentile(image,self.high_slider.value()); image=np.clip((image-lo)/max(hi-lo,1e-9)*255,0,255).astype('uint8'); h,w=image.shape[:2]; qimage=QImage(image.data,w,h,image.strides[0],QImage.Format_RGB888); self.preview.setPixmap(QPixmap.fromImage(qimage).scaled(self.preview.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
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
