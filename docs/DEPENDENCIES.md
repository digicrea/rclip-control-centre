# Dependencies

| Dependency | Why it is needed | How it is installed |
|---|---|---|
| Python 3.14 (system `python3`) | Runs the application | Already part of Kubuntu |
| PySide6 6.10.2: `python3-pyside6.qtwidgets` (pulls in `.qtcore`, `.qtgui`, `libpyside6-py3-6.10`, `libshiboken6-py3-6.10`) | The Qt window toolkit; the only module imports are `QtCore`, `QtGui`, `QtWidgets` | `sudo apt install python3-pyside6.qtwidgets` (done, verified: 6.10.2) |
| Rclip AppImage (4.1.3 tested) | The search engine; executed as a subprocess, never modified | Provided by you, in any folder |
| FUSE 2 (`libfuse2t64`) | Needed by AppImages in general. Only needed if an AppImage fails with a FUSE error | Not installed or changed by this app |
| Desktop Entry applications (XDG) | Discover installed image viewers such as gThumb and Gwenview | Uses existing `.desktop` files; no extra Python package |
| gThumb / Gwenview or another image viewer | Optional external result destination (stage 3) | Install through the distribution package manager if desired |
| Konsole | Only for Rclip's interactive terminal UI (stage 4) | Part of Kubuntu |

Everything else is the Python standard library (`subprocess`, `json`, `pathlib`, `threading`, `re`, `os`).
No pip packages, no virtual environment, no root privileges.

Optional, not installed: `python3-pyside6.qttest` (not needed; the tests avoid QtTest).

Packaging note: the `core/` package never imports Qt, so a later AppImage only has to bundle PySide6 for `gui/`.
