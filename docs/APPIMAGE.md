# AppImage packaging notes

## What is bundled

- A standalone Python runtime supplied by the `appimage` packaging tool.
- The application package and its Python standard-library dependencies.
- PySide6 6.10.2 and the Qt runtime components resolved through its Python wheels.

## What remains external

- Rclip's own AppImage, selected by the user in the Control Centre.
- The user's photo collection.
- Optional external image viewers such as Gwenview or gThumb.
- The host Linux kernel and glibc. AppImage does not make an application independent of the host C library.

## Build and verification

Run `./build-appimage.sh` on x86_64 Linux. The script creates a local `.venv`, installs the project and
packaging tool, checks the detected build configuration, and builds the AppImage into `dist/`.

After building, test the AppImage on the build machine and on each target machine. Verify first launch,
Rclip discovery, version detection, a real search, progress/cancellation, viewer discovery, and opening
multiple selected images. Do not treat a successful package build as proof of runtime compatibility.

For broader compatibility, build on the oldest supported Linux baseline rather than the newest one.
