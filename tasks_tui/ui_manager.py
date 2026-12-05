# ui_manager.py - The View Layer
# Handles all screen drawing, window splitting, and curses-specific logic.
# It receives data from the main application logic and draws it.
# It should not contain any Google Tasks API interaction logic.

from unicurses import *
from .task_dates import date_section, due_date
import time
import threading

class UIManager:
    """
    Manages the curses screen layout and drawing.
    """
    show_lists = True

    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.setup_colors()
        self.active_panel = "lists" # 'lists' or 'tasks'
        self.selected_list_idx = 0
        self.selected_task_idx = 0
        self.task_scroll_offset = 0
        self.syncing = False
        self.animation_thread = None
        self.show_help = False
        self.show_lists = True
        self.animation_frame = ""

    def setup_colors(self):
        """Initializes color pairs for the TUI."""
        # Use simple color pairs suitable for a terminal
        start_color()
        init_pair(1, COLOR_BLACK, COLOR_WHITE)  # Highlight
        init_pair(2, COLOR_GREEN, COLOR_BLACK)  # Completed
        init_pair(3, COLOR_CYAN, COLOR_BLACK)   # Header
        init_pair(4, COLOR_YELLOW, COLOR_BLACK) # Active List
        init_pair(5, COLOR_BLUE, COLOR_BLACK)   # Selected

    def _draw_border(self, win, title):
        """Draws a simple box border and title."""
        wborder(win)
        max_y, max_x = getmaxyx(win)
        if max_x > 4:
            title_str = f" {title} "[:max_x - 4]
            mvwaddstr(win, 0, 2, title_str, color_pair(3) | A_BOLD)

    def draw_layout(self, lists, tasks, active_list_id, task_counts, parent_task=None, parent_ids=None, children_counts=None, show_completed=False):
        h, w = getmaxyx(self.stdscr)
        active_list_title = next(
            (item.get("title", "Untitled List") for item in lists if item.get("id") == active_list_id),
            None,
        )

        if self.show_lists:
            # 1. Calculate window sizes
            list_width = max(25, w // 4) # Lists take up at least 25 chars or 1/4th of the screen
            task_width = w - list_width

            # 2. Create window objects
            # Lists Window (Left Panel)
            list_win = newwin(h, list_width, 0, 0)
            # Tasks Window (Right Panel)
            task_win = newwin(h, task_width, 0, list_width)

            # 3. Draw content inside the windows
            self._draw_list_panel(list_win, lists, active_list_id, task_counts)
            self._draw_task_panel(task_win, tasks, parent_task, parent_ids, children_counts, show_completed, active_list_title=active_list_title)

            # 4. Refresh all windows
            wrefresh(list_win)
            wrefresh(task_win)
        else:
            task_win = newwin(h, w, 0, 0)
            self._draw_task_panel(task_win, tasks, parent_task, parent_ids, children_counts, show_completed, active_list_title=active_list_title)
            wrefresh(task_win)

        if self.show_help:
            self._draw_help_panel()

        doupdate()

    def _draw_help_panel(self):
        """Draws a help panel with controls."""
        h, w = getmaxyx(self.stdscr)
        help_h = 16
        help_w = 60
        help_y = max(0, (h - help_h) // 2)
        help_x = max(0, (w - help_w) // 2)

        help_win = newwin(help_h, help_w, help_y, help_x)
        werase(help_win)
        self._draw_border(help_win, "Help (?)")

        controls = [
            ("q", "Quit and Sync"),
            ("w", "Write and Sync"),
            ("h/j/k/l", "Select List/Task/Subtask"),
            ("c", "Complete Toggle"),
            ("v", "Show/Hide Completed Tasks"),
            ("b", "Show/Hide Lists Panel"),
            ("r", "Rename Task/List"),
            ("a", "Add Due Date"),
            ("i", "Insert Note"),
            ("d", "Delete Task/List"),
            ("p", "Paste Task/List"),
            ("o", "Open Task"),
            ("?", "Help Toggle"),
        ]

        for i, (key, desc) in enumerate(controls):
            mvwaddstr(help_win, i + 1, 2, f"{key:<20} {desc}")

        wrefresh(help_win)

    def _draw_list_panel(self, win, lists, active_list_id, task_counts):
        """Draws the Task List titles."""
        werase(win)
        self._draw_border(win, "Lists")
        max_y, max_x = getmaxyx(win)

        for idx, list_item in enumerate(lists):
            list_title = list_item.get("title", "Untitled List")
            list_id = list_item.get("id")
            task_count = task_counts.get(list_id, 0)
            display_title = f"{list_title} ({task_count})"

            is_active = list_item["id"] == active_list_id
            is_selected = self.active_panel == 'lists' and idx == self.selected_list_idx
            y_pos = idx + 1 # Start drawing content on line 1

            if y_pos >= max_y - 1:
                break # Avoid drawing off the screen

            attr = A_NORMAL
            if is_active:
                attr |= color_pair(4) # Yellow for the currently loaded list
            if is_selected:
                attr |= color_pair(5)

            mvwaddstr(win, y_pos, 1, f"{display_title:<{max_x-2}}", attr)

        if max_x > 11:
            mvwaddstr(win, max_y - 1, max_x - 10, "(?) Help", A_DIM)


    def _draw_task_panel(self, win, tasks, parent_task=None, parent_ids=None, children_counts=None, show_completed=False, active_list_title=None):
        """Draws the individual Tasks."""
        werase(win)
        if parent_task:
            title = f"Tasks in {parent_task['title']}"
        elif not self.show_lists and active_list_title:
            title = f"Tasks - {active_list_title}"
        else:
            title = "Tasks"
        self._draw_border(win, title)
        max_y, max_x = getmaxyx(win)
        lists_hint = "shown" if self.show_lists else "hidden"
        visibility_hint = f"[v] Completed: {'shown' if show_completed else 'hidden'} | [b] Lists: {lists_hint}"
        if not self.show_lists and max_x > 13:
            mvwaddstr(win, max_y - 1, 2, visibility_hint[:max(0, max_x - 13)], A_DIM)
            mvwaddstr(win, max_y - 1, max_x - 10, "(?) Help", A_DIM)
        else:
            mvwaddstr(win, max_y - 1, 2, visibility_hint[:max(0, max_x - 4)], A_DIM)

        if parent_ids is None:
            parent_ids = set()
        
        if children_counts is None:
            children_counts = {}

        if not tasks:
            self.task_scroll_offset = 0
            attr = color_pair(5) if self.active_panel == 'tasks' else A_DIM
            message = "No tasks in this list." if show_completed else "No incomplete tasks. Press v to show completed."
            mvwaddstr(win, 1, 2, message[:max(0, max_x - 4)], attr)
            return

        # Headings are display rows, never selectable tasks.
        rows = []
        task_rows = []
        section = None
        for idx, task in enumerate(tasks):
            label = date_section(task)
            if label != section:
                rows.append((None, label))
                section = label
            task_rows.append(len(rows))
            rows.append((idx, label))

        self.selected_task_idx = min(max(0, self.selected_task_idx), len(tasks) - 1)
        height = max(1, max_y - 3)
        selected_row = task_rows[self.selected_task_idx]
        offset = min(self.task_scroll_offset, max(0, len(rows) - height))
        if selected_row < offset:
            offset = selected_row
        elif selected_row >= offset + height:
            offset = selected_row - height + 1
        # Keep the selected task's heading visible when space allows.
        if height > 1 and offset == selected_row and offset > 0 and rows[offset - 1][0] is None:
            offset -= 1
        self.task_scroll_offset = offset

        for y_pos, (idx, label) in enumerate(rows[offset:offset + height], start=1):
            if idx is None:
                mvwaddstr(win, y_pos, 2, label[:max_x - 4], color_pair(3) | A_BOLD)
                continue
            task = tasks[idx]
            task_title = task.get("title", "Untitled Task")
            status = task.get("status", "needsAction")
            is_selected = self.active_panel == 'tasks' and idx == self.selected_task_idx
            attr = A_NORMAL
            symbol = "[ ]"

            if status == "completed":
                attr = color_pair(2)
                symbol = "[X]"

            if is_selected:
                attr = color_pair(5)

            # Pad the title to ensure highlight fills the line
            due_date_str = ""
            due = due_date(task)
            if label == "Overdue" and due:
                due_date_str = f" (Due: {due:%Y-%m-%d})"
            elif task.get("due") and due is None:
                due_date_str = " (Invalid Date)"

            note_indicator = "*" if "notes" in task and task["notes"] else " "
            children_count = children_counts.get(task['id'], 0)
            has_children_indicator = f" ({children_count})" if children_count > 0 else ""

            display_line = f"{symbol} {note_indicator}{task_title}{due_date_str}{has_children_indicator}"
            # Truncate if too long, ensuring space for selection highlight
            mvwaddstr(win, y_pos, 1, display_line[:max_x - 2], attr)

    def update_task_selection(self, tasks, direction):
        """Moves the task selection cursor (up/down)."""
        if self.active_panel != 'tasks' or not tasks:
            return

        max_idx = len(tasks) - 1
        new_idx = self.selected_task_idx + direction

        if new_idx < 0:
            self.selected_task_idx = 0
        elif new_idx > max_idx:
            self.selected_task_idx = max_idx
        else:
            self.selected_task_idx = new_idx

    def update_list_selection(self, lists, direction):
        """Moves the list selection cursor (up/down)."""
        if self.active_panel != 'lists' or not lists:
            return

        max_idx = len(lists) - 1
        new_idx = self.selected_list_idx + direction

        if new_idx < 0:
            self.selected_list_idx = 0
        elif new_idx > max_idx:
            self.selected_list_idx = max_idx
        else:
            self.selected_list_idx = new_idx

    def toggle_panel(self):
        """Switches between the list panel and the task panel."""
        if not self.show_lists:
            self.active_panel = 'tasks'
            return
        self.active_panel = 'tasks' if self.active_panel == 'lists' else 'lists'

    def toggle_lists_panel(self):
        """Toggles visibility of the task lists panel."""
        self.show_lists = not self.show_lists
        if not self.show_lists:
            self.active_panel = 'tasks'

    def toggle_help(self):
        """Toggles the help display."""
        self.show_help = not self.show_help

    def get_user_input(self, prompt="Input: "):
        """
        Gets a text string from the user at the bottom of the screen.
        This is a common helper function needed in curses applications.
        """
        h, w = getmaxyx(self.stdscr)
        input_win = newwin(1, w, h - 1, 0)
        wmove(input_win, 0, 0)
        waddstr(input_win, prompt, color_pair(0))
        wrefresh(input_win)

        input_string = ""
        try:
            keypad(input_win, True)
            echo()
            input_string = wgetstr(input_win)
            noecho()
        finally:
            werase(input_win)
            wrefresh(input_win)
            delwin(input_win)

        if isinstance(input_string, bytes):
            return input_string.decode('utf-8')
        return input_string

    def show_temporary_message(self, message):
        h, w = getmaxyx(self.stdscr)
        mvwaddstr(self.stdscr, h - 2, 1, message, A_REVERSE)
        refresh()
        time.sleep(1)
        # Clear the line
        mvwaddstr(self.stdscr, h - 2, 1, " " * (len(message) + 1))
        refresh()

    def _sync_animation(self):
        """The actual animation loop to be run in a thread."""
        braille_patterns = ["⣷", "⣯", "⣟", "⡿", "⢿", "⣻", "⣽", "⣾"]
        i = 0
        h, w = getmaxyx(self.stdscr)
        while self.syncing:
            animation_frame = f" {braille_patterns[i % len(braille_patterns)]} Syncing"
            mvwaddstr(self.stdscr, h - 2, 1, animation_frame, A_NORMAL)
            refresh()
            time.sleep(0.1)
            i += 1

    def start_sync_animation(self):
        """Starts the sync animation in a separate thread."""
        if not self.syncing:
            self.syncing = True
            nodelay(self.stdscr, True)
            self.animation_thread = threading.Thread(target=self._sync_animation)
            self.animation_thread.start()

    def stop_sync_animation(self):
        """Stops the sync animation."""
        if self.syncing:
            self.syncing = False
            self.animation_thread.join()
            nodelay(self.stdscr, False)
            h, w = getmaxyx(self.stdscr)
            mvwaddstr(self.stdscr, h - 2, 1, " " * (w - 2)) # Clear the line
            refresh()
