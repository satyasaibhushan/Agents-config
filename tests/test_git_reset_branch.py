import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
SHELLS = [s for s in ('bash', 'zsh') if shutil.which(s)]


def git(cwd, *args, env):
    return subprocess.run(['git', '-C', str(cwd), *args], env=env,
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repos(tmp_path):
    # Isolate from the account's git config (signing, hooks, default branch).
    env = {**os.environ, 'HOME': str(tmp_path), 'GIT_CONFIG_GLOBAL': os.devnull,
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}
    upstream, author, local = tmp_path / 'upstream.git', tmp_path / 'author', tmp_path / 'local'
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', str(upstream)], env=env, check=True)
    subprocess.run(['git', 'clone', '-q', str(upstream), str(author)], env=env, check=True)
    (author / 'app.txt').write_text('v1\n')
    git(author, 'add', '.', env=env)
    git(author, 'commit', '-qm', 'First', env=env)
    git(author, 'push', '-q', 'origin', 'HEAD:main', env=env)
    subprocess.run(['git', 'clone', '-q', '-o', 'upstream', str(upstream), str(local)], env=env, check=True)
    (author / 'app.txt').write_text('v2\n')
    git(author, 'commit', '-qam', 'Second', env=env)
    git(author, 'push', '-q', 'origin', 'HEAD:main', env=env)
    return author, local, env


def reset(shell, local, env):
    script = '. "$SHARED_FILE"; git-reset-branch upstream main'
    return subprocess.run([shell, '-c', script], cwd=local, capture_output=True, text=True,
                          env={**env, 'SHARED_FILE': str(ROOT / 'Shell/shared.sh')})


@pytest.mark.parametrize('shell', SHELLS)
def test_clean_checkout_fast_forwards_without_staging_or_stash(repos, shell):
    author, local, env = repos
    # A generated cache the older branch's .gitignore does not cover.
    (local / 'cache.bin').write_text('generated\n')
    result = reset(shell, local, env)
    assert result.returncode == 0, result.stderr
    head = git(local, 'log', '-1', '--format=%h %s', env=env)
    assert head.endswith(' Second')
    assert result.stdout.strip().splitlines()[-1] == head
    assert 'stash' not in result.stderr.lower()
    assert git(local, 'stash', 'list', env=env) == ''
    assert git(local, 'diff', '--cached', '--name-only', env=env) == ''
    assert git(local, 'status', '--porcelain', env=env) == '?? cache.bin'


@pytest.mark.parametrize('shell', SHELLS)
def test_clean_checkout_refuses_to_drop_local_commits(repos, shell):
    author, local, env = repos
    (local / 'local.txt').write_text('mine\n')
    git(local, 'add', '.', env=env)
    git(local, 'commit', '-qm', 'Local only', env=env)
    result = reset(shell, local, env)
    assert result.returncode != 0
    assert git(local, 'log', '-1', '--format=%s', env=env) == 'Local only'


@pytest.mark.parametrize('shell', SHELLS)
def test_dirty_checkout_carries_tracked_changes(repos, shell):
    author, local, env = repos
    (local / 'notes.txt').write_text('draft\n')
    git(local, 'add', 'notes.txt', env=env)
    result = reset(shell, local, env)
    assert result.returncode == 0, result.stderr
    assert git(local, 'log', '-1', '--format=%s', env=env) == 'Second'
    assert result.stdout.strip().splitlines()[-1].endswith(' Second')
    assert (local / 'notes.txt').read_text() == 'draft\n'
    assert (local / 'app.txt').read_text() == 'v2\n'
