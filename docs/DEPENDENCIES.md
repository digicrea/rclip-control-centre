# Dependencies

## Running from source

| Dependency | Purpose |
|---|---|
| Python 3.10 or newer | Runs the application |
| PySide6 6.10.2 | Qt GUI framework |
| Rclip AppImage 4.1.3 or compatible version | Image-search engine; installed separately |
| External image viewer | Opens selected search results; optional |

Install the Python dependencies using the project's packaging configuration.
The source launcher (`run.sh`) uses the system Python installation.

## Building the AppImage

The build script requires:
- Linux x86_64.
- Python with the `venv` and `pip` modules.
- Internet access for downloading build dependencies.

The build script creates a local virtual environment and installs the project
and the AppImage packaging tool. The AppImage configuration specifies Python
3.14 for the bundled runtime.

The resulting AppImage includes Python, PySide6 and the required Qt runtime
components. These do not need to be installed separately on the target system.

## External requirements

- Rclip must be installed separately.
- An external image viewer is required only when opening search results.
- AppImage may require FUSE 2 support on systems where it is not already available.
- The host Linux system supplies glibc and other system-level runtime components.

The application does not install system packages or require root privileges.
