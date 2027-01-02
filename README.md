# req-update

[![PyPI](https://img.shields.io/pypi/v/req-update)](https://pypi.org/project/req-update/)
![PyPI - Python Version](https://img.shields.io/pypi/pyversions/req-update)
![PyPI - License](https://img.shields.io/pypi/l/req-update)

[![Build Status](https://drone.albertyw.com/api/badges/albertyw/req-update/status.svg)](https://drone.albertyw.com/albertyw/req-update)
[![Maintainability](https://qlty.sh/gh/albertyw/projects/req-update/maintainability.svg)](https://qlty.sh/gh/albertyw/projects/req-update)
[![Code Coverage](https://qlty.sh/gh/albertyw/projects/req-update/coverage.svg)](https://qlty.sh/gh/albertyw/projects/req-update)

`req-update` is a CLI tool to automatically update python, go, node, and git submodule dependencies.

## Usage

`req-update` requires no command line arguments.  Running `req-update` will
create a branch `dep-update`, check for outdated packages, and commit a
series of commits to update packages.

```
$ req_update.py -h
usage: req_update.py [-h] [-l LANGUAGE] [-p] [-i] [-d] [-v] [--version]

Update python, go, node, and git submodule dependencies for your project with git integration

https://github.com/albertyw/req-update

options:
  -h, --help            show this help message and exit
  -l, --language LANGUAGE
                        Language/package manager to update.  Options are: docker, drone, githubworkflow, gitsubmodule, go, node, python
  -p, --push            Push commits individually to remote origin
  -i, --ignore-cleanliness
                        Ignore checking if the repository is clean
  -d, --dryrun          Dry run
  -v, --verbose         Verbose output
  --version             show program's version number and exit
```

## Features

 - Update python dependencies in `requirements*.txt` pip.
 - Update Go dependencies in `go.mod` and `go.sum`. With Go 1.21 or newer, add
   `// req-update: go-version` to the `go` line in `go.mod` to also upgrade the
   minimum Go version. This targets the latest release, or the active Go
   release if `GOTOOLCHAIN` disables automatic downloads. Without the comment,
   the minimum Go version only rises when an updated dependency requires it.
 - Update node dependencies in `package-lock.json` with npm.
 - Update git submodules in `.gitmodules` with git.
 - Integrates with git, creating a branch with one commit per updated dependency
 - No third party dependencies beyond python 3 standard library
 - Automatic detection of python, go, node, and git dependencies; no CLI arguments required

## Comparisons

 - `req-upgrader` - `req-update` integrates with git
