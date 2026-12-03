"""Header and session selection controls."""

import tkinter as tk


class TopPanel(tk.Frame):
    def __init__(self, parent, sessions, on_session_select):
        super().__init__(parent, bg="#0F172A")
        self.grid_columnconfigure(0, weight=1)

        header = tk.Frame(self, bg="#0F172A")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 4))
        header.grid_columnconfigure(0, weight=1)
        tk.Label(
            header,
            text="🎉  YEAR END PARTY",
            font=("Segoe UI", 20, "bold"),
            bg="#0F172A",
            fg="white",
        ).grid(row=0, column=0, sticky="w")
        self.status_label = tk.Label(
            header,
            text="● Sẵn sàng",
            font=("Segoe UI", 10, "bold"),
            bg="#0F172A",
            fg="#22C55E",
            anchor="e",
        )
        self.status_label.grid(row=0, column=1, sticky="e", padx=(12, 0))

        session_frame = tk.Frame(self, bg="#0F172A")
        session_frame.grid(row=1, column=0, sticky="ew", padx=16, pady=4)
        for column in range(3):
            session_frame.grid_columnconfigure(
                column,
                weight=1,
                uniform="session",
            )
        self.session_buttons = {}
        keys = list(sessions)
        for row in range(2):
            for column in range(3):
                key = keys[row * 3 + column]
                info = sessions[key]
                button = tk.Button(
                    session_frame,
                    text=info["name"],
                    font=("Segoe UI", 10, "bold"),
                    bg="#1E293B",
                    fg="white",
                    activebackground=info["color"],
                    relief="flat",
                    cursor="hand2",
                    height=2,
                    command=lambda session_key=key: on_session_select(session_key),
                )
                button.grid(
                    row=row,
                    column=column,
                    sticky="nsew",
                    padx=4,
                    pady=3,
                )
                self.session_buttons[key] = button
