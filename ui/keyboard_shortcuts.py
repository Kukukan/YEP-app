"""Bind application keyboard shortcuts to their UI actions."""


def bind_keyboard_shortcuts(root, controls, shortcuts):
    def run_shortcut(action):
        action()
        return "break"

    def on_space_key(event):
        return run_shortcut(shortcuts["<space>"])

    for key, action in shortcuts.items():
        handler = (
            on_space_key
            if key == "<space>"
            else lambda event, callback=action: run_shortcut(callback)
        )
        root.bind(key, handler)

    for widget in _iter_widgets(root):
        widget.bind("<space>", on_space_key)

    arrow_actions = {
        "<Up>": shortcuts["<Up>"],
        "<Down>": shortcuts["<Down>"],
        "<Left>": shortcuts["<Left>"],
        "<Right>": shortcuts["<Right>"],
    }
    for widget in controls:
        for key, action in arrow_actions.items():
            widget.bind(
                key,
                lambda event, callback=action: run_shortcut(callback),
            )


def _iter_widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from _iter_widgets(child)
