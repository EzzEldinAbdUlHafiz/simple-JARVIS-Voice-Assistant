"""Heads-up display for JARVIS.

A small always-on-top, semi-transparent customtkinter window showing a
state ring, two text lines, a confirmation panel, hotkey label and a
settings gear. Polls the event queue every 50 ms via after().

tkinter and customtkinter run on the main thread only. Background threads
talk to the HUD only through the event queue (``queue.put``). The HUD
exposes an outgoing answer queue (``answer_queue``) that Step 8 reads:
clicking Yes/No puts ``"yes"``/``"no"`` on it, and a hotkey press while the
confirmation panel is open puts ``"cancelled"`` on it.

The window is a normal resizable window: click the title bar to move it,
drag the bottom-right corner to resize it, and all content expands to fill
the available space.
"""

import logging
import queue
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

import config
from core.listener import MessageEvent, RecognitionEvent
from core.state_machine import (
    State,
    StateEvent,
    ConfirmEvent,
    ConfirmClearedEvent,
)
from ui.ring import animate

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Layout constants
# ---------------------------------------------------------------------------

_WINDOW_PAD = 16
_RING_SIZE = config.HUD_RING_SIZE
_MAX_LINE1_CHARS = 60   # chars after "Heard: "
_MAX_LINE2_CHARS = 140  # ~two lines
_CONFIRM_W = 320
_CONFIRM_H = 80
_BAR_MAX_HEIGHT = 52


