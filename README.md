# periodicGUI

`periodicGUI` is a PySide6 desktop application for frequency-encoded imaging retinotopy. Enter a lab `user ID` and `experiment ID`, load the experiment, inspect available planes/channels and stimulus conditions, choose analysis settings, and run a cached FFT analysis.

The pipeline uses Timeline microscope frame times, BonVision stimulus timing, Suite2p `data.bin`, and the experiment trial table. It can exclude an initial portion of the stimulus, average repeated cycles, apply spatial Gaussian and temporal centered/circular smoothing, detrend with a moving window, and optionally downsample spatially.

Outputs are stored under the experiment root in `periodic/` with a hash-named run folder containing configuration JSON, averaged raw/ΔF/F cycle videos, phase and amplitude maps, a 0–1 Hz spectrum, and a README sidecar. Re-running identical settings reuses the cached run.

## Run

```bash
conda install -n sci -c conda-forge pyside6
conda run -n sci python periodic_gui_pyside6.py
```

The GitHub repository is intended to be private under `ransona/periodicGUI`.
