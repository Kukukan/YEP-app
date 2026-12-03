"""Keyboard-shortcut help footer."""

import tkinter as tk


class FooterPanel(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg="#0F172A")
        self.footer_label = tk.Label(
            self,
            text=(
                "← / →: Đổi bài  •  ↑ / ↓: Âm lượng ±5%  •  Space: "
                "Phát / Tạm dừng nhạc  •  S: Dừng nhạc  •  M: Tắt tiếng  •  "
                "Esc: Dừng video  •  1-6: Chọn session"
            ),
            font=("Segoe UI", 8),
            bg="#0F172A",
            fg="#64748B",
            anchor="center",
            justify="center",
        )
        self.footer_label.pack(fill="x")
        self.bind(
            "<Configure>",
            lambda event: self.footer_label.config(
                wraplength=max(400, event.width - 8)
            ),
        )
