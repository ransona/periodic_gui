# Agent implementation logic

`periodic_gui_pyside6.py` is the UI layer; `periodic_gui.py` owns the data-processing functions. Keep analysis work in worker threads and communicate with the UI through Qt signals.

1. Resolve an experiment through `preprocess_pipeline.shared.paths.find_paths(user_id, experiment_id)`. Discover Suite2p sources from `P*/R*/suite2p/plane*`, then read `ops.npy`, `data.bin`, and `timeline_frame_times.npy`.
2. Read `*_all_trials.csv` to present stimulus conditions. For gratings, interpret `F1_speed` as cycles per second and infer period as `1 / speed`; populate both period and initial exclusion with that inferred period.
3. Before analysis, scan `data.bin` for its global minimum. Add one constant offset so the source minimum is at least `minimum_video_value` (default 10), and save both the source minimum and applied offset in `config.json`.
4. Detect the first BonVision rising edge from Timeline. Average periodic cycles by sampling exact absolute-time boundaries onto a shared cycle grid.
5. Derive the cycle DFF movie independently per pixel: `(frame - cycle_mean) / max(abs(cycle_mean), baseline_floor)`. Its display movie can receive spatial Gaussian filtering, temporal smoothing, and short circular detrending.
6. For response maps, filter a copy of the raw averaged cycle with the requested spatial Gaussian (`radius = ceil(3*sigma)`) and temporal smoother, then FFT it. Compute response amplitude as `2 * abs(F_target) / max(abs(F0), baseline_floor * n_frames)` and phase as `angle(F_target)`. Do not divide by the F0 component of mean-subtracted DFF data.
7. Cache each run under `periodic/NNN_YYMMDD/`. A configuration-derived cache key is stored in `config.json`; matching complete caches are reused. New folders use the next numeric prefix.
8. The complete-movie generator operates on the full selected trial in RAM. It computes full-trial per-pixel DFF, applies configured spatial Gaussian and temporal smoothing, detrends once over the full time axis, then writes a `.npy`, `.mp4`, and metadata JSON. This avoids repeated overlapping detrending chunks.
9. In Outputs, each map owns its display range. The power range can optionally control phase brightness. Phase is meaningful only where response amplitude is reliable. The movie player is elapsed-time driven: it selects the frame implied by elapsed time and configured FPS, skipping frames when rendering cannot keep up.
