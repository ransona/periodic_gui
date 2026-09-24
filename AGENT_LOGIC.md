# Internal logic for another agent

1. Resolve `(user_id, experiment_id)` with `preprocess_pipeline.shared.paths.find_paths`.
2. Inspect `P1/R001/suite2p/plane0` and any `ch2`/additional planes for `ops.npy`, `data.bin`, and Timeline frame times. The GUI reports these as available recording sources.
3. Parse the root `*_all_trials.csv`; group rows by stimulus parameters and expose the full row in the condition panel. The displayed temporal frequency is `1/period` when a period is supplied, otherwise the `F1_speed` parameter is shown as the temporal-frequency field.
4. Detect the first BonVision rising edge from Timeline unless the user supplies an onset. Treat the requested stimulus interval as `onset + exclude_initial` through `onset + duration`.
5. Build exact cycle boundaries from absolute Timeline seconds, not accumulated frame counts. Sample each cycle onto a common frame grid and average corresponding frames.
6. Compute per-pixel ΔF/F as `(cycle - per-pixel cycle mean) / per-pixel cycle mean`, then apply optional spatial Gaussian filtering, centered temporal smoothing (circular when requested), detrending, and spatial downsampling.
7. FFT each pixel. Cache phase, amplitude, power, frequencies, average raw cycle, ΔF/F cycle, filtered cycle, and figures in `periodic/run_<hash>/`. The power map is power at the requested frequency divided by F0 power.
8. A run hash is derived from experiment, source path, selected conditions, plane/channel, period/frequency, timing, smoothing, detrending, and downsampling settings. Identical settings reuse the cache.
9. GUI worker threads emit progress `(processed pixels, total pixels)` and completion/error messages; no analysis work runs on the Tk event loop.
