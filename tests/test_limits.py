from datetime import datetime, timezone
from importlib.machinery import SourceFileLoader
import importlib.util
import json
from pathlib import Path

import pytest


PATH = Path(__file__).resolve().parents[1] / 'Shell/limits'
loader = SourceFileLoader('limits', str(PATH))
module = importlib.util.module_from_spec(importlib.util.spec_from_loader('limits', loader))
loader.exec_module(module)
NOW = datetime(2026, 12, 23, 16, tzinfo=timezone.utc)


def when(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)


@pytest.mark.parametrize('separator', [' at ', ', '])
def test_claude_reads_each_window_as_percent_left(separator):
    rows = module.parse_claude(
        'Current session: 1% used · 1h 40m of 5h · resets Dec 24' + separator + '12:40am (Asia/Kolkata)\n'
        'Current week (all models): 32% used · day 7 of 7 · resets Dec 24' + separator + '5pm (Asia/Kolkata)\n'
        'Current week (Fable): 19% used\n'
        '  74%  Start fresh when you switch tasks\n', NOW)
    assert [(r['provider'], r['window'], r['left_percent']) for r in rows] == [
        ('Claude', '5-hour', 99), ('Claude', 'weekly', 68), ('Claude (Fable)', 'weekly', 81)]
    assert when(rows[0]['resets_at']) == datetime(2026, 12, 23, 19, 10, tzinfo=timezone.utc)
    assert when(rows[1]['resets_at']) == datetime(2026, 12, 24, 11, 30, tzinfo=timezone.utc)
    assert rows[2]['resets_at'] is None


def test_claude_reset_crosses_the_new_year():
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    assert module.claude_reset('Jan 2 at 5:30pm', 'UTC', now).year == 2027


def test_claude_wording_change_is_an_error_not_a_number():
    with pytest.raises(module.LimitsError):
        module.parse_claude('Session usage is 10 percent', NOW)


def test_codex_reads_windows_and_free_reset():
    rows, notes = module.parse_codex({
        'rateLimits': {},
        'rateLimitsByLimitId': {'codex': {
            'primary': {'usedPercent': 30, 'windowDurationMins': 10080, 'resetsAt': 1798385946},
            'secondary': None}},
        'rateLimitResetCredits': {'credits': [
            {'status': 'available', 'expiresAt': 1798265811}, {'status': 'redeemed'}]}})
    assert [(r['provider'], r['window'], r['left_percent']) for r in rows] == [('Codex', 'weekly', 70)]
    assert when(rows[0]['resets_at']).timestamp() == 1798385946
    assert len(notes) == 1


def test_antigravity_separates_pools_and_skips_unknown_quota():
    text = json.dumps({'command': {'data': {'groups': [
        {'name': 'Gemini Models', 'buckets': [
            {'window': 'weekly', 'remaining_fraction': 0.786, 'reset_time': '2026-12-24T14:21:37Z'},
            {'window': '5h'}]},
        {'name': 'Claude and GPT models', 'buckets': [{'window': '5h', 'remaining_fraction': 0}]}]}}})
    rows = module.parse_antigravity('Antigravity', text)
    assert [(r['provider'], r['window'], r['left_percent']) for r in rows] == [
        ('Antigravity (Gemini)', 'weekly', 78.6), ('Antigravity (Claude and GPT)', '5-hour', 0)]


def test_cursor_window_comes_from_the_billing_cycle():
    rows = module.parse_cursor({'billingCycleStart': '1797830894742', 'billingCycleEnd': '1798435694742',
                                'planUsage': {'totalPercentUsed': 66.9}})
    assert [(r['provider'], r['window'], r['left_percent']) for r in rows] == [('Cursor', 'weekly', 33.1)]


def test_one_failing_provider_keeps_its_reason_and_hides_unexpected_details():
    def expired():
        raise module.LimitsError('login expired')

    def broken():
        raise KeyError('secret-value')

    assert module.read('Cursor', expired)[2] == {'provider': 'Cursor', 'error': 'login expired'}
    assert 'secret-value' not in module.read('Codex', broken)[2]['error']


def test_render_shows_failures_next_to_limits():
    text = module.render({'checked_at': NOW.isoformat(), 'notes': [],
                          'limits': [module.row('Codex', 'weekly', 70, NOW)],
                          'errors': [{'provider': 'Cursor', 'error': 'login expired'}]})
    assert '70%' in text
    assert "couldn't read: login expired" in text
