"""Entry point: python3 -m rclip_control [--config-dir DIR]"""
from __future__ import annotations

import argparse
import sys

from . import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rclip-control", description="Rclip Control Centre")
    parser.add_argument("--config-dir", help="use this settings folder instead of ~/.config/rclip-control")
    parser.add_argument("--version", action="version", version=f"Rclip Control Centre {__version__}")
    args, qt_args = parser.parse_known_args(argv)

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("PySide6 is required. On Kubuntu: sudo apt install python3-pyside6.qtwidgets", file=sys.stderr)
        return 1

    from .core.config import Config
    from .gui.main_window import MainWindow

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("Rclip Control Centre")
    app.setDesktopFileName("rclip-control")
    config = Config(args.config_dir)
    config.load()
    window = MainWindow(config)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
