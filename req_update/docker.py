from __future__ import annotations
from pathlib import Path
import re
import subprocess

from req_update.util import HTTPError, Updater, Util, IGNORE_UPDATE_COMMENT


class Docker(Updater):
    UPDATE_FILE = re.compile(r'(^|/)Dockerfile$')
    LINE_HEADERS = ['FROM']
    DEPENDENCY_VERSION_SEPARATOR = ':'
    HASH_PIN = re.compile(r'@(sha256:[0-9a-f]{64})$')

    def __init__(self, util: Util) -> None:
        super().__init__(util)
        # Cache of known versions for each dependency
        # This is required because hub.docker.com's APIs are limited to 100 items
        self.known_versions: dict[str, str] = {}

    def check_applicable(self) -> bool:
        return len(self.get_update_files()) > 0

    def get_update_files(self) -> list[Path]:
        command = ['git', 'ls-files']
        try:
            shell = self.util.execute_shell(command, True)
        except subprocess.CalledProcessError:
            return []
        files = [Path(f) for f in shell.stdout.split('\n')]
        files = [f for f in files if self.UPDATE_FILE.search(str(f))]
        return files

    def update_dependencies(self) -> bool:
        """
        Update dependencies
        Return if updates were made
        """
        update_files = self.get_update_files()
        updates = False
        for f in update_files:
            update = self.update_dependencies_file(f)
            if update:
                updates = True
        return updates

    def update_dependencies_file(self, update_file: Path) -> bool:
        dockerfile_lines = self.read_update_file(update_file)
        updates = False
        for i in range(len(dockerfile_lines)):
            line = dockerfile_lines[i]
            new_line, dependency, version = self.attempt_update_image(line)
            if not dependency or not version:
                continue
            updates = True
            dockerfile_lines[i] = new_line
            self.commit_dockerfile(update_file, dockerfile_lines, dependency, version)
        return updates

    def read_update_file(self, update_file: Path) -> list[str]:
        with open(update_file, 'r') as handle:
            lines = handle.readlines()
        lines = [line.strip('\n') for line in lines]
        return lines

    def attempt_update_image(self, line: str) -> tuple[str, str, str]:
        if IGNORE_UPDATE_COMMENT in line:
            return line, '', ''
        for line_header in self.LINE_HEADERS:
            if line.strip().startswith(line_header):
                rest = line.strip()[len(line_header):].split()
                base_image = rest[0] if rest else ''
                break
        else:
            return line, '', ''
        pinned_image = base_image
        base_image = self.HASH_PIN.sub('', pinned_image)
        if base_image.count(self.DEPENDENCY_VERSION_SEPARATOR) != 1:
            return line, base_image, ''
        dependency = base_image.split(self.DEPENDENCY_VERSION_SEPARATOR)[0]
        version = base_image.split(self.DEPENDENCY_VERSION_SEPARATOR)[1]
        new_version = self.find_updated_version(dependency, version)
        if new_version and base_image != pinned_image:
            new_hash = self.find_image_hash(dependency, new_version)
            if not new_hash:
                self.util.warn(
                    'Cannot update %s to %s because its hash was not found' %
                        (dependency, new_version),
                )
                return line, dependency, ''
            new_image = '%s:%s@%s' % (dependency, new_version, new_hash)
            line = line.replace(pinned_image, new_image)
        elif new_version:
            line = line.replace(
                self.DEPENDENCY_VERSION_SEPARATOR + version,
                self.DEPENDENCY_VERSION_SEPARATOR + new_version,
            )
        return line, dependency, new_version

    def find_updated_version(self, dependency: str, original_version: str) -> str:
        if original_version == 'latest':
            self.util.warn('Cannot update docker image when using "latest"')
            return ''
        new_version = self.known_versions.get(dependency, '')
        if not new_version:
            namespace, dependency_name = self._split_dependency(dependency)
            new_version = self._check_new_versions(
                namespace, dependency_name, original_version,
            )
            self.known_versions[dependency] = new_version
        if new_version == original_version:
            self.util.debug(
                'No updates found for %s at %s' %
                    (dependency, original_version),
            )
            return ''
        else:
            self.util.debug(
                'Found update for %s from %s to %s' %
                    (dependency, original_version, new_version),
            )
            return new_version

    def find_image_hash(self, dependency: str, version: str) -> str:
        """Return the hash that an image tag points to, or an empty string"""
        namespace, dependency_name = self._split_dependency(dependency)
        url = self._tag_url(namespace, dependency_name, version)
        try:
            tag = self.util.cached_request(url, {})
        except HTTPError as e:
            self.util.debug('Cannot read image hash: %s' % e)
            return ''
        # Tag-level digest, which covers every architecture of the image
        return str(tag.get('digest') or '')

    @staticmethod
    def _split_dependency(dependency: str) -> tuple[str, str]:
        """Split an image name into its docker hub namespace and repository"""
        if dependency.count('/') == 1:
            namespace, dependency_name = dependency.split('/')
            return namespace, dependency_name
        return 'library', dependency

    @staticmethod
    def _tag_url(namespace: str, dependency_name: str, version: str) -> str:
        # Both seem to work:
        # https://registry.hub.docker.com/api/content/v1/repositories/public/library/debian/tags
        # https://hub.docker.com/v2/repositories/library/debian/tags
        # Documentation: https://docs.docker.com/reference/api/hub/latest/#tag/repositories/paths/
        return (
            'https://hub.docker.com/'
            'v2/repositories/%s/%s/tags/%s'
            % (namespace, dependency_name, version)
        )

    def _check_new_versions(
        self, namespace: str, dependency_name: str, version: str,
    ) -> str:
        new_versions = self.util.generate_next_versions(version)
        for new_version in new_versions:
            url = self._tag_url(namespace, dependency_name, new_version)
            try:
                self.util.cached_request(url, {})
            except HTTPError as e:
                self.util.debug('Invalid version: %s' % e)
                continue
            return self._check_new_versions(namespace, dependency_name, new_version)
        return version

    def commit_dockerfile(self,
        update_file: Path,
        dockerfile: list[str],
        dependency: str,
        version: str,
    ) -> None:
        if not self.util.dry_run:
            with open(update_file, 'w') as handle:
                handle.write('\n'.join(dockerfile))
        self.util.commit_dependency_update(self.language, dependency, version)
