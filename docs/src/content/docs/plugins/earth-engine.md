---
title: Use Earth Engine in metrics
description: Configure an Earth Engine resource, consume it in a metric, and manage credentials and process state safely.
contentType: How-to
sidebar: { label: "Use Earth Engine in metrics" }
---

Wrap Google Earth Engine access in a `BaseIO` resource so credentials stay in deployment configuration and client initialization happens only during execution. Add `earthengine-api` to your plugin’s `pyproject.toml` dependencies when importing `ee`, and depend on `lyra[earth-engine]` if you also use the `lyra.utils.ee` helpers.

## Define the Earth Engine resource

Declare a configuration model for the Earth Engine project:

```python
import ee
import geopandas as gpd
import pandas as pd
from pydantic import Field

from lyra.sdk import BaseIO, IOConfig
from lyra.utils.ee import reduce_ee_image_over_gdf


class EarthEngineSettings(IOConfig):
    project: str = Field(min_length=1)
```

Subclass `BaseIO[EarthEngineSettings]` to declare `service_account_json` in `secret_names`, initialize `ee` in `setup()`, reset it in `close()`, and wrap requests inside `with self.operation("read"):`:

```python {2-3,15}
class EarthEngineIO(BaseIO[EarthEngineSettings]):
    config_model = EarthEngineSettings
    secret_names = ("service_account_json",)

    def setup(self) -> None:
        creds = ee.ServiceAccountCredentials(
            key_data=self.secrets["service_account_json"]
        )
        ee.Initialize(creds, project=self.config.project)

    def close(self) -> None:
        ee.Reset()

    def mean_elevation(self, regions: gpd.GeoDataFrame) -> pd.Series:
        with self.operation("read"):
            img = ee.Image("USGS/SRTMGL1_003").select("elevation")
            return reduce_ee_image_over_gdf(
                regions, img, reducer=ee.Reducer.mean(), scale=30
            )
```

Keep imports, factories, and plugin inspection free of `ee.Initialize()` calls or credential reads so operators and tests can inspect your plugin without credentials.

## Use the resource in a metric

Declare the Earth Engine dataset in `origins`, request the resource through `Annotated[EarthEngineIO, Resource("elevation")]`, and register both the metric and resource in `PluginDefinition`:

```python {17-22}
from typing import Annotated

import pandera.pandas as pa
from lyra.sdk import (
    LocationDependency,
    Origin,
    PluginDefinition,
    Resource,
    metric,
)

ELEVATION = pa.DataFrameSchema(
    {
        "region_id": pa.Column(
            str, description="Region ID.", metadata={"unit": None}
        ),
        "mean_elevation_m": pa.Column(
            "Float64",
            nullable=True,
            description="Mean elevation over the region.",
            metadata={"unit": "m"},
        ),
    },
    strict=True,
)
```

Attach `@metric` directly to the handler and register the resource under `"elevation"`:

```python {5,11,13,21}
@metric(
    code_revision="1",
    name="region_elevation",
    description="Mean SRTM elevation (30 m resolution) per selected region.",
    origins=(Origin(id="USGS/SRTMGL1_003", revision="2000"),),
    inputs={"regions": LocationDependency(provider="analysis_regions")},
    outputs={"elevation": ELEVATION},
)
def region_elevation(
    regions: gpd.GeoDataFrame,
    earth_engine: Annotated[EarthEngineIO, Resource("elevation")],
) -> pd.DataFrame:
    values = earth_engine.mean_elevation(regions)
    return pd.DataFrame(
        {"region_id": regions["location_id"], "mean_elevation_m": values}
    )


plugin = PluginDefinition(
    metrics=[region_elevation],
    resources={"elevation": EarthEngineIO},
)
```

Update the [origin revision](../location-providers/#define-revision-coverage) whenever the underlying Earth Engine asset or collection release changes.

## Configure credentials and run locally

Store the project ID and service account secret reference in [named resource configuration](../../operate/configuration/#configure-plugin-resources) rather than in metric parameters. In `lyra.toml` using TOML, bind the file or environment variable:

```toml
[resources.elevation.config]
project = "your_project_id_here"

[resources.elevation.secrets.service_account_json]
file = "/lyra_data/secrets/elevation.json"
```

Mount the credential file read-only on workers that execute Earth Engine metrics, and grant the service account read access to the required assets. For local execution, pass the matching `ResourceConfig` and `SecretReference` to `LocalRunner.from_definitions(..., resource_config=...)`, or pass a fake subclass in `resource_overrides` for offline tests.

Lyra initializes `EarthEngineIO` when execution needs it and runs `close()` when the session finishes, including after setup failures.

## Coordinate process state and reduction helpers

Because `earthengine-api` keeps global process-wide authentication state, `EarthEngineIO` supports one active configuration per worker process. Creating separate resource registrations does not isolate `ee` state, so share one registered resource class across metrics in the same process.

The helper `lyra.utils.ee.reduce_ee_image_over_gdf()` reprojects a copy of your input `GeoDataFrame` to `EPSG:4326` and accepts `scale` as the reduction resolution in meters. Preserve your workflow’s established dataset, reducer, and spatial resolution in the resource method.
