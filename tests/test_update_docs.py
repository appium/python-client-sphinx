import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'update_docs.sh'
INDEX = '_sources/index.rst.txt'


class Env:
    def __init__(self, root):
        self.root = root
        self.repo = root / 'python-client-sphinx'
        self.repo.mkdir()
        self.html = root / 'python-client/docs/_build/html'
        self.html.mkdir(parents=True)
        (root / 'python-client/pyproject.toml').write_text(
            '[project]\nversion = "6.0.1"\n'
        )
        self.git('init', '-q')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.com')

    def git(self, *args):
        return subprocess.run(
            ['git', *args], cwd=self.repo, check=True,
            capture_output=True, text=True,
        ).stdout

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'Initial documentation')

    def update(self, ref='master'):
        env = dict(os.environ, TARGET_REF=ref)
        # The production workflow exposes Python as `python`.
        bin_dir = self.root / 'bin'
        bin_dir.mkdir(exist_ok=True)
        python = bin_dir / 'python'
        if not python.exists():
            python.symlink_to(sys.executable)
        env['PATH'] = str(bin_dir) + os.pathsep + env['PATH']
        result = subprocess.run(
            ['bash', str(SCRIPT)], cwd=self.repo, env=env,
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_new_index_is_kept(env):
    # Keep _sources tracked so git status lists the new file individually.
    env.write(env.repo / 'docs/_sources/other.rst.txt', 'Other page\n')
    env.commit()
    env.write(env.html / INDEX, 'New index\n')
    env.update()
    for target in ('docs', 'docs/latest'):
        assert (env.repo / target / INDEX).read_text() == 'New index\n'


def test_timestamp_only_changes_are_reverted_in_all_targets(env):
    old = 'Title\n   sphinx-quickstart on yesterday.\n'
    new = 'Title\n   sphinx-quickstart on today.\n'
    for target in ('docs', 'docs/latest'):
        env.write(env.repo / target / INDEX, old)
    env.write(env.repo / 'docs/switcher.json', '[]\n')
    env.commit()
    env.write(env.html / INDEX, new)
    env.update()
    assert env.git('status', '--porcelain') == ''


def test_content_changes_are_kept(env):
    env.write(env.repo / 'docs' / INDEX, 'Old title\n   sphinx-quickstart on yesterday.\n')
    env.commit()
    new = 'New title\n   sphinx-quickstart on today.\n'
    env.write(env.html / INDEX, new)
    env.update()
    assert (env.repo / 'docs' / INDEX).read_text() == new


def test_release_build_preserves_root_latest_and_other_versions(env):
    for target in ('docs', 'docs/latest', 'docs/v5.0', 'docs/v6.0'):
        env.write(env.repo / target / 'index.html', target)
    env.write(env.repo / 'docs/v6.0/obsolete.html', 'obsolete')
    env.commit()
    env.write(env.html / 'index.html', 'Release documentation')
    env.update(ref='v6.0.1')
    for target in ('docs', 'docs/latest', 'docs/v5.0'):
        assert (env.repo / target / 'index.html').read_text() == target
    assert (env.repo / 'docs/v6.0/index.html').read_text() == 'Release documentation'
    assert not (env.repo / 'docs/v6.0/obsolete.html').exists()


def test_master_build_preserves_other_versions_and_removes_stale_files(env):
    env.write(env.repo / 'docs/v6.0/index.html', 'Previous release')
    for target in ('docs', 'docs/latest'):
        env.write(env.repo / target / 'obsolete.html', 'obsolete')
    env.commit()
    env.write(env.html / 'index.html', 'Current documentation')
    env.update()
    assert (env.repo / 'docs/v6.0/index.html').read_text() == 'Previous release'
    for target in ('docs', 'docs/latest'):
        assert (env.repo / target / 'index.html').read_text() == 'Current documentation'
        assert not (env.repo / target / 'obsolete.html').exists()


def test_switcher_lists_only_available_versions_in_numeric_order(env):
    env.write(env.repo / 'docs/v5.12/index.html', 'Previous release')
    env.write(env.repo / 'docs/v5.9/index.html', 'Older release')
    env.write(env.repo / 'docs/v9.0/other.html', 'No landing page')
    env.write(env.html / 'index.html', 'Development')
    env.update()
    env.update(ref='v6.0.1')
    entries = json.loads((env.repo / 'docs/switcher.json').read_text())
    assert [e['version'] for e in entries] == ['latest', 'v6.0', 'v5.12', 'v5.9']
    assert entries[0]['name'] == 'Development'
    for entry in entries:
        directory = entry['url'].removeprefix('https://appium.github.io/python-client-sphinx/')
        assert (env.repo / 'docs' / directory / 'index.html').is_file()


def test_docs_version_reads_utf8_metadata(tmp_path):
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from docs_version import docs_version
    finally:
        sys.path.pop(0)

    client = tmp_path / 'python-client'
    client.mkdir()
    (client / 'pyproject.toml').write_text(
        '[project]\nname = "Appium-Python-Client"\n# 日本語コメント\nversion = "6.8.1"\n',
        encoding='utf-8',
    )
    assert docs_version(client, 'v6.8.1') == 'v6.8'
