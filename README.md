# Rclip Control Centre 0.3.0 (Stage 3 prototype)

A graphical front end for the Rclip image-search AppImage. It never modifies Rclip.

## Run
    ./run.sh            # or: python3 -m rclip_control
On first start a "Find Rclip" dialog opens. Settings are stored in `~/.config/rclip-control/config.json`.
Use `--config-dir /some/folder` to try the program without touching your real settings.

## Tests
    python3 -m unittest discover -s tests -v
Optional check against your real Rclip: see the docstring of `tests/test_real_rclip.py`.

## Layout
    rclip_control/core/    no Qt: config, discovery (version/--help), folder locator, process runner
    rclip_control/gui/     PySide6 windows and background threads
    tests/                 unit tests with a stand-in Rclip, GUI smoke tests (offscreen)
    docs/DEPENDENCIES.md

## Implemented
Rclip installation locator, version/capability detection, search directory, query, search with progress and
cancel, result list (score, file, path, count), persisted settings.
Stage 3 adds installed image-viewer discovery, a searchable viewer picker, a persistent default viewer, automatic opening after a search (optional output mode), and opening selected result rows. Not yet: Rclip interactive mode and thumbnail window (stage 4), packaging (stage 5).

## Build a self-contained AppImage (Stage 5 packaging)

The project now includes `pyproject.toml` and `build-appimage.sh`. The AppImage build bundles its own
Python runtime and the PySide6 dependency; it does not rely on the target computer having Python or
PySide6 installed. Rclip and the selected external image viewer remain separate applications.

On an x86_64 Linux build machine with internet access, run:

    ./build-appimage.sh

The resulting AppImage is placed in `dist/`. The first build downloads the packaging tools and Python/
Python-package components it needs. Review `python -m appimage.ctl check` output before building.

Important: build on the oldest Linux baseline you intend to support, then test the resulting AppImage
on every target computer. AppImages do not bundle the host's glibc, and they do not guarantee compatibility
with every Linux distribution. This build currently targets x86_64 Intel/AMD Linux, not ARM Linux.

The original source-based launcher remains available as `./run.sh` for development and troubleshooting.
