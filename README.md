# everyver

Finds the update that broke your code.

Say a script that uses pandas worked last year and crashes today. Give it to everyver. It runs the script on old and new versions of pandas and tells you it was fine up to 1.5.3 and changed in 2.0.0. It works for any PyPI or npm package.

```python
# cl.py
import click
from click.testing import CliRunner

@click.group()
def cli():
    pass

print(CliRunner().invoke(cli, []).exit_code)
```

```
$ everyver click cl.py --since 7.0
click  7.0 to 8.5.1   python 3.10   ran 13 of 29 releases

  7.0   .. 8.1.8   0
  8.2.0 .. 8.5.1   2

  changed in 8.2.0   https://github.com/pallets/click/compare/8.1.8...8.2.0
```

You don't write a test or say what's good and bad. Print something and it groups the releases by what they printed.

npm works the same way:

```js
// m.mjs
import { marked } from 'marked'
console.log(marked.parse('# hi there'))
```

```
$ everyver marked m.mjs --since 4.0.0
marked  4.0.0 to 18.4.4   node 22.24.0   ran 32 of 141 releases

  4.0.0 .. 6.0.0    <h1 id="hi-there">hi there</h1>
  7.0.0 .. 18.4.4   <h1>hi there</h1>

  changed in 7.0.0   https://github.com/markedjs/marked/compare/v6.0.0...v7.0.0
```

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), plus node and npm for npm packages.

```
uvx --from git+https://github.com/AakashMutum/everyver everyver click cl.py
```

Or keep it around:

```
uv tool install git+https://github.com/AakashMutum/everyver
```

## Options

| | |
|---|---|
| `-c CODE` | run this code instead of a file (`--npm` if the package is on npm) |
| `--since V`, `--until V` | only look at these releases |
| `--pre` | include prereleases |
| `--all` | run every release instead of searching |
| `--python X.Y` | python to use |
| `--with DEP` | extra package the script needs, can be repeated |
| `--latest-deps` | use today's dependencies |
| `--allow-scripts` | let npm packages run their install scripts |
| `-j N`, `--timeout SEC` | releases at once (4), seconds per run (60) |
| `--md` | print a block to paste in a GitHub issue |
| `--json` | print everything as JSON |

## How it works

It runs the first release of every minor version (up to 40, spread out if there are more) and the newest one. Where two neighbours print different things, it keeps halving the gap until it has the exact release. A change that comes and goes between two of those gets missed. `--all` catches it.

Every release gets its own temporary environment, with dependencies from around the day it came out. Otherwise an old release can break just because a dependency has moved on since.

For PyPI it picks a python that can install the newest release and as many of the others as possible, and the oldest one that does. Newer pythons dropped things that old releases import. An error like "No module named 'distutils'" is about the python, not the package, and `--python` with an older one gets past it.

Paths in your home folder are shown as `~`, so you can paste the output in public.

## Limits

- It isn't a sandbox. Your script and the old packages run on your machine.
- npm scripts have to be a single file.
- Output that is different on every run (times, random numbers) stops it with a message.

## Similar tools

- [script-bisect](https://github.com/ianhi/script-bisect) goes down to the commit, for Python.
- [Firstbad](https://github.com/Investorquab/Firstbad) searches PyPI releases with a test you write.
- [versionbisect](https://github.com/satriadaffa/versionbisect) does npm.

MIT
