"""Render session playlists and map visible rows to library track indices."""

import os
import tkinter as tk
from typing import Dict, List, Optional, Tuple

from domain import Session, session_duration_seconds


class MusicPlaylistView:
    def __init__(self, session_title, session_buttons, track_listbox, sessions):
        self.session_title = session_title
        self.session_buttons = session_buttons
        self.track_listbox = track_listbox
        self.sessions = sessions
        self.visible_track_indices: List[int] = []
        self.is_updating = False
        self._presented_rows: Tuple[str, ...] = ()

    def update(
        self,
        session_key: str,
        files_by_session: Dict[str, List[Optional[str]]],
        durations_by_session: Dict[str, List[Optional[float]]],
        current_track_index: int,
    ) -> int:
        session = self.sessions[session_key]
        files = files_by_session[session_key]
        durations = durations_by_session[session_key]
        self.visible_track_indices = list(range(len(files)))
        if current_track_index not in self.visible_track_indices:
            current_track_index = (
                self.visible_track_indices[0]
                if self.visible_track_indices
                else 0
            )

        total_duration = session_duration_seconds(durations)
        self.session_title.config(
            text=f"{session['name']}  •  {total_duration / 60:.1f} / 15-30 phút"
        )
        for key, button in self.session_buttons.items():
            if key == session_key:
                button.config(bg=session["color"], fg="white")
            else:
                button.config(bg="#1E293B", fg="#CBD5E1")

        rows = tuple(
            self._format_track_row(
                session_key,
                track_index,
                files,
                durations[track_index],
            )
            for track_index in self.visible_track_indices
        )
        if rows != self._presented_rows:
            self.is_updating = True
            try:
                self.track_listbox.delete(0, tk.END)
                for row in rows:
                    self.track_listbox.insert(tk.END, row)
                self._presented_rows = rows
            finally:
                self.is_updating = False

        if self.visible_track_indices:
            self.select_track(current_track_index)
        return current_track_index

    def get_track_title(
        self,
        session_key: str,
        track_index: int,
        files_by_session: Dict[str, List[Optional[str]]],
    ) -> str:
        files = files_by_session.get(session_key, [])
        path = files[track_index] if track_index < len(files) else None
        return self._title_for_path(path)

    @staticmethod
    def _title_for_path(path: Optional[str]) -> str:
        if not path:
            return "Chưa có nhạc"
        filename = os.path.splitext(os.path.basename(path))[0]
        prefix, separator, title = filename.partition("_")
        if separator and prefix.isdigit():
            for marker in ("manual_", "auto_", "relaxed_"):
                if title.startswith(marker):
                    return title[len(marker):]
            return title
        return filename

    def select_track(self, track_index: int) -> None:
        display_index = self.visible_track_indices.index(track_index)
        if self.track_listbox.curselection() == (display_index,):
            return
        self.is_updating = True
        try:
            self.track_listbox.select_clear(0, tk.END)
            self.track_listbox.select_set(display_index)
            self.track_listbox.activate(display_index)
        finally:
            self.is_updating = False

    def move_selection(
        self,
        current_track_index: int,
        offset: int,
    ) -> Optional[int]:
        if not self.visible_track_indices:
            return None
        try:
            current_position = self.visible_track_indices.index(current_track_index)
        except ValueError:
            current_position = 0
        next_position = (current_position + offset) % len(self.visible_track_indices)
        next_track_index = self.visible_track_indices[next_position]
        self.select_track(next_track_index)
        return next_track_index

    def selected_track_index(self) -> Optional[int]:
        selection = self.track_listbox.curselection()
        if not selection:
            return None
        display_index = selection[0]
        if display_index >= len(self.visible_track_indices):
            return None
        return self.visible_track_indices[display_index]

    def _format_track_row(
        self,
        session_key: str,
        track_index: int,
        files: List[Optional[str]],
        duration: Optional[float],
    ) -> str:
        title = self._title_for_path(files[track_index])
        duration_text = f"{duration / 60:.1f} phút" if duration is not None else ""
        return f"{track_index + 1}. {title}  ({duration_text})"
