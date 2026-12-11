# Location inputs

Lyra metrics evaluate selections of places and features. A selection can carry the relationships through which its members were chosen.

## Language

**Provider record**  
A feature identified by a location ID within a particular provider dataset. Its geometry and attributes describe that feature.

**Location input**  
The collection of distinct **provider records** supplied to one named input of a calculation, together with the **correspondences** that selected them, when applicable.

**Direct selection**  
A selection of **provider records** by their own location IDs.

**Correspondence**  
A relationship from one source location to one target location selected by an operation. Multiple sources can select the same target.

**Correspondence query**

A selection of **correspondences** between the requested source locations and the target catalog visible to the request.

**Source group**  
The targets selected for one source location by one operation. A completed **source group** can contain zero targets.

**Target selector**  
The optional part of a location operation that filters the target dataset to the candidate **provider records** for the supplied sources.

**Mapper**  
The part of a location operation that assigns target locations to each source. When the operation has a **target selector**, the mapper chooses targets from its candidates.

**Immediate source**  
The source of the last operation that produced a **location input**. In a route from districts through blocks to streets, a block is the **immediate source** of a selected street.
