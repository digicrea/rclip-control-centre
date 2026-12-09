# Rclip Control Centre

A graphical front end for the Rclip image-search application.

Rclip Control Centre provides a graphical way to configure and run Rclip searches, review results and open selected images in an external image viewer. It does not modify Rclip or the images it searches.

## Features

- Locate and configure an existing Rclip installation.
- Detect the installed Rclip version and supported capabilities.
- Select the folder to search.
- Enter search queries and run searches with progress reporting and cancellation.
- Review search results, including score, filename and path.
- Detect installed image viewers.
- Search for and select an image viewer.
- Set a persistent default viewer.
- Open selected search results or automatically open results after a search.

## AppImage

A self-contained x86_64 Linux AppImage is available.

The AppImage bundles its own Python runtime and PySide6. Python and PySide6 do not need to be installed separately on the target computer.

Rclip itself and the external image viewer remain separate applications and must be installed independently.

Make the AppImage executable and launch it:

    chmod +x rclip-control-centre-x86_64.AppImage
    ./rclip-control-centre-x86_64.AppImage

## Build from source

Requirements:
- Linux x86_64
- Python 3.14
- Internet connection for the initial build

Build the AppImage with:

    ./build-appimage.sh

The resulting AppImage is placed in `dist/`.

The original source-based launcher is also available:

    ./run.sh

## Tests

Run the test suite with:

    python3 -m unittest discover -s tests -v

See `docs/DEPENDENCIES.md` for dependency information.

## Project status

Version 0.3.0 – Stage 3.

The graphical search workflow and external image-viewer integration are implemented. The AppImage packaging has been completed and tested on two x86_64 Linux computers.

Planned for a future stage:
- Rclip interactive mode.
- An internal thumbnail window.

## Compatibility

The AppImage targets x86_64 Intel/AMD Linux systems. AppImages do not bundle the host system's glibc, so compatibility with every Linux distribution cannot be guaranteed.

## Screenshot

![Rclip Control Centre](screenshots/Screenshot_20261209_163424.png)

## Licence

Released under the MIT License. See [LICENSE](LICENSE) for details.
