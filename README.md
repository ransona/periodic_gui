# periodicGUI

A PySide6 desktop tool for periodic-response imaging analysis. It loads a lab experiment, derives grating timing from its trial table, generates cached frequency/phase maps, and previews cycle and full-trial DFF movies.

## Install or repair

This program expects the lab `preprocess_pipeline` package and its data-path configuration to already be available. The recommended Python environment is `sci`:

```bash
cd /home/adamranson/code/periodicGUI
conda run -n sci python -m pip install -r requirements.txt
```

If the Qt application cannot start on Debian/Ubuntu and reports an `xcb` or `xcb-cursor` error, install the system runtime once:

```bash
sudo apt install libxcb-cursor0
```

If MP4 export or video generation reports that FFmpeg is unavailable, rerun the `pip install` command above; it installs ImageIO's FFmpeg support.

## Run

```bash
conda run -n sci python /home/adamranson/code/periodicGUI/periodic_gui_pyside6.py
```

On launch, the experiment defaults to `2026-09-23_06_ESYB190`. Click **Load experiment**, choose a cached run, adjust settings, and click **Run FFT analysis**.

The grating condition panel reports the stimulus speed and inferred period. These populate the period and initial-exclusion fields. Default spatial Gaussian sigma and temporal smoothing are both 5.

## Outputs

Cached runs live in the experiment's `periodic/` folder as numbered, dated directories such as `001_260924`.

The Outputs tab shows:

- periodic response amplitude relative to the raw DC baseline (`2|Ff|/|F0|`);
- preferred phase;
- mean cycle frame; and
- the raw or DFF average-cycle movie.

Use **Generate complete DFF movie** for the full trial. It loads the selected trial into RAM, applies configured spatial/temporal filtering and detrending, then writes `complete_dff.npy`, `complete_dff.mp4`, and `complete_dff.json` into the selected run. Selecting **Show complete movie** generates it on demand if absent.

The `Minimum video value after offset` setting offsets the entire source movie so its global minimum is at least the requested value (default 10). This prevents unstable baseline normalization for signed imaging data.
