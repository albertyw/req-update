from __future__ import annotations
import os
import re
import subprocess

from req_update.util import Updater


UPDATE_GO_VERSION_COMMENT = 'req-update: go-version'


class Go(Updater):
    def check_applicable(self) -> bool:
        command = ['which', 'go']
        try:
            self.util.execute_shell(command, True, suppress_output=True)
        except subprocess.CalledProcessError:
            # Cannot find go
            return False
        files = os.listdir('.')
        if 'go.mod' not in files or 'go.sum' not in files:
            # Cannot find go modules files
            return False
        return True

    def go_version_target(self) -> str | None:
        """Choose the go get target for the minimum Go version in go.mod."""
        # Go 1.21 introduced both GOTOOLCHAIN and the "go" target for go get.
        result = self.util.execute_shell(['go', 'env', 'GOTOOLCHAIN'], True)
        toolchain = result.stdout.strip()
        if not toolchain:
            return None
        with open('go.mod', encoding='utf-8') as go_mod:
            directive = next(
                (line for line in go_mod if re.match(r'\s*go\s+', line)), '',
            )
        if UPDATE_GO_VERSION_COMMENT not in directive:
            return None
        if toolchain == 'auto' or toolchain.endswith('+auto'):
            return 'go'

        # Without automatic downloads, requesting a newer Go can fail the
        # entire package update. Target the active release instead.
        result = self.util.execute_shell(['go', 'env', 'GOVERSION'], True)
        version = result.stdout.strip().removeprefix('go')
        if re.fullmatch(r'\d+\.\d+\.\d+', version):
            return f'go@{version}'
        return None

    def update_dependencies(self) -> bool:
        """
        Update dependencies
        Return if updates were made
        """
        command = ['go', 'get', '-u', 'all']
        target = self.go_version_target()
        if target:
            command.append(target)
        self.util.info('Updating go packages')
        self.util.execute_shell(command, False)
        command = ['go', 'mod', 'tidy']
        self.util.info('Tidying go packages')
        self.util.execute_shell(command, False)
        clean = self.util.check_repository_cleanliness()
        if not clean:
            self.util.commit_git('Update go packages')
        return not clean