class HUD:
    """The always-on-top HUD window.

    A normal resizable window. Content uses grid layout with weights so
    everything expands when the user resizes the window.
    """

    def __init__(self, event_queue) -> None:
        self.event_queue = event_queue
        # Outgoing answer queue: Step 8 consumes "yes"/"no"/"cancelled".
        self.answer_queue = queue.Queue()
        # Set by main.py to shut down background services on close.
        self.on_close = None
        # Set by main.py (Step 11): opens the setup/settings window.
        self.on_settings = None

        self.root = ctk.CTk()
        self._set_window_icon()

        # Canvas items created once (needed by _draw_ring).
        self._ring_oval = None
        self._ring_arc = None
        self._bar_items = []

        self._build_window()
        self._build_ui()

        # HUD state (main thread only).
        self._current_state = State.SLEEPING
        self._previous_state = State.SLEEPING
        self._heard = ""
        self._status = ""
        self._status_kind = "info"
        self._confirm_visible = False
        self._shutdown = False
        self._state_enter_time = time.monotonic()

        # Timer ids.
        self._poll_id = None
        self._anim_id = None
        self._confirm_timer_id = None

        # Start timers on the main thread.
        self._poll_id = self.root.after(config.HUD_QUEUE_POLL_MS, self._poll_queue)
        self._anim_id = self.root.after(
            config.HUD_ANIM_INTERVAL_MS, self._animate_tick
        )

        # Handle window close.
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _set_window_icon(self) -> None:
        """Show the JARVIS icon on the title bar (cosmetic, never fatal).

        The icon ships in ``assets/`` — next to the source tree, or inside
        the PyInstaller extraction folder (``sys._MEIPASS``) when frozen.
        """
        try:
            base = (
                Path(getattr(sys, "_MEIPASS", ""))
                if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parent.parent
            )
            icon = base / "assets" / "jarvis.ico"
            if icon.exists():
                self.root.iconbitmap(default=str(icon))
        except Exception:  # pragma: no cover - cosmetic only
            log.debug("Could not set the window icon", exc_info=True)

    # ------------------------------------------------------------------ #
    # Window construction
    # ------------------------------------------------------------------ #
    def _build_window(self) -> None:
        root = self.root
        root.title("JARVIS")
        # Normal resizable window — user can drag borders to resize.
        root.resizable(True, True)
        if config.HUD_BORDERLESS:
            root.overrideredirect(True)  # borderless
        root.attributes("-topmost", True)  # always on top
        root.attributes("-alpha", config.HUD_ALPHA)  # semi-transparent
        root.configure(fg_color="#1a1a1a")

        # Position: bottom-right of the primary screen.
        root.update_idletasks()
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        x = sw - config.HUD_WIDTH - 40
        y = sh - config.HUD_HEIGHT - 60
        root.geometry(
            f"{config.HUD_WIDTH}x{config.HUD_HEIGHT}+{x}+{y}"
        )

        # Grid weights so content expands when the window is resized.
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(0, weight=0)  # ring
        root.grid_rowconfigure(1, weight=0)  # heard
        root.grid_rowconfigure(2, weight=1)  # status (expands)
        root.grid_rowconfigure(3, weight=0)  # footer

    def _build_ui(self) -> None:
        root = self.root
        pad = _WINDOW_PAD

        # ------------------------------------------------------------------ #
        # Row 0: State ring (centered, fixed size).
        # ------------------------------------------------------------------ #
        ring_frame = tk.Frame(root, bg="#1a1a1a", highlightthickness=0)
        ring_frame.grid(row=0, column=0, pady=(14, 0), sticky="n")

        self._ring_canvas = tk.Canvas(
            ring_frame,
            width=_RING_SIZE,
            height=_RING_SIZE,
            highlightthickness=0,
            bg="#1a1a1a",
        )
        self._ring_canvas.pack()

        cx = _RING_SIZE / 2

        # Ring outline (sleeping / listening / error).
        self._ring_oval = self._ring_canvas.create_oval(
            cx - 30, cx - 30, cx + 30, cx + 30,
            outline=config.HUD_COLOR_SLEEPING,
            width=6,
        )

        # Rotating arc (processing). Hidden until needed.
        self._ring_arc = self._ring_canvas.create_arc(
            cx - 30, cx - 30, cx + 30, cx + 30,
            start=0, extent=0,
            outline=config.HUD_COLOR_PROCESSING,
            width=6,
            style="arc",
        )
        self._ring_canvas.itemconfigure(self._ring_arc, state="hidden")

        # Speaking bars. Hidden until needed.
        bar_w = 6
        gap = 4
        total = 7 * bar_w + 6 * gap
        start_x = cx - total / 2
        base_y = cx + 24
        for i in range(7):
            x0 = start_x + i * (bar_w + gap)
            x1 = x0 + bar_w
            item = self._ring_canvas.create_rectangle(
                x0, base_y, x1, base_y,
                outline="", fill=config.HUD_COLOR_SPEAKING,
            )
            self._ring_canvas.itemconfigure(item, state="hidden")
            self._bar_items.append((item, x0, x1))

        # ------------------------------------------------------------------ #
        # Row 1: Heard line (dim).
        # ------------------------------------------------------------------ #
        self._lbl_heard = ctk.CTkLabel(
            root,
            text="Heard: ",
            text_color=config.HUD_COLOR_TEXT_DIM,
            anchor="w",
            fg_color="transparent",
        )
        self._lbl_heard.grid(row=1, column=0, padx=pad, pady=(10, 0), sticky="ew")

        # ------------------------------------------------------------------ #
        # Row 2: Status line (bright, expands).
        # ------------------------------------------------------------------ #
        self._lbl_status = ctk.CTkLabel(
            root,
            text="",
            text_color=config.HUD_COLOR_TEXT_BRIGHT,
            anchor="w",
            fg_color="transparent",
            justify="left",
        )
        self._lbl_status.grid(row=2, column=0, padx=pad, pady=(2, 10), sticky="ew")

        # ------------------------------------------------------------------ #
        # Confirmation panel (hidden by default). Overlays content via place().
        # Internal widgets use grid with sticky="nsew" so they expand when
        # the panel is resized.
        # ------------------------------------------------------------------ #
        self._confirm_panel = ctk.CTkFrame(
            root,
            fg_color="#3a3a3a",
            corner_radius=8,
            border_width=2,
            border_color="#555555",
        )
        self._confirm_panel.grid_columnconfigure(0, weight=1)
        self._confirm_panel.grid_rowconfigure(0, weight=1)

        self._confirm_question = ctk.CTkLabel(
            self._confirm_panel,
            text="",
            text_color=config.HUD_COLOR_TEXT_BRIGHT,
            anchor="w",
            fg_color="transparent",
        )
        self._confirm_question.grid(row=0, column=0, padx=10, pady=(10, 2), sticky="nsew")

        btns = ctk.CTkFrame(self._confirm_panel, fg_color="transparent")
        btns.grid(row=1, column=0, padx=10, pady=(0, 8), sticky="ew")
        btns.grid_columnconfigure(0, weight=1)

        self._btn_yes = ctk.CTkButton(
            btns, text="Yes", width=60, command=self._on_confirm_yes
        )
        self._btn_yes.pack(side="left", padx=5)
        self._btn_no = ctk.CTkButton(
            btns, text="No", width=60, command=self._on_confirm_no
        )
        self._btn_no.pack(side="left", padx=5)

        self._confirm_panel.grid_forget()

        # ------------------------------------------------------------------ #
        # Row 3: Footer (hotkey + gear).
        # ------------------------------------------------------------------ #
        footer_frame = tk.Frame(root, bg="#1a1a1a", highlightthickness=0)
        footer_frame.grid(row=3, column=0, padx=pad, pady=(0, 14), sticky="ew")
        footer_frame.grid_columnconfigure(0, weight=1)

        self._lbl_footer = ctk.CTkLabel(
            footer_frame,
            text=f"Hotkey: {config.DEFAULT_HOTKEY}",
            text_color=config.HUD_COLOR_FOOTER,
            anchor="w",
            fg_color="transparent",
        )
        self._lbl_footer.grid(row=0, column=0, sticky="w")

        self._btn_gear = ctk.CTkButton(
            footer_frame, text="⚙", width=24, command=self._on_gear,
        )
        self._btn_gear.grid(row=0, column=1, sticky="e")

    # ------------------------------------------------------------------ #
    # Ring drawing
    # ------------------------------------------------------------------ #
    def _draw_ring(self, params: dict) -> None:
        mode = params.get("mode", "ring")
        color = params.get("color", config.HUD_COLOR_SLEEPING)
        width = params.get("width", 6)
        cx = _RING_SIZE / 2

        # Hide everything by default.
        self._ring_canvas.itemconfigure(self._ring_oval, state="hidden")
        self._ring_canvas.itemconfigure(self._ring_arc, state="hidden")
        for item, _x0, _x1 in self._bar_items:
            self._ring_canvas.itemconfigure(item, state="hidden")

        if mode == "arc":
            r = params.get("radius", 30)
            self._ring_canvas.itemconfigure(
                self._ring_arc,
                state="normal",
                outline=color,
                width=width,
                start=params.get("start", 0),
                extent=params.get("extent", 0),
            )
            self._ring_canvas.coords(
                self._ring_arc,
                cx - r, cx - r, cx + r, cx + r,
            )
        elif mode == "bars":
            heights = params.get("heights", [])
            base_y = cx + 24
            for i, (item, x0, x1) in enumerate(self._bar_items):
                if i < len(heights):
                    h = heights[i] * _BAR_MAX_HEIGHT
                    self._ring_canvas.itemconfigure(item, state="normal")
                    self._ring_canvas.coords(item, x0, base_y - h, x1, base_y)
        else:  # "ring" (sleeping / listening / error)
            r = params.get("radius", 30)
            self._ring_canvas.itemconfigure(
                self._ring_oval,
                state="normal",
                outline=color,
                width=width,
            )
            self._ring_canvas.coords(
                self._ring_oval,
                cx - r, cx - r, cx + r, cx + r,
            )

    # ------------------------------------------------------------------ #
    # Text
    # ------------------------------------------------------------------ #
    def _update_text(self) -> None:
        self._lbl_heard.configure(text=self._format_heard())
        self._lbl_status.configure(text=self._format_status())

    def _format_heard(self) -> str:
        text = self._heard
        if len(text) > _MAX_LINE1_CHARS:
            text = text[: _MAX_LINE1_CHARS - 1] + "…"
        return f"Heard: {text}"

    def _format_status(self) -> str:
        text = self._status
        if len(text) > _MAX_LINE2_CHARS:
            text = text[: _MAX_LINE2_CHARS - 1] + "…"
        return text

    # ------------------------------------------------------------------ #
    # Confirmation panel
    # ------------------------------------------------------------------ #
    def _show_confirmation(self, question: str, timeout: float) -> None:
        self._confirm_question.configure(text=question)
        # Auto-size panel to fit the question text so nothing is cut off.
        estimated_w = min(max(320, len(question) * 8 + 40), 800)
        estimated_h = min(max(80, len(question) // 40 * 30 + 80), 300)
        self._confirm_panel.configure(width=estimated_w, height=estimated_h)
        self._confirm_panel.place(
            x=_WINDOW_PAD, y=60,
        )
        self._confirm_visible = True
        print(f"[HUD] Confirm panel shown: {question!r} (timeout={timeout}s)")
        if self._confirm_timer_id is not None:
            self.root.after_cancel(self._confirm_timer_id)
        self._confirm_timer_id = self.root.after(int(timeout * 1000), self._confirm_timeout)

    def _hide_confirmation(self) -> None:
        if self._confirm_timer_id is not None:
            self.root.after_cancel(self._confirm_timer_id)
            self._confirm_timer_id = None
        self._confirm_panel.place_forget()
        self._confirm_visible = False
        print("[HUD] Confirm panel hidden")

    def _confirm_timeout(self) -> None:
        self._confirm_timer_id = None
        self._hide_confirmation()
        print("[HUD] Confirm panel auto-cleared (timeout)")

    def _on_confirm_yes(self) -> None:
        self._hide_confirmation()
        self.answer_queue.put("yes")

    def _on_confirm_no(self) -> None:
        self._hide_confirmation()
        self.answer_queue.put("no")

    # ------------------------------------------------------------------ #
    # Footer gear
    # ------------------------------------------------------------------ #
    def _on_gear(self) -> None:
        if self.on_settings is not None:
            try:
                self.on_settings()
            except Exception:
                log.exception("Settings handler failed")
        else:
            messagebox.showinfo("Settings", "Settings are not available.")

    def set_hotkey_label(self, hotkey: str) -> None:
        """Update the footer hotkey label (main thread only)."""
        self._lbl_footer.configure(text=f"Hotkey: {hotkey}")

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def show(self) -> None:
        """Show the HUD window (call from main thread)."""
        self.root.deiconify()

    def hide(self) -> None:
        """Hide the HUD window."""
        self.root.withdraw()

    def run(self) -> None:
        """Start the tkinter main loop."""
        self.root.mainloop()

    def _on_close(self) -> None:
        """Window close: signal shutdown and run the close handler."""
        self._shutdown = True
        if self.on_close is not None:
            try:
                self.on_close()
            except Exception as exc:
                log.warning("Close handler raised: %s", exc)
        self.root.destroy()

    # ------------------------------------------------------------------ #
    # Timers (main thread via after)
    # ------------------------------------------------------------------ #
    def _poll_queue(self) -> None:
        """Drain the event queue every 50 ms. Never crashes on a bad event."""
        try:
            while not self.event_queue.empty():
                try:
                    event = self.event_queue.get_nowait()
                except queue.Empty:
                    break
                self._handle_event(event)
        except Exception as exc:  # one bad event must not kill the poll loop
            log.exception("HUD queue poll failed: %s", exc)
        finally:
            if not self._shutdown:
                self._poll_id = self.root.after(
                    config.HUD_QUEUE_POLL_MS, self._poll_queue
                )

    def _animate_tick(self) -> None:
        """Redraw the ring every 33 ms."""
        try:
            if not self._shutdown:
                elapsed = time.monotonic() - self._state_enter_time
                params = animate(self._current_state, elapsed)
                self._draw_ring(params)
        except Exception as exc:
            log.exception("HUD animation tick failed: %s", exc)
        finally:
            if not self._shutdown:
                self._anim_id = self.root.after(
                    config.HUD_ANIM_INTERVAL_MS, self._animate_tick
                )

    # ------------------------------------------------------------------ #
    # Event handling
    # ------------------------------------------------------------------ #
    def _handle_event(self, event) -> None:
        try:
            if isinstance(event, StateEvent):
                self._handle_state_event(event)
            elif isinstance(event, RecognitionEvent):
                self._handle_recognition(event)
            elif isinstance(event, MessageEvent):
                self._handle_message(event)
            elif isinstance(event, ConfirmEvent):
                self._show_confirmation(event.question, event.timeout)
            elif isinstance(event, ConfirmClearedEvent):
                self._hide_confirmation()
            else:
                log.warning("HUD: unknown event type %r", type(event).__name__)
        except Exception as exc:
            log.exception("HUD: failed to handle event %r: %s", event, exc)

    def _handle_state_event(self, event: StateEvent) -> None:
        self._previous_state = self._current_state
        self._current_state = event.state
        self._state_enter_time = time.monotonic()
        print(
            f"[HUD] State: {self._previous_state.name} -> {event.state.name} ({event.message})",
            flush=True,
        )

        # Entering SLEEPING from any state hides the confirmation panel
        # and marks it cancelled.
        if event.state == State.SLEEPING and self._confirm_visible:
            self._hide_confirmation()
            self.answer_queue.put("cancelled")
            print("[HUD] Confirm panel cancelled (sleeping)", flush=True)

    def _handle_recognition(self, event: RecognitionEvent) -> None:
        if event.kind.value == "speech":
            self._heard = event.text or ""
            self._update_text()
            print(f"[HUD] Heard: {self._heard[:60]}{'…' if len(self._heard) > 60 else ''}")

    def _handle_message(self, event: MessageEvent) -> None:
        text = event.text or ""
        if event.slot == "heard":
            self._heard = text
        else:
            self._status = text
            self._status_kind = event.kind or "info"
            self._lbl_status.configure(
                text_color=(
                    config.HUD_COLOR_ERROR
                    if self._status_kind == "error"
                    else config.HUD_COLOR_TEXT_BRIGHT
                )
            )
        self._update_text()
        print(f"[HUD] Status: {self._status[:60]}{'…' if len(self._status) > 60 else ''}")
