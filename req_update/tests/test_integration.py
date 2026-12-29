"""Run the CLI against a Git repository with a local submodule."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from req_update import req_update


class TestGitSubmoduleIntegration(unittest.TestCase):
    def setUp(self) -> None:
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        root = Path(workspace.name)
        self.project = root / 'project'
        self.upstream = root / 'upstream'

        # Keep Git operations local and independent of the caller's repository,
        # identity, hooks and commit signing settings.
        self.env = {
            k: v for k, v in os.environ.items() if not k.startswith('GIT_')
        }
        self.env.update(
            GIT_CONFIG_NOSYSTEM='1',
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ALLOW_PROTOCOL='file',
            GIT_AUTHOR_NAME='Test',
            GIT_AUTHOR_EMAIL='test@example.com',
            GIT_COMMITTER_NAME='Test',
            GIT_COMMITTER_EMAIL='test@example.com',
        )
        for repo in (self.project, self.upstream):
            repo.mkdir()
            self.git(repo, 'init', '-b', 'main')
        self.git(self.upstream, 'commit', '--allow-empty', '-m', 'Initial')
        self.git(self.project, 'submodule', 'add', str(self.upstream), 'lib')
        self.git(self.project, 'commit', '-m', 'Add submodule')

    def git(self, repo: Path, *args: str) -> str:
        return subprocess.check_output(
            ['git', *args], cwd=repo, env=self.env, text=True,
            stderr=subprocess.STDOUT,
        ).strip()

    def run_cli(self, *args: str) -> str:
        return subprocess.check_output(
            [sys.executable, req_update.__file__, '-l', 'gitsubmodule', *args],
            cwd=self.project, env=self.env, text=True,
        )

    def test_commit_update(self) -> None:
        initial = self.git(self.project, 'rev-parse', 'HEAD')
        self.git(self.upstream, 'commit', '--allow-empty', '-m', 'Release')
        self.git(self.upstream, 'tag', 'v1.2.3')
        release = self.git(self.upstream, 'rev-parse', 'HEAD')
        self.git(self.upstream, 'commit', '--allow-empty', '-m', 'Unreleased')

        self.run_cli()

        self.assertEqual(
            self.git(self.project, 'branch', '--show-current'), 'dep-update',
        )
        self.assertEqual(self.git(self.project, 'rev-parse', 'main'), initial)
        self.assertEqual(self.git(self.project, 'rev-parse', 'HEAD^'), initial)
        self.assertEqual(self.git(self.project, 'rev-parse', 'HEAD:lib'), release)
        self.assertEqual(
            self.git(self.project, 'log', '-1', '--format=%s'),
            'Update GitSubmodule lib package to v1.2.3',
        )
        self.assertEqual(self.git(self.project, 'status', '--porcelain'), '')

    def test_rollback_without_updates(self) -> None:
        output = self.run_cli()

        self.assertIn('No GitSubmodule updates', output)
        self.assertEqual(self.git(self.project, 'branch', '--show-current'), 'main')
        self.assertEqual(self.git(self.project, 'branch', '--list', 'dep-update'), '')

    def test_dry_run(self) -> None:
        self.git(self.upstream, 'commit', '--allow-empty', '-m', 'Update')
        initial = self.git(self.project, 'rev-parse', 'HEAD')

        output = self.run_cli('--dryrun')

        self.assertIn('Checking dependency: lib', output)
        self.assertEqual(self.git(self.project, 'rev-parse', 'HEAD'), initial)
        self.assertEqual(self.git(self.project, 'branch', '--list', 'dep-update'), '')
        self.assertEqual(self.git(self.project, 'status', '--porcelain'), '')
