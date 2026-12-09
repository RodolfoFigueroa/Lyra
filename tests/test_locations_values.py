from typing import Any

import pytest
from pyproj.exceptions import CRSError

from lyra.contracts.locations import LocationSelection
from test_support.location_helpers import stored_locations
from tests.geometry_fixtures import VALUE_GEOMETRIES as GEOMETRIES


def payload() -> dict[str, Any]:
    return {
        "collection": "example:stations",
        "unit_type": "sensor",
        "crs": {"type": "name", "properties": {"name": "EPSG:27700"}},
        "features": [
            {
                "type": "Feature",
                "id": f"00{index}",
                "geometry": {"type": kind, "coordinates": coordinates},
                "properties": {
                    "label": "sensor",
                    "count": 1,
                    "reading": 2.5,
                    "active": True,
                    "missing": None,
                    "day": "2026-10-29",
                    "timestamp": "2026-10-29T12:00:00+00:00",
                },
            }
            for index, (kind, coordinates) in enumerate(GEOMETRIES.items())
        ],
    }


def test_order_scope_properties_and_geometries_round_trip() -> None:
    original = payload()
    value = stored_locations(original)
    assert value["id"].tolist() == [feature["id"] for feature in original["features"]]
    list(value["id"].tolist()).reverse()
    assert value["id"].tolist()[0] == "000"


def test_empty_values_and_selections_retain_scope() -> None:
    original = payload() | {"features": []}
    value = stored_locations(original)
    assert value["id"].tolist() == []
    selection = LocationSelection(provider=str(original["collection"]), ids=[])
    assert selection.ids == []


@pytest.mark.parametrize("identifier", [1, True, b"id", "", None])
def test_invalid_ids(identifier: object) -> None:
    original = payload()
    original["features"][0]["id"] = identifier
    with pytest.raises(ValueError, match="id"):
        stored_locations(original)


def test_duplicate_ids() -> None:
    original = payload()
    original["features"][1]["id"] = original["features"][0]["id"]
    with pytest.raises(ValueError, match="unique"):
        stored_locations(original)


@pytest.mark.parametrize("name", ["", "EPSG:999999999", "unknown-crs"])
def test_unknown_crs(name: str) -> None:
    original = payload()
    original["crs"]["properties"]["name"] = name
    with pytest.raises((ValueError, CRSError), match=r"CRS|projection"):
        stored_locations(original)


@pytest.mark.parametrize("value", [[], {}, b"bytes", float("inf")])
def test_unsupported_native_properties(value: object) -> None:
    original = payload()
    original["features"] = original["features"][:1]
    original["features"][0]["properties"] = {"reading": value}
    with pytest.raises(ValueError, match=r"Unsupported|infinity"):
        stored_locations(original)


def test_topology_orientation_and_coordinate_ranges_are_plugin_owned() -> None:
    original = payload()
    original["features"][0]["geometry"] = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [2000, 2000], [0, 2000], [2000, 0], [0, 0]]],
    }
    value = stored_locations(original)
    assert not value.geometry.iloc[0].is_valid
    assert value.geometry.iloc[0].bounds == (0, 0, 2000, 2000)
