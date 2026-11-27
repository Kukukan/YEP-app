"""Application entry point."""

import sys
import tkinter as tk

from ui.main_window import MainWindow


def main() -> None:
    if len(sys.argv) > 1:
        from tests.runtime_smoke import run

        run(sys.argv[1:])
        return

    root = tk.Tk()
    MainWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
