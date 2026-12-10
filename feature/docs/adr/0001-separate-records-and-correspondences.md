# Carry unique records and source groups together

Lyra will give metrics and operation sources one record per distinct target and carry the immediate operation’s read-only source-to-target mapping alongside those records. A road shared by many blocks costs one geometry row per input, and per-location cache reuse and saved-input readers retain each block’s selection, including empty groups.

In a chained operation, the source can already carry relationships from the preceding operation. A mapper receives its candidate targets as a plain GeoDataFrame because the mapper itself assigns those targets to sources.
