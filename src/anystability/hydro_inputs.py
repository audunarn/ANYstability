"""Neutral, SI loading and small-angle diagnostics. No geometry queries."""
from math import fsum, hypot, isclose, sqrt

from .domain import LoadingCondition, MassItem
from .loading import aggregate_mass
from .validation import invalid, real, vector


def floating_mass(volume_m3, cb_m, density_kg_m3):
    """Free equilibrium in calm water, no other vertical forces or moments."""
    v = real(volume_m3, "volume", positive=True)
    rho = real(density_kg_m3, "density", positive=True)
    x, y, _ = vector(cb_m, "CB")
    return dict(mass_kg=real(v*rho, "mass", positive=True), cg_xy_m=[x, y])


def box_loading(rows):
    """Mass and principal radii of user-defined axis-aligned uniform masses.

    Each row is mass, centroid xyz and full lengths xyz. A zero size
    represents a concentrated dimension. Never infer weights from hull shape.
    """
    items, dims = [], []
    for i, row in enumerate(rows):
        if len(row) != 7:
            invalid("Expected mass, centre x/y/z and length/width/height")
        key = str(i+1)
        items.append(MassItem(key, row[0], tuple(row[1:4]), "uniform box", (key,)))
        dims.append([real(x, "size", nonnegative=True) for x in row[4:]])
    summary = aggregate_mass(LoadingCondition("hydro", "Mass input", tuple(items)))
    m, cg = summary.mass_kg, summary.cg_body_m
    offsets = [[x-y for x, y in zip(item.cg_body_m, cg)] for item in items]
    variances = [fsum(item.mass_kg/m*(off[j]**2+dim[j]**2/12)
                      for item, off, dim in zip(items, offsets, dims)) for j in range(3)]
    for j, k in ((0, 1), (1, 2), (0, 2)):
        cov = fsum(item.mass_kg/m*off[j]*off[k] for item, off in zip(items, offsets))
        if abs(cov) > 1.e-12*max(variances):
            invalid("Products of inertia require a full inertia matrix. Use a general-body model.")
    if sum(value > 0 for value in variances) < 2:
        invalid("A point or line has a zero radius. Enter actual component dimensions and positions.")
    radii = [real(sqrt(fsum(v for k, v in enumerate(variances) if k != j)),
                  "radius", positive=True) for j in range(3)]
    return dict(mass_kg=m, cg_m=list(cg), radii_m=radii)


def restoring_check(matrix_si, mass_kg, gravity):
    """Free-heave roll/pitch restoring at the supplied datum, per unit weight.

    K acts on [heave, roll, pitch] in m and radians and includes weight.
    Eliminating heave gives the static reduced matrix. Its eigenvalues do
    not establish equilibrium, finite-angle stability or rule compliance.
    """
    weight = real(real(mass_kg, "mass", positive=True)*real(gravity, "g", positive=True),
                  "weight", positive=True)
    if len(matrix_si) != 3:
        invalid("Expected a heave, roll and pitch restoring matrix")
    k = [vector(row, "stiffness") for row in matrix_si]
    if k[0][0] <= 0 or any(not isclose(k[i][j], k[j][i], rel_tol=1e-9, abs_tol=1e-8)
                           for i in range(3) for j in range(i)):
        invalid("Positive heave stiffness and a symmetric hydrostatic matrix are required")
    def reduced(i, j):
        return real((k[i][j]-k[i][0]*k[0][j]/k[0][0])/weight, "reduced stiffness")
    x, y, xy = reduced(1, 1), reduced(2, 2), reduced(1, 2)
    low = real((x+y-hypot(x-y, 2*xy))/2, "least restoring")
    return dict(roll_m=x, pitch_m=y, coupling_m=xy, least_m=low)
