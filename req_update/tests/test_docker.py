from __future__ import annotations
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock

from req_update import docker, util


def debian_side_effect(url: str, params: dict[str, str]) -> bool:
    if '11' in url:
        return True
    if '12' in url:
        return True
    raise util.HTTPError('', 404, 'Not Found', None, None)


class BaseTest(unittest.TestCase):
    def setUp(self) -> None:
        u = util.Util()
        self.docker = docker.Docker(u)
        self.docker.util.dry_run = False
        self.tempdir = tempfile.TemporaryDirectory()
        self.original_cwd = os.getcwd()
        os.chdir(self.tempdir.name)
        self.docker.util.execute_shell(['git', 'init'], False)

        self.lines = ['FROM debian:10', 'RUN echo']
        self.update_file = self.add_update_file('Dockerfile', '\n'.join(self.lines))

        self.mock_request = MagicMock()
        setattr(u, 'cached_request', self.mock_request)
        self.mock_commit = MagicMock()
        setattr(self.docker.util, 'commit_dependency_update', self.mock_commit)

    def tearDown(self) -> None:
        self.tempdir.cleanup()
        os.chdir(self.original_cwd)

    def add_update_file(self, relative_path: str, contents: str) -> Path:
        absolute_path = Path(os.getcwd()) / relative_path
        absolute_path.touch()
        with open(absolute_path, 'w') as handle:
            handle.write(contents)
        self.docker.util.execute_shell(['git', 'add', '.'], False)
        return absolute_path


class TestCheckApplicable(BaseTest):
    def setUp(self) -> None:
        super().setUp()
        self.mock_log = MagicMock()
        setattr(self.docker.util, '_log', self.mock_log)
        self.mock_warn = MagicMock()
        setattr(self.docker.util, 'warn', self.mock_warn)

    def test_check(self) -> None:
        command = ['git', 'rm', '--force', str(self.update_file)]
        self.docker.util.execute_shell(command, False)
        self.assertFalse(self.docker.check_applicable())
        self.add_update_file('Dockerfile', '')
        self.assertTrue(self.docker.check_applicable())
        os.chdir('/')
        self.assertFalse(self.docker.check_applicable())


class TestUpdateDependencies(BaseTest):
    def test_update(self) -> None:
        self.mock_request.side_effect = debian_side_effect
        self.docker.update_dependencies()
        lines = self.docker.read_update_file(self.update_file)
        self.assertEqual(lines, ['FROM debian:12', 'RUN echo'])
        self.assertEqual(len(self.mock_commit.call_args_list), 1)
        self.assertEqual(
            self.mock_commit.call_args_list[0][0],
            ('Docker', 'debian', '12'),
        )

    def test_no_update(self) -> None:
        self.mock_request.side_effect = util.HTTPError('url', 404, 'msg', None, None)
        self.docker.update_dependencies()
        lines = self.docker.read_update_file(self.update_file)
        self.assertEqual(lines, ['FROM debian:10', 'RUN echo'])

    def test_multiple_update(self) -> None:
        with open(self.update_file, 'w') as handle:
            handle.write('FROM debian:10\nFROM debian:11')
        self.mock_request.side_effect = debian_side_effect
        self.docker.update_dependencies()
        lines = self.docker.read_update_file(self.update_file)
        self.assertEqual(lines, ['FROM debian:12', 'FROM debian:12'])
        self.assertEqual(len(self.mock_commit.call_args_list), 2)
        self.assertEqual(
            self.mock_commit.call_args_list[0][0],
            ('Docker', 'debian', '12'),
        )
        self.assertEqual(
            self.mock_commit.call_args_list[1][0],
            ('Docker', 'debian', '12'),
        )


class TestReadDockerfile(BaseTest):
    def test_read(self) -> None:
        lines = self.docker.read_update_file(self.update_file)
        self.assertEqual(self.lines, lines)


class TestAttemptUpdateImage(BaseTest):
    def setUp(self) -> None:
        super().setUp()
        self.test_line = 'FROM debian:10  # comment'
        self.mock_find_updated_version = MagicMock()
        setattr(self.docker, 'find_updated_version', self.mock_find_updated_version)

    def test_discards_other(self) -> None:
        new_line, dependency, version = self.docker.attempt_update_image('RUN echo')
        self.assertEqual(new_line, 'RUN echo')
        self.assertEqual(dependency, '')
        self.assertEqual(version, '')
        self.assertFalse(self.mock_find_updated_version.called)

    def test_identifies_image(self) -> None:
        new_line, dependency, version = self.docker.attempt_update_image('FROM debian')
        self.assertEqual(new_line, 'FROM debian')
        self.assertEqual(dependency, 'debian')
        self.assertEqual(version, '')
        self.assertFalse(self.mock_find_updated_version.called)

    def test_identifies_version(self) -> None:
        self.mock_find_updated_version.return_value = '12'
        new_line, dependency, version = self.docker.attempt_update_image(self.test_line)
        self.assertEqual(new_line, 'FROM debian:12  # comment')
        self.assertEqual(dependency, 'debian')
        self.assertTrue(self.mock_find_updated_version.called)
        self.assertEqual(version, '12')

    def test_discards_ignore(self) -> None:
        new_line, dependency, version = self.docker.attempt_update_image(
            'FROM debian:12  # req-update: ignore',
        )
        self.assertEqual(new_line, 'FROM debian:12  # req-update: ignore')
        self.assertEqual(dependency, '')
        self.assertEqual(version, '')
        self.assertFalse(self.mock_find_updated_version.called)


