---
title: Output column units
description: Choose a Pint unit expression for each output column and look up how Lyra serializes it in JSON.
contentType: Reference
sidebar: { label: "Output column units" }
---

Declare a `unit` entry in every output column’s Pandera metadata. Supply a valid Pint unit string for physical measurements, `"dimensionless"` for unitless ratios or scales, or `None` for identifiers and labels.

## Unit expressions in Python and JSON

Choose unit expressions from [Pint’s default registry](https://pint.readthedocs.io/en/stable/getting/tutorial.html#initializing-a-registry). For example, `metadata={"unit": "km"}` serializes as `"kilometer"` in JSON while keeping column values and dtypes unchanged (`2.5` remains 2.5 kilometers):

| Python unit | JSON unit | Example measurement |
| --- | --- | --- |
| `"km"` | `"kilometer"` | Street length in kilometers |
| `"m**2"` | `"meter ** 2"` | Plot area in square meters |
| `"count/km**2"` | `"count / kilometer ** 2"` | Dwellings per square kilometer |
| `"%"` | `"percent"` | A share of 50 percent |
| `"degC"` | `"degree_Celsius"` | A temperature of 18 degrees Celsius |

For counts and densities, name the counted entity in the column’s `description`. Lyra requires the `unit` key on every declared column and rejects blank or unrecognized unit strings at registration.

## When to use `None` or `"dimensionless"`

Use `None` when a column identifies or labels a record rather than measuring a quantity (for example, a street ID such as `"street-1"` or `1042`). Lyra serializes `None` as `null` in JSON.

Use `"dimensionless"` for quantities whose units cancel or that use a unitless scale, such as an allocation weight of `0.25` representing one quarter of a street’s length. For scores, explain what higher and lower values mean in `description` and enforce bounds with [Pandera column checks](../../plugins/outputs/#declare-a-model).
