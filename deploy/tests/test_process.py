import importlib.util
import json
from pathlib import Path
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('deploy_process', Path(__file__).parents[1] / 'process.py')
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)


class ProcessTests(unittest.TestCase):
    def test_identity_handles_spaces_and_parentheses(self):
        fields = ['S'] + ['0'] * 18 + ['12345']
        with patch.object(Path, 'read_text', side_effect=['99 (a tricky ) name) ' + ' '.join(fields), 'boot-1\n']):
            self.assertEqual(manager.identity(99), 'boot-1:12345')

    def test_zombie_is_not_running(self):
        with patch.object(Path, 'read_text', return_value='99 (python) Z ' + '0 ' * 19):
            self.assertIsNone(manager.identity(99))

    def test_missing_process_is_not_running(self):
        with patch.object(Path, 'read_text', side_effect=FileNotFoundError):
            self.assertIsNone(manager.identity(99))

    def test_reused_pid_is_never_signalled(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'process.json'
            state.write_text('{}')
            with patch.object(manager, 'identity', return_value='new-boot:12'), patch.object(manager.os, 'kill') as kill:
                self.assertEqual(manager.stop(state, {'pid': 99, 'starttime': 'old-boot:12'}), 0)
                kill.assert_not_called()
            self.assertFalse(state.exists())

    def test_graceful_stop_removes_state(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'process.json'
            state.write_text('{}')
            with patch.object(manager, 'identity', side_effect=['boot:12', None]), patch.object(manager.os, 'kill') as kill:
                self.assertEqual(manager.stop(state, {'pid': 99, 'starttime': 'boot:12'}), 0)
                kill.assert_called_once_with(99, signal.SIGTERM)
            self.assertFalse(state.exists())

    def test_timeout_retains_record_without_sigkill(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'process.json'
            state.write_text('{}')
            with patch.object(manager, 'identity', return_value='boot:12'), patch.object(manager.os, 'kill') as kill:
                self.assertEqual(manager.stop(state, {'pid': 99, 'starttime': 'boot:12'}, timeout=0), 1)
                kill.assert_called_once_with(99, signal.SIGTERM)
            self.assertTrue(state.exists())

    def test_start_arguments_and_detachment(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            args = ['process.py', 'start', '--state', str(root / 'pid.json'), '--release', str(root), '--log', str(root / 'app.log'), '--', '/python', '-m', 'uvicorn', 'serve:app']
            with patch.object(sys, 'argv', args), patch.object(manager, 'identity', return_value='boot:12'), patch.object(manager.subprocess, 'Popen') as spawn:
                spawn.return_value.pid = 99
                spawn.return_value.poll.return_value = None
                self.assertEqual(manager.main(), 0)
                self.assertEqual(spawn.call_args.args[0], ['/python', '-m', 'uvicorn', 'serve:app'])
                self.assertTrue(spawn.call_args.kwargs['start_new_session'])
                self.assertTrue(spawn.call_args.kwargs['close_fds'])
                self.assertEqual(json.loads((root / 'pid.json').read_text())['pid'], 99)
                self.assertEqual(manager.main(), 0)
                self.assertEqual(spawn.call_count, 1)

    @unittest.skipUnless(sys.platform == 'linux', 'requires Linux /proc')
    def test_real_process_lifecycle(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'backend').mkdir()
            state = root / 'pid.json'
            args = ['process.py', 'start', '--state', str(state), '--release', str(root), '--log', str(root / 'app.log'), '--', sys.executable, '-c', 'import time; time.sleep(120)']
            try:
                with patch.object(sys, 'argv', args):
                    self.assertEqual(manager.main(), 0)
                record = manager.read_record(state)
                self.assertTrue(manager.running(record))
                self.assertEqual(manager.stop(state, record), 0)
                self.assertFalse(manager.running(record))
            finally:
                manager.stop(state, manager.read_record(state))


if __name__ == '__main__':
    unittest.main()
