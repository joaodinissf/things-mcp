"""add_heading: every path is mocked; no test runs a Shortcut or touches Things."""
import json
import os
import subprocess

import pytest

from things_mcp import heading_shortcut, server
from things_mcp.server import add_heading

PROJECT = {'uuid': 'proj', 'type': 'project', 'title': 'Plan'}


def heading(uuid, title, project='proj'):
    return {'uuid': uuid, 'type': 'heading', 'title': title, 'project': project}


class FakeThings:
    """things.get / things.tasks backed by a list that tests mutate."""

    def __init__(self, mocker, headings=(), project=PROJECT):
        self.headings = list(headings)
        mocker.patch('things.get', side_effect=lambda uuid: project if project and uuid == 'proj' else None)
        mocker.patch('things.tasks', side_effect=self.tasks)

    def tasks(self, type=None, project=None):
        assert type == 'heading'
        return [h for h in self.headings if project is None or h['project'] == project]


@pytest.fixture(autouse=True)
def fast_readback(mocker):
    mocker.patch.object(server, 'READ_BACK_TIMEOUT_S', 0.02)
    mocker.patch.object(server, 'READ_BACK_INTERVAL_S', 0.01)


@pytest.fixture
def preflight_ok(mocker):
    return mocker.patch.object(heading_shortcut, 'preflight_error', return_value=None)


def fake_run(mocker, result=None, effect=None):
    base = {"exit": 0, "output": "OK", "stderr": "", "timed_out": False}

    def run(project_id, title, timeout=None):
        if effect:
            effect(title)
        return {**base, **(result or {})}
    return mocker.patch.object(heading_shortcut, 'run_create_heading', side_effect=run)


async def call(**kwargs):
    return json.loads(await add_heading(**{'project_id': 'proj', 'title': 'Phase 1', **kwargs}))


async def test_created_after_read_back(mocker, preflight_ok):
    db = FakeThings(mocker, [heading('old', 'Existing')])
    run = fake_run(mocker, effect=lambda t: db.headings.append(heading('new', t)))
    result = await call()
    assert result == {'status': 'created', 'project_uuid': 'proj',
                      'heading': {'uuid': 'new', 'title': 'Phase 1'}}
    run.assert_called_once_with('proj', 'Phase 1')


@pytest.mark.parametrize('title', ['', '   ', 'two\nlines', 'a\rb'])
async def test_bad_title_is_rejected_before_anything_runs(mocker, preflight_ok, title):
    FakeThings(mocker)
    run = fake_run(mocker)
    result = await call(title=title)
    assert result['status'] == 'error'
    run.assert_not_called()


@pytest.mark.parametrize('project', [None, {'uuid': 'proj', 'type': 'to-do'},
                                     {'uuid': 'proj', 'type': 'project', 'trashed': True},
                                     {'uuid': 'proj', 'type': 'project', 'status': 'completed'}])
async def test_invalid_project_is_rejected(mocker, preflight_ok, project):
    FakeThings(mocker, project=project)
    run = fake_run(mocker)
    assert (await call())['status'] == 'error'
    run.assert_not_called()


async def test_duplicate_title_is_rejected(mocker, preflight_ok):
    FakeThings(mocker, [heading('h1', 'Phase 1')])
    run = fake_run(mocker)
    result = await call()
    assert result['status'] == 'error' and 'already has a heading' in result['message']
    run.assert_not_called()


async def test_same_title_in_another_project_is_allowed(mocker, preflight_ok):
    db = FakeThings(mocker, [heading('other', 'Phase 1', project='elsewhere')])
    fake_run(mocker, effect=lambda t: db.headings.append(heading('new', t)))
    assert (await call())['status'] == 'created'


async def test_preflight_problem_is_reported_and_nothing_runs(mocker):
    FakeThings(mocker)
    mocker.patch.object(heading_shortcut, 'preflight_error', return_value='Shortcut not installed.')
    run = fake_run(mocker)
    assert await call() == {'status': 'error', 'message': 'Shortcut not installed.'}
    run.assert_not_called()


