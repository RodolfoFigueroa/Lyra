"""Expose bundled GeoParquet city collections through managed providers."""

from city_example.data import CITY_REVISION
from city_example.schemas import BLOCK_SCHEMA, BLOCKS, STREET_SCHEMA, STREETS
from lyra.sdk import Origin, ParquetLocationProvider

CITY_ORIGIN = Origin(id="example-city", revision=CITY_REVISION)


# docs:start provider
class CityStreetProvider(ParquetLocationProvider):
    """Expose the bundled street geometry and condition observations."""

    id = STREETS
    code_revision = "1"
    origins = (CITY_ORIGIN,)
    schema = STREET_SCHEMA


# docs:end provider


# docs:start block_provider
class CityBlockProvider(ParquetLocationProvider):
    """Expose the bundled block boundaries."""

    id = BLOCKS
    code_revision = "1"
    origins = (CITY_ORIGIN,)
    schema = BLOCK_SCHEMA


# docs:end block_provider