class TestHashPin(BaseTest):
    OLD_HASH = 'sha256:' + '3a' * 32
    NEW_HASH = 'sha256:' + '4b' * 32

    def setUp(self) -> None:
        super().setUp()
        self.mock_warn = MagicMock()
        setattr(self.docker.util, 'warn', self.mock_warn)
        # Version "3" also matches the start of the hash in "sha256:3a..."
        self.line = 'FROM debian:3@%s AS base' % self.OLD_HASH

    def set_tag(self, tag: dict[str, str]) -> None:
        def side_effect(url: str, params: dict[str, str]) -> dict[str, str]:
            if url.endswith('/library/debian/tags/4'):
                return tag
            raise util.HTTPError(url, 404, 'Not Found', None, None)
        self.mock_request.side_effect = side_effect

    def test_updates_version_and_hash(self) -> None:
        self.set_tag({'digest': self.NEW_HASH})
        new_line, dependency, version = self.docker.attempt_update_image(self.line)
        self.assertEqual(new_line, 'FROM debian:4@%s AS base' % self.NEW_HASH)
        self.assertEqual(dependency, 'debian')
        self.assertEqual(version, '4')

    def test_keeps_line_without_new_hash(self) -> None:
        self.set_tag({})
        new_line, _, version = self.docker.attempt_update_image(self.line)
        self.assertEqual(new_line, self.line)
        self.assertEqual(version, '')
        self.assertTrue(self.mock_warn.called)

    def test_keeps_line_on_hash_error(self) -> None:
        self.docker.known_versions['debian'] = '5'
        self.set_tag({})
        new_line, _, version = self.docker.attempt_update_image(self.line)
        self.assertEqual(new_line, self.line)
        self.assertEqual(version, '')

    def test_keeps_line_without_update(self) -> None:
        self.mock_request.side_effect = util.HTTPError('url', 404, 'msg', None, None)
        new_line, _, version = self.docker.attempt_update_image(self.line)
        self.assertEqual(new_line, self.line)
        self.assertEqual(version, '')
        self.assertFalse(self.mock_warn.called)

    def test_skips_hash_without_version(self) -> None:
        line = 'FROM debian@%s' % self.OLD_HASH
        new_line, dependency, version = self.docker.attempt_update_image(line)
        self.assertEqual((new_line, dependency, version), (line, 'debian', ''))
        self.assertFalse(self.mock_request.called)


class TestFindUpdatedVersion(BaseTest):
    def setUp(self) -> None:
        super().setUp()
        self.mock_warn = MagicMock()
        setattr(self.docker.util, 'warn', self.mock_warn)

    def test_updates(self) -> None:
        self.mock_request.side_effect = debian_side_effect
        version = self.docker.find_updated_version('debian', '10')
        self.assertEqual(version, '12')
        self.assertIn('library/debian', self.mock_request.call_args[0][0])
        self.assertEqual(self.docker.known_versions['debian'], '12')

    def test_warns_on_exception(self) -> None:
        self.mock_request.side_effect = util.HTTPError('url', 404, 'msg', None, None)
        version = self.docker.find_updated_version('debian', '10')
        self.assertEqual(version, '')
        self.assertIn('library/debian', self.mock_request.call_args[0][0])
        self.assertEqual(self.docker.known_versions['debian'], '10')

    def test_namespaced_library(self) -> None:
        self.mock_request.side_effect = util.HTTPError('url', 404, 'msg', None, None)
        version = self.docker.find_updated_version('albertyw/ssh-client', '10')
        self.assertEqual(version, '')
        self.assertIn('albertyw/ssh-client', self.mock_request.call_args[0][0])
        self.assertEqual(self.docker.known_versions['albertyw/ssh-client'], '10')

    def test_skips_latest(self) -> None:
        version = self.docker.find_updated_version('debian', 'latest')
        self.assertEqual(version, '')

    def test_uses_known_versions(self) -> None:
        self.docker.known_versions['debian'] = '13'
        version = self.docker.find_updated_version('debian', '10')
        self.assertEqual(version, '13')
        self.assertEqual(self.docker.known_versions['debian'], '13')


class TestCommitDockerfile(BaseTest):
    def setUp(self) -> None:
        super().setUp()
        self.mock_commit_dependency_update = MagicMock()
        setattr(
            self.docker.util,
            'commit_dependency_update',
            self.mock_commit_dependency_update,
        )

    def test_commit(self) -> None:
        lines = ['asdf', 'qwer']
        self.docker.commit_dockerfile(self.update_file, lines, 'debian', '12')
        with open(self.update_file, 'r') as handle:
            data = handle.read()
            self.assertEqual(data, 'asdf\nqwer')
        self.assertEqual(self.docker.read_update_file(self.update_file), lines)
        self.assertTrue(self.mock_commit_dependency_update.called)
