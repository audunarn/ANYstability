# Training BULKER

This optional teaching reference is separate from the analytical box and the
geometry provider gates. It does not admit a production ship or a stability
criterion. See Henri Rautomäki (2022), Onboard-NAPA appendices for
[ore](https://www.theseus.fi/bitstream/handle/10024/786787/Rautomaki_Henri.pdf?isAllowed=y&sequence=2#page=62)
and [grain](https://www.theseus.fi/bitstream/handle/10024/786787/Rautomaki_Henri.pdf?isAllowed=y&sequence=2#page=73).
The name denotes the training example. No particular real ship is identified.

```python
from anystability.reference.bulker import load, calculate

study = load("ore", ballast_fractions=(0.25, 0, 0, 0, 0, 0))
preview = calculate(study, allow_reference=True)
```

## Variable arrangements

The optional `layout` argument contains the ordered holds, tanks and fixed loads.
Each group has up to 64 entries. Zero-based preset IDs preserve the original
component definitions after other entries are removed. ID 0 in the fixed
group is the structural lightship and must remain first. Custom boxes use
`(name, x, y, bottom, length, width, height)` in metres. Custom point masses
use `(name, x, y, z, kg)`. Hold masses and tank fractions follow the selected
order. Only the active ledger changes. Published and replay values remain
the preset references.

```python
study = load("grain", [100000], [.5], layout=(
    [("Cargo", 96, 0, 2, 10, 6, 4)],
    [("Tank", 96, 0, 0, 10, 4, 2)],
    [0, ("Equipment", 80, 1, 18, 25000)],
))
```

The owner checks individual custom boxes against the hull. It does not
check space conflicts between compartments. Empty groups and non-equilibrating
loads can be edited. Calculation may refuse them at the existing model limits.

## Three comparisons

1. The published NAPA references stay fixed. All masses are converted to kg
   and angles to radians in the API.
2. The replay uses the reported aggregate cargo plus lightship, stores and five
   liquid groups. Corrected GM uses the reported KM of 13.76 m and deducts
   the free-surface moments divided by total mass once. The results are
   7.4323 m and 3.1455 m. This checks arithmetic only.
3. The interactive model uses all five individual hold entries. Grain sums to
   52,700.99 t, compared with 52,700 t in the summary. The ore rows give a
   cargo KG of 4.884 m compared with 4.78 m. The extracted rows may contain
   transcription differences. Neither row values nor totals were fitted.
   The model uses its own hull, so its GM will also differ.

Holds 1–5 run forward to aft. Each input can vary from empty to its own
preset mass. Centre positions are affine functions of volume through the
two reported load points, extrapolated toward empty below the ore volume.
This is a schematic loading model without hold calibration or cargo shift.
Ballast fractions run aft double bottom P/S, forward double bottom P/S,
then wing P/S. The six rectangular tanks are illustrative. Each slack tank
adds rho times length times breadth cubed divided by 12 to the transverse
free-surface moment. Full and empty tanks contribute zero. Treating free
surface as a constant virtual KG rise in all attitudes is an approximation.

## Analytical balance

The assumed vertical-sided prism is 193 m long, 32 m wide and 19.5 m deep,
with 28 m linear tapers to points at both ends. Density is 1,020 kg/m³.
The longitudinal datum is the aft end. Local X is measured from midships,
Y is positive to port. Positive roll raises port and positive trim angle
raises the bow. The reported forward trim in metres is forward minus aft
draught and thus has the opposite sign from the trim angle.

For waterline z = d + aX + bY, volume V = area times d. With L and T
equal to the pitch and roll waterplane moments of area divided by V,
the buoyancy centre relative to midships and baseline is
(aL, bT, d/2 + u), where u = (La² + Tb²)/2. The two balance equations
follow from G and B lying on the same vertical. Solve the shared scalar
rise by bisection and refuse nonpositive upright GM, deck immersion or keel
emergence. The GZ samples give the transverse horizontal G minus B at fixed
trim and displacement, using the same virtual KG. Samples are one degree
apart and stop at the valid prism boundary or 60°. They do not establish
a continuous maximum or compliance, and do not include downflooding,
grain shift, sloshing, longitudinal strength or a calibrated hull.

## Estimated inertia for wave response

`loading_inertia(study, allow_reference=True)` returns the full dry inertia
tensor at the actual CG in kg m², the three body-axis radii in m and each
load's contribution about that same CG. For component mass m and displacement
d from loaded CG, add its centroidal tensor plus m (|d|² I − d dᵀ).
Each displayed radius is sqrt(Iii / total mass). These are not principal
radii when the tensor has nonzero off-diagonal entries.

* Lightship is distributed throughout the assumed prism. Its density varies
  as (1 + ax)(1 + bz) with x and z measured from the geometric centre.
  Each coefficient is the desired centroid shift divided by the corresponding
  uniform second moment per unit mass. Symmetry preserves the raw diagonal
  second moments. Subtract squared shifts to get centroidal variances.
* Each hold is an equivalent uniform rectangular prism 26 m wide. Its plan
  area is the change in volume between the two load points divided by twice
  their change in vertical CG. At each edit, height equals volume divided by
  that area. This reproduces the assumed affine height law. The equivalent
  shapes are inertia approximations, not a fitted compartment arrangement.
* Ballast uses the occupied rectangular volume at the selected fill. Stores
  and service liquid groups have point masses at their listed centres.
  All liquid is frozen for dry inertia. Free-surface moments affect the
  restoring model only. Water added mass remains with ANYhydro.

The source does not establish structural mass distribution or measured
inertia. The two teaching estimates should not be applied to a real ship.
The module performs no BEM, imports no GUI code and writes no study files.

### Display geometry

`study.arrangement` supplies hull projections in vessel metres and two
collections of equivalent boxes. The profile uses x and z, the plan x and y.
Each box carries the current load centroid, reference dimensions, fraction
and occupied height. The bottom is the current vertical centre minus half
the occupied height. Cargo fractions refer to full grain volume. Some
equivalent boxes overlap because their dimensions reproduce mass moments.
Draw them as schematic mass envelopes only. The inertia calculation and
display geometry share one box calculation.
