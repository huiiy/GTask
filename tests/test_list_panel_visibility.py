import unittest
from unittest.mock import MagicMock, patch

from tasks_tui.main import AppState, KEY_LEFT, handle_input
from tasks_tui.task_service import TaskService
from tasks_tui.ui_manager import UIManager


class ListPanelVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.service = TaskService.__new__(TaskService)
        self.service.active_list_id = 'list-1'
        self.service.dirty = False
        self.service.data = {
            'task_lists': [
                {'id': 'list-1', 'title': 'Work'},
                {'id': 'list-2', 'title': 'Personal'},
            ],
            'tasks': {
                'list-1': [
                    {'id': 'parent', 'title': 'Parent Task', 'status': 'needsAction'},
                    {'id': 'child', 'title': 'Child Task', 'parent': 'parent', 'status': 'needsAction'},
                ],
                'list-2': [
                    {'id': 'other-task', 'title': 'Buy Milk', 'status': 'needsAction'},
                ],
            },
        }
        self.state = AppState(self.service)
        self.ui = UIManager.__new__(UIManager)
        self.ui.active_panel = 'lists'
        self.ui.selected_list_idx = 0
        self.ui.selected_task_idx = 0
        self.ui.task_scroll_offset = 0
        self.ui.show_help = False
        self.ui.show_lists = True

    def press(self, key_code):
        if isinstance(key_code, str):
            key_code = ord(key_code)
        with patch('tasks_tui.main.getch', return_value=key_code):
            self.assertTrue(handle_input(None, self.state, self.ui))

    def test_toggle_from_lists_moves_focus_to_tasks_and_back_preserves_tasks_focus(self):
        self.assertTrue(self.ui.show_lists)
        self.assertEqual(self.ui.active_panel, 'lists')

        self.press('b')
        self.assertFalse(self.ui.show_lists)
        self.assertEqual(self.ui.active_panel, 'tasks')

        self.press('b')
        self.assertTrue(self.ui.show_lists)
        self.assertEqual(self.ui.active_panel, 'tasks')

    def test_hidden_lists_prevents_focusing_lists_and_supports_subtask_and_task_actions(self):
        self.press('b')
        self.assertFalse(self.ui.show_lists)
        self.assertEqual(self.ui.active_panel, 'tasks')

        # Top-level h and KEY_LEFT must not move focus to hidden lists panel
        self.press('h')
        self.assertEqual(self.ui.active_panel, 'tasks')
        self.press(KEY_LEFT)
        self.assertEqual(self.ui.active_panel, 'tasks')

        # Subtask drill-in (l) and drill-out (h) still work, extra h keeps tasks focused
        self.press('l')
        self.assertEqual(self.state.current_parent_task_id, 'parent')
        self.assertEqual([t['id'] for t in self.state.tasks], ['child'])
        self.press('h')
        self.assertIsNone(self.state.current_parent_task_id)
        self.assertEqual(self.ui.active_panel, 'tasks')
        self.press('h')
        self.assertEqual(self.ui.active_panel, 'tasks')

        # Task completion works immediately after hiding from lists panel
        self.press('c')
        self.assertTrue(self.service.dirty)
        self.assertEqual(self.service.get_task('list-1', 'parent')['status'], 'completed')
        self.assertEqual(self.service.get_task('list-1', 'child')['status'], 'completed')

        # Re-showing lists allows switching back to lists and changing active list
        self.press('b')
        self.assertTrue(self.ui.show_lists)
        self.press('h')
        self.assertEqual(self.ui.active_panel, 'lists')
        self.press('j')
        self.assertEqual(self.ui.selected_list_idx, 1)
        self.press('l')
        self.assertEqual(self.state.active_list_id, 'list-2')
        self.assertEqual(self.ui.active_panel, 'tasks')
        self.assertEqual([t['id'] for t in self.state.tasks], ['other-task'])

    def test_draw_layout_two_pane_vs_full_width_and_help_modal(self):
        self.ui.stdscr = object()
        self.ui.active_panel = 'tasks'
        lists = self.service.data['task_lists']
        tasks = self.state.tasks
        task_counts = self.state.task_counts

        def fake_getmaxyx(win):
            if win is self.ui.stdscr:
                return (24, 100)
            return getattr(win, 'dims', (24, 100))

        def fake_newwin(h, w, y, x):
            win = MagicMock()
            win.dims = (h, w)
            win.rect = (h, w, y, x)
            return win

        # 1. show_lists=True: creates both list_win and task_win
        with patch('tasks_tui.ui_manager.getmaxyx', side_effect=fake_getmaxyx), \
             patch('tasks_tui.ui_manager.newwin', side_effect=fake_newwin) as newwin_mock, \
             patch('tasks_tui.ui_manager.werase'), \
             patch('tasks_tui.ui_manager.wborder'), \
             patch('tasks_tui.ui_manager.color_pair', return_value=0), \
             patch('tasks_tui.ui_manager.mvwaddstr') as draw_mock, \
             patch('tasks_tui.ui_manager.wrefresh') as refresh_mock, \
             patch('tasks_tui.ui_manager.doupdate'):
            self.ui.draw_layout(lists, tasks, 'list-1', task_counts)

            self.assertEqual(
                [call.args for call in newwin_mock.call_args_list],
                [(24, 25, 0, 0), (24, 75, 0, 25)],
            )
            self.assertEqual(refresh_mock.call_count, 2)
            drawn_texts = [call.args[3] for call in draw_mock.call_args_list]
            self.assertIn(' Lists ', drawn_texts)
            self.assertIn(' Tasks ', drawn_texts)

        # 2. show_lists=False: full-width task_win only, active list in title, hints on bottom border
        self.ui.show_lists = False
        with patch('tasks_tui.ui_manager.getmaxyx', side_effect=fake_getmaxyx), \
             patch('tasks_tui.ui_manager.newwin', side_effect=fake_newwin) as newwin_mock, \
             patch('tasks_tui.ui_manager.werase'), \
             patch('tasks_tui.ui_manager.wborder'), \
             patch('tasks_tui.ui_manager.color_pair', return_value=0), \
             patch('tasks_tui.ui_manager.mvwaddstr') as draw_mock, \
             patch('tasks_tui.ui_manager.wrefresh') as refresh_mock, \
             patch('tasks_tui.ui_manager.doupdate'), \
             patch.object(self.ui, '_draw_list_panel') as list_panel_mock:
            self.ui.draw_layout(lists, tasks, 'list-1', task_counts)

            list_panel_mock.assert_not_called()
            self.assertEqual(
                [call.args for call in newwin_mock.call_args_list],
                [(24, 100, 0, 0)],
            )
            self.assertEqual(refresh_mock.call_count, 1)
            drawn_texts = [call.args[3] for call in draw_mock.call_args_list]
            self.assertIn(' Tasks - Work ', drawn_texts)
            self.assertTrue(any('[b] Lists: hidden' in t for t in drawn_texts))
            self.assertIn('(?) Help', drawn_texts)

        # 3. show_lists=False with parent_task preserves "Tasks in <Parent>" title
        with patch('tasks_tui.ui_manager.getmaxyx', side_effect=fake_getmaxyx), \
             patch('tasks_tui.ui_manager.newwin', side_effect=fake_newwin), \
             patch('tasks_tui.ui_manager.werase'), \
             patch('tasks_tui.ui_manager.wborder'), \
             patch('tasks_tui.ui_manager.color_pair', return_value=0), \
             patch('tasks_tui.ui_manager.mvwaddstr') as draw_mock, \
             patch('tasks_tui.ui_manager.wrefresh'), \
             patch('tasks_tui.ui_manager.doupdate'):
            self.ui.draw_layout(lists, tasks, 'list-1', task_counts, parent_task={'id': 'parent', 'title': 'Parent Task'})
            drawn_texts = [call.args[3] for call in draw_mock.call_args_list]
            self.assertIn(' Tasks in Parent Task ', drawn_texts)

        # 4. show_lists=False with empty tasks still renders bottom hints and (?) Help
        with patch('tasks_tui.ui_manager.getmaxyx', side_effect=fake_getmaxyx), \
             patch('tasks_tui.ui_manager.newwin', side_effect=fake_newwin), \
             patch('tasks_tui.ui_manager.werase'), \
             patch('tasks_tui.ui_manager.wborder'), \
             patch('tasks_tui.ui_manager.color_pair', return_value=0), \
             patch('tasks_tui.ui_manager.mvwaddstr') as draw_mock, \
             patch('tasks_tui.ui_manager.wrefresh'), \
             patch('tasks_tui.ui_manager.doupdate'):
            self.ui.draw_layout(lists, [], 'list-1', task_counts)
            drawn_texts = [call.args[3] for call in draw_mock.call_args_list]
            self.assertTrue(any('[b] Lists: hidden' in t for t in drawn_texts))
            self.assertIn('(?) Help', drawn_texts)

        # 5. show_lists=False and show_help=True draws help modal including 'b' shortcut
        self.ui.show_help = True
        with patch('tasks_tui.ui_manager.getmaxyx', side_effect=fake_getmaxyx), \
             patch('tasks_tui.ui_manager.newwin', side_effect=fake_newwin) as newwin_mock, \
             patch('tasks_tui.ui_manager.werase'), \
             patch('tasks_tui.ui_manager.wborder'), \
             patch('tasks_tui.ui_manager.color_pair', return_value=0), \
             patch('tasks_tui.ui_manager.mvwaddstr') as draw_mock, \
             patch('tasks_tui.ui_manager.wrefresh') as refresh_mock, \
             patch('tasks_tui.ui_manager.doupdate'):
            self.ui.draw_layout(lists, tasks, 'list-1', task_counts)
            self.assertEqual(len(newwin_mock.call_args_list), 2)
            self.assertEqual(refresh_mock.call_count, 2)
            drawn_texts = [call.args[3] for call in draw_mock.call_args_list]
            self.assertTrue(any('Show/Hide Lists Panel' in t and t.startswith('b') for t in drawn_texts))


if __name__ == '__main__':
    unittest.main()
