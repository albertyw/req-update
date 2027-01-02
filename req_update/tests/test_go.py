from __future__ import annotations

import subprocess
import unittest
from unittest.mock import MagicMock, call, mock_open, patch

from req_update import go, util


class TestCheckApplicable(unittest.TestCase):
    def setUp(self) -> None:
        u = util.Util()
        self.go = go.Go(u)
        self.mock_execute_shell = MagicMock()
        setattr(self.go.util, 'execute_shell', self.mock_execute_shell)

    @patch('os.listdir')
    def test_applicable(self, mock_listdir: MagicMock) -> None:
        self.mock_execute_shell.return_value = MagicMock()
        mock_listdir.return_value = ['go.mod', 'go.sum']
        result = self.go.check_applicable()
        self.assertTrue(result)

    @patch('os.listdir')
    def test_no_go(self, mock_listdir: MagicMock) -> None:
        error = subprocess.CalledProcessError(1, 'asdf')
        self.mock_execute_shell.side_effect = error
        mock_listdir.return_value = ['go.mod', 'go.sum']
        result = self.go.check_applicable()
        self.assertFalse(result)

    @patch('os.listdir')
    def test_no_go_mod(self, mock_listdir: MagicMock) -> None:
        self.mock_execute_shell.side_effect = MagicMock()
        mock_listdir.return_value = ['go.sum']
        result = self.go.check_applicable()
        self.assertFalse(result)

    @patch('os.listdir')
    def test_no_go_sum(self, mock_listdir: MagicMock) -> None:
        self.mock_execute_shell.side_effect = MagicMock()
        mock_listdir.return_value = ['go.mod']
        result = self.go.check_applicable()
        self.assertFalse(result)


class TestUpdateInstallDependencies(unittest.TestCase):
    def setUp(self) -> None:
        u = util.Util()
        self.go = go.Go(u)
        self.mock_execute_shell = MagicMock()
        self.mock_execute_shell.return_value.stdout = 'auto\n'
        setattr(self.go.util, 'execute_shell', self.mock_execute_shell)
        self.mock_clean = MagicMock()
        setattr(self.go.util, 'check_repository_cleanliness', self.mock_clean)
        self.mock_log = MagicMock()
        setattr(self.go.util, '_log', self.mock_log)

    @patch('builtins.open', mock_open(
        read_data='module example.org/app\n\ngo 1.21 // req-update: go-version\n',
    ))
    def test_update_clean(self) -> None:
        self.mock_clean.return_value = True
        updated = self.go.update_dependencies()
        self.assertFalse(updated)
        self.assertEqual(self.mock_execute_shell.call_args_list, [
            call(['go', 'env', 'GOTOOLCHAIN'], True),
            call(['go', 'get', '-u', 'all', 'go'], False),
            call(['go', 'mod', 'tidy'], False),
        ])
        self.assertTrue(self.mock_log.called)

    @patch('builtins.open', mock_open(read_data='go 1.20 // req-update: go-version\n'))
    def test_update_changed(self) -> None:
        self.mock_execute_shell.return_value.stdout = 'go1.22.0+auto\n'
        self.mock_clean.return_value = False
        updated = self.go.update_dependencies()
        self.assertTrue(updated)
        self.mock_execute_shell.assert_has_calls([
            call(['go', 'get', '-u', 'all', 'go'], False),
            call(['go', 'mod', 'tidy'], False),
            call(['git', 'commit', '-am', 'Update go packages'], False),
        ])
        self.assertTrue(self.mock_log.called)

    def test_old_go_updates_packages_only(self) -> None:
        self.mock_execute_shell.return_value.stdout = '\n'
        self.go.update_dependencies()
        self.mock_execute_shell.assert_has_calls([
            call(['go', 'get', '-u', 'all'], False),
            call(['go', 'mod', 'tidy'], False),
        ])

    @patch('builtins.open', mock_open(read_data='go\t1.22\n'))
    def test_go_version_not_updated_by_default(self) -> None:
        self.go.update_dependencies()
        self.mock_execute_shell.assert_has_calls([
            call(['go', 'get', '-u', 'all'], False),
            call(['go', 'mod', 'tidy'], False),
        ])

    @patch('builtins.open', mock_open(read_data='module example.org/app\n'))
    def test_no_go_directive(self) -> None:
        self.assertIsNone(self.go.go_version_target())

    @patch('builtins.open', mock_open(read_data='go 1.20 // req-update: go-version\n'))
    def test_restricted_toolchain(self) -> None:
        self.mock_execute_shell.side_effect = [
            MagicMock(stdout='local\n'), MagicMock(stdout='go1.21.13\n'),
        ]
        self.assertEqual(self.go.go_version_target(), 'go@1.21.13')
        self.mock_execute_shell.assert_called_with(['go', 'env', 'GOVERSION'], True)

    @patch('builtins.open', mock_open(read_data='go 1.20 // req-update: go-version\n'))
    def test_unreleased_toolchain(self) -> None:
        self.mock_execute_shell.side_effect = [
            MagicMock(stdout='path\n'), MagicMock(stdout='go1.22rc1\n'),
        ]
        self.assertIsNone(self.go.go_version_target())