async def test_shortcut_error_output_with_exit_zero_is_an_error(mocker, preflight_ok):
    FakeThings(mocker)
    fake_run(mocker, {"output": "ERROR: project not found"})
    result = await call()
    assert result['status'] == 'error' and 'project not found' in result['message']


async def test_shortcut_nonzero_exit_without_heading_is_unverified(mocker, preflight_ok):
    FakeThings(mocker)
    fake_run(mocker, {"exit": 1, "output": None, "stderr": "There was a problem"})
    result = await call()
    assert result['status'] == 'unverified' and 'There was a problem' in result['message']


async def test_shortcut_nonzero_exit_but_heading_appeared_is_created(mocker, preflight_ok):
    db = FakeThings(mocker)
    fake_run(mocker, {"exit": 1, "output": None}, effect=lambda t: db.headings.append(heading('new', t)))
    assert (await call())['status'] == 'created'


async def test_heading_that_appears_late_is_found_by_polling(mocker, preflight_ok):
    db = FakeThings(mocker)
    fake_run(mocker)
    mocker.patch.object(server, 'READ_BACK_TIMEOUT_S', 1.0)
    reads = {'n': 0}
    plain = db.tasks

    def late(type=None, project=None):
        reads['n'] += 1
        if reads['n'] == 7:
            db.headings.append(heading('new', 'Phase 1'))
        return plain(type=type, project=project)
    mocker.patch('things.tasks', side_effect=late)
    assert (await call())['status'] == 'created'
    assert reads['n'] > 7


async def test_title_is_stripped_before_checks_and_run(mocker, preflight_ok):
    db = FakeThings(mocker)
    run = fake_run(mocker, effect=lambda t: db.headings.append(heading('new', t)))
    assert (await call(title='  Phase 1 '))['heading'] == {'uuid': 'new', 'title': 'Phase 1'}
    run.assert_called_once_with('proj', 'Phase 1')
    assert (await call(title=' Phase 1  '))['status'] == 'error'


async def test_success_claimed_by_shortcut_but_no_heading_is_unverified(mocker, preflight_ok):
    FakeThings(mocker)
    fake_run(mocker)
    assert (await call())['status'] == 'unverified'


async def test_timeout_without_heading_is_unverified(mocker, preflight_ok):
    FakeThings(mocker)
    fake_run(mocker, {"exit": None, "output": None, "timed_out": True})
    result = await call()
    assert result['status'] == 'unverified' and 'get_headings' in result['message']


async def test_timeout_but_heading_appeared_is_created(mocker, preflight_ok):
    db = FakeThings(mocker)
    fake_run(mocker, {"exit": None, "output": None, "timed_out": True},
             effect=lambda t: db.headings.append(heading('new', t)))
    assert (await call())['status'] == 'created'


async def test_heading_in_wrong_project_is_reported(mocker, preflight_ok):
    db = FakeThings(mocker)
    fake_run(mocker, effect=lambda t: db.headings.append(heading('stray', t, project='elsewhere')))
    result = await call()
    assert result['status'] == 'wrong_project'
    assert result['headings'] == [{'uuid': 'stray', 'title': 'Phase 1', 'project_uuid': 'elsewhere'}]


async def test_created_even_if_same_title_appears_elsewhere(mocker, preflight_ok):
    db = FakeThings(mocker)
    fake_run(mocker, effect=lambda t: db.headings.extend(
        [heading('new', t), heading('other', t, project='elsewhere')]))
    result = await call()
    assert result['status'] == 'created' and result['heading']['uuid'] == 'new'
    assert [h['uuid'] for h in result['same_title_elsewhere']] == ['other']


async def test_two_new_headings_are_not_reported_as_created(mocker, preflight_ok):
    db = FakeThings(mocker)
    fake_run(mocker, effect=lambda t: db.headings.extend([heading('a', t), heading('b', t)]))
    assert (await call())['status'] == 'unverified'


# --- heading_shortcut helpers -------------------------------------------------

