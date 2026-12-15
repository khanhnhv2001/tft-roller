import sys

from PyQt6.QtWidgets import QApplication

from tft_roller.ui import ControlPanel


def main():
    app = QApplication(sys.argv)
    panel = ControlPanel()
    panel.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
