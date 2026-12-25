from contextlib import contextmanager
import os
from pathlib import Path
from select import select
import subprocess
import sys

import pytest


RUNNER = Path(__file__).resolve().parents[1] / 'Shell/compute-run'


@contextmanager
def hold_lock(lock, cwd):
    command = [RUNNER, '--lock', lock, '--', sys.executable, '-c',
               "import sys; print('ready', flush=True); sys.stdin.read()"]
    with subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as holder:
        try:
            readable, _, _ = select([holder.stdout], [], [], 5)
            assert readable and holder.stdout.readline() == 'ready\n'
            yield holder
        finally:
            holder.stdin.close()
            assert holder.wait(timeout=5) == 0


def test_help_does_not_create_state(tmp_path):
    result = subprocess.run([RUNNER, '--help'], cwd=tmp_path,
                            env={**os.environ, 'XDG_STATE_HOME': str(tmp_path / 'state')},
                            capture_output=True, text=True, check=True, timeout=5)
    assert '--lock' in result.stdout
    assert '--timeout' in result.stdout
    assert not list(tmp_path.iterdir())


def test_serializes_callers_from_different_worktrees(tmp_path):
    lock = tmp_path / 'shared.lock'
    first = tmp_path / 'first'
    second = tmp_path / 'second'
    first.mkdir()
    second.mkdir()
    command = [RUNNER, '--lock', lock, '--timeout', '5', '--',
               sys.executable, '-c', "print('second')"]
    with hold_lock(lock, first) as holder:
        with subprocess.Popen(command, cwd=second, stdout=subprocess.PIPE, text=True) as contender:
            try:
                with pytest.raises(subprocess.TimeoutExpired):
                    contender.wait(timeout=0.2)
            finally:
                holder.stdin.close()
            stdout, _ = contender.communicate(timeout=5)
    assert contender.returncode == 0
    assert stdout == 'second\n'


def test_timeout_does_not_start_command(tmp_path):
    lock = tmp_path / 'shared.lock'
    with hold_lock(lock, tmp_path):
        result = subprocess.run(
            [RUNNER, '--lock', lock, '--timeout', '0.1', '--',
             sys.executable, '-c', "print('unexpected')"],
            cwd=tmp_path, capture_output=True, text=True, timeout=5,
        )
    assert result.returncode == 124
    assert 'timed out waiting for the lock' in result.stderr
    assert result.stdout == ''


@pytest.mark.parametrize('custom_state', [True, False])
def test_preserves_streams_and_exit_code(tmp_path, custom_state):
    home = tmp_path / 'home'
    state = tmp_path / 'state' if custom_state else home / '.local/state'
    result = subprocess.run(
        [RUNNER, '--', sys.executable, '-c',
         'import sys; print(sys.stdin.read(), end=""); print(sys.argv[1], file=sys.stderr); sys.exit(23)',
         '--child-flag'],
        cwd=tmp_path, env={**os.environ, 'HOME': str(home),
                           'XDG_STATE_HOME': str(state) if custom_state else ''},
        input='child stdout\n', capture_output=True, text=True, timeout=5,
    )
    assert result.returncode == 23
    assert result.stdout == 'child stdout\n'
    assert '--child-flag' in result.stderr.splitlines()
    for message in ('lock wait ', 'elapsed ', 'load (1m) ', ' GiB'):
        assert message in result.stderr
    assert (state / 'agents-config/compute.lock').is_file()