def patch_env(mocker, macos=(27, 2), things_v=(3, 25), cli='/usr/bin/shortcuts', listed='Things MCP Create Heading\nOther\n'):
    mocker.patch.object(heading_shortcut, 'macos_version', return_value=macos)
    mocker.patch.object(heading_shortcut, 'things_version', return_value=things_v)
    mocker.patch.object(heading_shortcut, 'shortcuts_cli', return_value=cli)
    return mocker.patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, stdout=listed, stderr=''))


def test_preflight_ok(mocker):
    patch_env(mocker)
    assert heading_shortcut.preflight_error() is None


@pytest.mark.parametrize('kwargs, expected', [
    ({'macos': (13, 6)}, 'macOS 14'),
    ({'things_v': None}, 'was not found'),
    ({'things_v': ()}, 'was not found'),
    ({'things_v': (3, 16, 4)}, 'Things 3.17'),
    ({'cli': None}, "'shortcuts' command"),
    ({'listed': 'Other\nThings MCP Create Heading 2\n'}, 'is not installed'),
])
def test_preflight_errors(mocker, kwargs, expected):
    patch_env(mocker, **kwargs)
    assert expected in heading_shortcut.preflight_error()


def test_run_passes_json_file_and_cleans_up(mocker):
    seen = {}

    def run(cmd, **kwargs):
        seen['cmd'] = cmd
        inp, outp = cmd[cmd.index('--input-path') + 1], cmd[cmd.index('--output-path') + 1]
        with open(inp, encoding='utf-8') as f:
            seen['payload'] = json.load(f)
        with open(outp, 'w', encoding='utf-8') as f:
            f.write('OK\n')
        seen['paths'] = (inp, outp)
        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')
    mocker.patch('subprocess.run', side_effect=run)
    result = heading_shortcut.run_create_heading('proj', 'Ünï "q" 🎯')
    assert result == {'exit': 0, 'output': 'OK', 'stderr': '', 'timed_out': False}
    assert seen['payload'] == {'project_id': 'proj', 'title': 'Ünï "q" 🎯'}
    assert seen['cmd'][1:3] == ['run', heading_shortcut.SHORTCUT_NAME]
    assert not any(os.path.exists(p) for p in seen['paths'])


def test_preflight_when_listing_fails(mocker):
    patch_env(mocker).side_effect = subprocess.TimeoutExpired('shortcuts', 1)
    assert 'Could not list' in heading_shortcut.preflight_error()


def test_preflight_when_list_exits_nonzero(mocker):
    patch_env(mocker).return_value = subprocess.CompletedProcess([], 1, stdout='Things MCP Create Heading\n', stderr='')
    assert 'is not installed' in heading_shortcut.preflight_error()


def test_run_oserror_is_reported(mocker):
    mocker.patch('subprocess.run', side_effect=OSError('no such file'))
    result = heading_shortcut.run_create_heading('proj', 'T')
    assert result['exit'] == 1 and 'no such file' in result['stderr'] and not result['timed_out']


@pytest.mark.parametrize('value, expected', [(None, 45.0), ('20', 20.0), ('60s', 45.0), ('', 45.0),
                                             ('nan', 45.0), ('inf', 45.0), ('0', 45.0), ('-5', 45.0)])
def test_run_timeout_setting_never_raises(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv('THINGS_MCP_HEADING_TIMEOUT', raising=False)
    else:
        monkeypatch.setenv('THINGS_MCP_HEADING_TIMEOUT', value)
    assert heading_shortcut.run_timeout() == expected


@pytest.mark.parametrize('text, expected', [('3.25', (3, 25)), ('3.17.2b1', (3, 17, 2)), ('', ()), (None, ()),
                                            ('3.21beta', (3, 21))])
def test_version_tuple(text, expected):
    assert heading_shortcut._version_tuple(text) == expected


def test_run_timeout_is_reported(mocker):
    mocker.patch('subprocess.run', side_effect=subprocess.TimeoutExpired('shortcuts', 1))
    result = heading_shortcut.run_create_heading('proj', 'T', timeout=1)
    assert result['timed_out'] is True and result['exit'] is None and result['output'] is None
