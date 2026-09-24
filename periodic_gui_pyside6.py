#!/usr/bin/env python3
"""PySide6 GUI for periodic retinotopy analysis."""
import json, os, sys
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSpinBox, QSplitter, QTabWidget, QTextEdit, QVBoxLayout, QWidget)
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
        split=QSplitter(Qt.Horizontal); outer.addWidget(split,1); left=QWidget(); ll=QVBoxLayout(left); self.sources=QListWidget(); self.conds=QListWidget(); self.runsbox=QListWidget(); self.conds.currentRowChanged.connect(self.show_condition); self.runsbox.currentRowChanged.connect(self.show_run); ll.addWidget(QLabel('Recording sources')); ll.addWidget(self.sources); ll.addWidget(QLabel('Stimulus conditions')); ll.addWidget(self.conds); ll.addWidget(QLabel('Cached runs')); ll.addWidget(self.runsbox); split.addWidget(left)
        right=QWidget(); rl=QVBoxLayout(right); self.info=QTextEdit(); self.info.setReadOnly(True); rl.addWidget(self.info,1); settings=QGroupBox('Analysis settings'); form=QFormLayout(settings); self.period=self.ds(5); self.duration=self.ds(300); self.exclude=self.ds(0); self.frequency=self.ds(0); self.sigma=self.ds(0); self.radius=self.ispin(0); self.temporal=self.ispin(1); self.detrend=self.ds(30); self.downsample=self.ispin(1); self.circular=QComboBox(); self.circular.addItems(['Circular','Non-circular']);
        for label,w in [('Stimulus period (s)',self.period),('Stimulus duration (s)',self.duration),('Exclude initial stimulus (s)',self.exclude),('Analysis frequency (Hz; 0=period)',self.frequency),('Spatial Gaussian sigma',self.sigma),('Gaussian radius',self.radius),('Temporal smoothing (frames)',self.temporal),('Detrend window (s; 0=off)',self.detrend),('Spatial downsample factor',self.downsample),('Temporal boundary',self.circular)]: form.addRow(label,w)
        self.run_btn=QPushButton('Run FFT analysis'); self.run_btn.setObjectName('run'); self.run_btn.clicked.connect(self.run); form.addRow('',self.run_btn); rl.addWidget(settings); self.progress=QProgressBar(); rl.addWidget(self.progress); self.status=QLabel('Load an experiment to begin.'); rl.addWidget(self.status); actions=QHBoxLayout(); rename=QPushButton('Rename run'); rename.clicked.connect(self.rename); delete=QPushButton('Delete run'); delete.clicked.connect(self.delete); openb=QPushButton('Open run folder'); openb.clicked.connect(self.open_run); actions.addWidget(rename); actions.addWidget(delete); actions.addWidget(openb); actions.addStretch(); rl.addLayout(actions); split.addWidget(right); split.setSizes([350,900])
    def ds(self,v): w=QDoubleSpinBox(); w.setRange(0,100000); w.setDecimals(4); w.setValue(v); return w
    def ispin(self,v): w=QSpinBox(); w.setRange(1,10000); w.setValue(v); return w
    def load(self):
        try:
            p,r,s,c=experiment_info(self.user.currentText(),self.exp.currentText()); self.sources.clear(); self.sources.addItems(s); self.conditions=c; self.conds.clear(); self.conds.addItems([f'{i+1}: x={x.get("F1_x")} y={x.get("F1_y")} stim={x.get("stim")}' for i,x in enumerate(c)]); self.info.setPlainText(f'Processed: {p}\nRaw: {r}\nConditions: {len(c)}'); self.refresh_runs(p); self.status.setText('Experiment loaded.')
        except Exception as e: QMessageBox.critical(self,'Load failed',str(e))
    def show_condition(self,row):
        if 0<=row<len(self.conditions): self.info.setPlainText(json.dumps(self.conditions[row],indent=2))
    def refresh_runs(self,p): self.runs=sorted((p/'periodic').glob('run_*')) if (p/'periodic').exists() else []; self.runsbox.clear(); self.runsbox.addItems([x.name for x in self.runs])
    def show_run(self,row):
        if 0<=row<len(self.runs):
            f=self.runs[row]/'config.json'; self.info.setPlainText(f.read_text() if f.exists() else 'No configuration file.')
    def run(self):
        if not self.exp.currentText(): return
        source=self.sources.currentItem().text() if self.sources.currentItem() else 'P1/R001/suite2p/plane0'; cfg={'user_id':self.user.currentText(),'experiment_id':self.exp.currentText(),'source':source,'period':self.period.value(),'duration':self.duration.value(),'exclude':self.exclude.value(),'frequency':self.frequency.value() or None,'spatial_sigma':self.sigma.value(),'spatial_radius':self.radius.value(),'temporal':self.temporal.value(),'circular':self.circular.currentText()=='Circular','detrend':self.detrend.value(),'downsample':self.downsample.value(),'baseline_floor':100.0}; self.run_btn.setEnabled(False); self.worker=AnalysisWorker(cfg); self.worker.progress.connect(lambda d,t,k:(self.progress.setMaximum(t),self.progress.setValue(d),self.status.setText(f'{k}: {d}/{t}'))); self.worker.finished_run.connect(self.done); self.worker.failed.connect(self.fail); self.worker.start()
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
