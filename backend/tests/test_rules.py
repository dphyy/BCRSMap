from datetime import UTC, datetime

from bcrsmap.demo import machines
from bcrsmap.models import Hours, eligibility, fresh, open_throughout

NOW = int(datetime(2026, 12, 5, 4, tzinfo=UTC).timestamp() * 1000)


def test_fresh_fetch_cannot_hide_old_source_observation():
    observation = machines(NOW)[0].capacity
    observation.source_updated_at = NOW - 121000
    assert not fresh(observation, NOW)
    observation.source_updated_at = None
    assert not fresh(observation, NOW)
    observation.source_updated_at = NOW + 60000
    assert not fresh(observation, NOW)


def test_operating_and_capacity_have_independent_freshness():
    machine = machines(NOW)[0]
    machine.operating.fetched_at = NOW - 121000
    assert "stale" in eligibility(machine, NOW, NOW, 3)


def test_full_filling_fast_faulty_and_unknown_are_excluded():
    for state in ["full", "filling_fast", "faulty", "unknown"]:
        machine = machines(NOW)[0]
        machine.capacity.status = state
        assert eligibility(machine, NOW, NOW, 3)
    machine = machines(NOW)[0]
    machine.operating.status = "faulty"
    assert eligibility(machine, NOW, NOW, 3)


def test_return_must_finish_before_closing_including_overnight():
    machine = machines(NOW)[0]
    machine.hours = Hours(open=22 * 60, close=2 * 60)
    arrival = int(datetime(2026, 12, 5, 17, 55, tzinfo=UTC).timestamp() * 1000)
    assert open_throughout(machine, arrival, 3)
    assert not open_throughout(machine, arrival + 4 * 60000, 3)
    machine.hours = "unknown"
    assert not open_throughout(machine, arrival, 3)
