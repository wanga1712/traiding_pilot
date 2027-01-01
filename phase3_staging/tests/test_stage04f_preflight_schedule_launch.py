import importlib.util
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SCRIPT = Path(__file__).parents[1] / 'scripts' / 'launch_expanded_entry_after_preflight_v1.py'
spec = importlib.util.spec_from_file_location('launch_after_preflight', SCRIPT)
launch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launch)


def test_stale_pause_clears_only_inside_active_moscow_window():
    zone = ZoneInfo('Europe/Moscow')
    assert not launch.schedule_pause_should_clear(datetime(2027, 1, 1, 6, 49, 59, tzinfo=zone))
    assert launch.schedule_pause_should_clear(datetime(2027, 1, 1, 6, 50, 0, tzinfo=zone))
    assert launch.schedule_pause_should_clear(datetime(2027, 1, 1, 22, 54, 59, tzinfo=zone))
    assert not launch.schedule_pause_should_clear(datetime(2027, 1, 1, 22, 55, 0, tzinfo=zone))
