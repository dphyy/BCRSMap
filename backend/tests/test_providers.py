import pytest
from bcrsmap.demo import PLACES, machines
from bcrsmap.models import ProviderError, now_ms
from bcrsmap.providers import parse_machines, parse_route


def test_missing_source_timestamp_is_preserved_as_unknown():
    raw = machines()[0].model_dump()
    raw["operating"]["source_updated_at"] = None
    parsed = parse_machines({"machines": [raw]}, now_ms())[0]
    assert parsed.operating.source_updated_at is None
    assert parsed.source == "live"


def test_duplicate_ids_rejected():
    raw = machines()[0].model_dump()
    with pytest.raises(ProviderError):
        parse_machines({"machines": [raw, raw]}, now_ms())


def test_transit_initial_wait_is_included_and_modes_filtered():
    departure = now_ms()
    raw = {
        "plan": {
            "itineraries": [
                {
                    "endTime": departure + 600000,
                    "legs": [
                        {
                            "mode": "BUS",
                            "startTime": departure + 300000,
                            "endTime": departure + 600000,
                            "distance": 1000,
                            "from": {"lat": 1.3048, "lon": 103.8318, "name": "A"},
                            "to": {"lat": 1.2839, "lon": 103.8515, "name": "B"},
                            "routeShortName": "167",
                        }
                    ],
                }
            ]
        }
    }
    result = parse_route(raw, PLACES[0], PLACES[1], "bus", departure)
    assert result.arrival - result.departure == 600000
    with pytest.raises(ProviderError):
        parse_route(raw, PLACES[0], PLACES[1], "rail", departure)


def test_malformed_provider_response_is_rejected():
    with pytest.raises(ProviderError):
        parse_route(
            {"plan": {"itineraries": [{"oops": True}]}}, PLACES[0], PLACES[1], "mixed", now_ms()
        )
