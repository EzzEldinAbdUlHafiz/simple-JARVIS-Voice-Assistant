"""Heads-up display.

A small always-on-top, semi-transparent customtkinter window showing a
state ring, two text lines, a confirmation panel, hotkey label and a
settings gear. Polls the event queue every 50 ms via after().

tkinter runs on the main thread only; the listening loop stays in a
background thread.
"""

import customtkinter as ctk


class HUD:
    """The always-on-top HUD window."""

    def __init__(self) -> None:
        self.root = ctk.CTk()
        self.root.attributes("-topmost", True)
        self.root.withdraw()

    def show(self) -> None:
        """Show the HUD window."""
        self.root.deiconify()

    def hide(self) -> None:
        """Hide the HUD window."""
        self.root.withdraw()

    def update_state_ring(self, state: str) -> None:
        """Update the state ring colour/animation."""
        raise NotImplementedError("State ring animation is not implemented yet.")

    def update_text(self, heard: str, doing: str) -> None:
        """Update the two text lines (what heard, what doing)."""
        raise NotImplementedError("Text line updates are not implemented yet.")

    def show_confirmation(self, question: str) -> None:
        """Show the Yes/No confirmation panel."""
        raise NotImplementedError("Confirmation panel is not implemented yet.")

    def hide_confirmation(self) -> None:
        """Hide the confirmation panel."""
        raise NotImplementedError("Confirmation panel hide is not implemented yet.")

    def poll_queue(self) -> None:
        """Poll the event queue every 50 ms."""
        self.root.after(50, self.poll_queue)

    def run(self) -> None:
        """Start the tkinter main loop."""
        self.root.mainloop()
