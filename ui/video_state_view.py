"""Render video playback state and replay controls."""

import os
import tkinter as tk


def present_video_state(
    video_label,
    toggle_button,
    state,
    current_path,
    active_path,
    detail,
    refresh_control_text,
):
    filename = os.path.basename(current_path) if current_path else ""
    active_filename = os.path.basename(active_path) if active_path else ""
    presentations = {
        "idle": ("Chưa có video", "▶ Phát Video", "#22C55E", tk.NORMAL),
        "selected": (f"Đã chọn: {filename}", "▶ Phát Video", "#22C55E", tk.NORMAL),
        "starting": (f"Đang mở: {filename}", "⏳ Đang mở video...", "#64748B", tk.DISABLED),
        "restarting": (f"Đang phát lại video...\n{filename}", "⏳ Đang phát lại...", "#8B5CF6", tk.DISABLED),
        "playing": (f"Đang phát video\n{filename}", "⏸ Tạm dừng Video", "#F59E0B", tk.NORMAL),
        "paused": (f"Đang tạm dừng\n{filename}", "▶ Tiếp tục Video", "#22C55E", tk.NORMAL),
        "stopped": ("Video đã dừng", "▶ Phát Video", "#22C55E", tk.NORMAL),
        "ended": ("Video đã kết thúc", "▶ Phát Video", "#22C55E", tk.NORMAL),
        "error": (
            detail or f"Không thể mở video\n{filename}",
            "▶ Phát Video",
            "#22C55E",
            tk.NORMAL,
        ),
    }
    text, button_text, color, button_state = presentations[state]
    if (
        state in ("playing", "paused")
        and active_path
        and current_path != active_path
    ):
        text = f"Đang chiếu: {active_filename}\nĐã chọn: {filename}"
        button_text = "▶ Phát video đã chọn"
        color = "#22C55E"

    video_label.config(image="", text=text)
    video_label.image = None
    if state in ("playing", "paused"):
        video_label.grid_remove()
    else:
        video_label.grid()
    toggle_button.config(text=button_text, bg=color, state=button_state)
    refresh_control_text()


def set_video_button(button, text, color, state=tk.NORMAL):
    button.config(text=text, bg=color, state=state)


def set_replay_button(button, enabled):
    state = "Bật" if enabled else "Tắt"
    color = "#8B5CF6" if enabled else "#334155"
    button.config(text=f"🔁 Lặp Video: {state}", bg=color)


def show_preview_video(video_label, refresh_control_text):
    video_label.grid_remove()
    refresh_control_text()
