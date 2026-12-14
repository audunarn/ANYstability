"""Opt-in five-hold teaching model. SI internally, no production geometry.

Henri Rautomäki (2022), appendices 1–2. The rounded hold entries and
aggregate cargo totals are independent evidence. See docs/training_bulker.md.
"""
from dataclasses import dataclass
from math import atan, cos, fsum, radians, sin, sqrt, tan

from ..errors import ErrorCode, StabilityError
from ..validation import invalid, real


@dataclass(frozen=True)
class Load:
    name: str
    kg: float
    x: float
    y: float
    z: float
    fsm_kg_m: float = 0.0


@dataclass(frozen=True)
class Condition:
    holds: tuple[float, ...]
    fuel: Load
    cargo: Load
    displacement: float
    lcg: float
    kg_height: float
    draft: float
    forward_trim: float
    heel: float
    gm: float
    peak: float
    peak_angle: float
    density: float


# Individual and aggregate figures are deliberately kept separate.
ORE = Condition((11e6, 11e6, 10e6, 10e6, 10e6),
                Load("Heavy fuel", 1877200, 47, -.49, 16.14, 1832800),
                Load("Cargo", 52e6, 102.60, 0, 4.78),
                65573300, 96.58, 6.28, 12.57, .32, radians(.31),
                7.429, 5.149, radians(57.299), 2400)
GRAIN = Condition((9571000, 11281000, 10701000, 10701000, 10446990),
                  Load("Heavy fuel", 112700, 70.61, 13.49, 15.61, 120800),
                  Load("Cargo", 52.7e6, 100.61, 0, 10.41),
                  64508800, 96.41, 10.59, 12.38, .11, radians(.04),
                  3.148, 1.927, radians(43.821), 735.8)
_FIXED = (
    Load("Lightship", 10820300, 82.93, 0, 11.26),
    Load("Stores", 70000, 70.16, 0, 20.49),
    Load("Fresh water", 395600, 3.65, 0, 15.43, 705300),
    Load("Lubricating oil", 94400, 10.50, 5.17, 8.38, 23600),
    Load("Diesel oil", 175900, 13.07, -9.71, 13.15, 166100),
    Load("Miscellaneous", 139800, 16.94, -3.27, 4.51, 233900),
)
# Ore x/z, grain x/z. Affine centre estimates versus volume.
_HOLDS = ((159.98, 5.26, 160.52, 10.58),
          (131.28, 5.00, 131.37, 10.29),
          (100.50, 4.61, 101.37, 10.29),
          (70.50, 4.38, 70.69, 10.29),
          (41.90, 5.12, 40.69, 10.70))

# Synthetic, symmetric wall-sided prism with linearly tapering ends.
LENGTH, BEAM, DEPTH, TAPER, RHO = 193., 32., 19.5, 28., 1020.
_HALF = LENGTH/2
_SHOULDER = _HALF - TAPER
_AREA = BEAM * (LENGTH - TAPER)
_I_ROLL = BEAM**3 / 12 * (2*_SHOULDER + TAPER/2)
_I_PITCH = BEAM * (_HALF**4 - _SHOULDER**4) / (6*TAPER)
# Illustrative rectangular ballast tanks. x, |y|, bottom, length, width, height
_BALLAST = (("DB aft", 60., 6., 0., 46., 10., 1.8),
            ("DB forward", 133., 6., 0., 46., 10., 1.8),
            ("Wing", 96.5, 14., 2., 60., 3., 10.))


@dataclass(frozen=True)
class Study:
    case: str
    reference: Condition
    holds: tuple[Load, ...]
    limits_kg: tuple[float, ...]
    ballast: tuple[Load, ...]
    fractions: tuple[float, ...]
    fixed: tuple[Load, ...]
    total: Load
    replay: Load
    layout: tuple

    @property
    def replay_gm(self):
        # Both loading sheets give KM rounded to 13.76 m.
        return 13.76 - self.replay.z - self.replay.fsm_kg_m/self.replay.kg

    @property
    def arrangement(self):
        """Illustrative projections and the mass envelopes at this loading."""
        cargo, tanks = _boxes(_checked(self))
        h = BEAM/2
        plan = ((0., 0.), (TAPER, h), (LENGTH-TAPER, h), (LENGTH, 0.),
                (LENGTH-TAPER, -h), (TAPER, -h))
        profile = ((0., 0.), (LENGTH, 0.), (LENGTH, DEPTH), (0., DEPTH))
        return Arrangement(plan, profile, cargo, tanks)

    @property
    def volume_ratios(self):
        """Schematic scale relative to the full-grain case, not tank calibration."""
        return tuple(h.kg/(GRAIN.holds[key]/GRAIN.density*self.reference.density
                           if type(key) is int else cap)
                     for key, h, cap in zip(self.layout[0], self.holds, self.limits_kg))

    @property
    def custom(self):
        return self.layout != _DEFAULT


def _sum(rows):
    mass = fsum(r.kg for r in rows)
    return Load("Total", mass, *(fsum(r.kg*getattr(r, k) for r in rows)/mass for k in "xyz"),
                fsum(r.fsm_kg_m for r in rows))


def _numbers(values, limits, name):
    if type(values) not in (list, tuple) or len(values) != len(limits):
        invalid(f"Expected {len(limits)} {name} values")
    result = tuple(real(v, name, nonnegative=True) for v in values)
    if any(v > cap for v, cap in zip(result, limits)):
        invalid(f"{name} exceeds capacity")
    return result


_TANKS = tuple((f"{name} {side}", x, offset, bottom, length, width, height)
               for name, x, y, bottom, length, width, height in _BALLAST
               for side, offset in (("P", y), ("S", -y)))
_DEFAULT = (tuple(range(len(_HOLDS))), tuple(range(len(_TANKS))), tuple(range(len(_FIXED)+1)))


def _layout(layout):
    """Preset IDs or (name, x, y, bottom, L, B, H) / (name, x, y, z, kg)."""
    if layout is None:
        return _DEFAULT
    if type(layout) not in (tuple, list) or len(layout) != 3:
        invalid("Expected holds, ballast and fixed loads")
    groups = []
    for kind, items in enumerate(layout):
        if type(items) not in (tuple, list) or len(items) > 64:
            invalid("Use at most 64 entries per group")
        rows = []
        for item in items:
            if type(item) is int:
                if item not in _DEFAULT[kind] or item in rows:
                    invalid("Unknown or repeated preset entry")
                rows.append(item)
                continue
            if type(item) not in (list, tuple) or len(item) != (5 if kind == 2 else 7):
                invalid("Invalid load definition")
            name = item[0]
            if (type(name) is not str or not name.strip() or not name.isprintable()
                    or len(name) > 40):
                invalid("Supply a printable name up to 40 characters")
            x, y, z = (real(v, "position") for v in item[1:4])
            dims = tuple(real(v, "size or mass", positive=True) for v in item[4:])
            if kind == 2:
                if not (0 <= x <= LENGTH and abs(y) <= BEAM/2 and 0 <= z <= 2*DEPTH
                        and dims[0] <= 1e8):
                    invalid("Point load outside the teaching model limits")
            else:
                length, width, height = dims
                span = min(x, LENGTH-x)-length/2
                if (min(dims) < .01 or z < 0 or z+height > DEPTH
                        or abs(y)+width/2 > BEAM/2*min(1., span/TAPER)):
                    invalid("Box must fit inside the tapered hull")
            rows.append((name.strip(), x, y, z, *dims))
        groups.append(tuple(rows))
    if not groups[2] or groups[2][0] != 0:
        invalid("Retain lightship as the first structural load")
    return tuple(groups)


def load(case, holds_kg=None, ballast_fractions=None, *, layout=None):
    """Build an immutable study. Preset IDs retain their own hydrostatic data."""
    if type(case) is not str or case not in ("ore", "grain"):
        invalid("Choose ore or grain")
    ref = ORE if case == "ore" else GRAIN
    keys = _layout(layout)
    limits = tuple(ref.holds[k] if type(k) is int else k[4]*k[5]*k[6]*ref.density
                   for k in keys[0])
    masses = limits if holds_kg is None else _numbers(holds_kg, limits, "cargo mass")
    n = len(keys[1])
    fills = (0.,)*n if ballast_fractions is None else _numbers(ballast_fractions, (1.,)*n, "ballast fraction")
    holds = []
    for mass, i in zip(masses, keys[0]):
        if type(i) is int:
            x0, z0, x1, z1 = _HOLDS[i]
            v0, v1 = ORE.holds[i]/ORE.density, GRAIN.holds[i]/GRAIN.density
            ratio = (mass/ref.density-v0)/(v1-v0)
            holds.append(Load(f"Hold {i+1}", mass, x0+ratio*(x1-x0), 0., z0+ratio*(z1-z0)))
        else:
            name, x, y, bottom, length, width, _ = i
            holds.append(Load(name, mass, x, y, bottom+mass/(2*length*width*ref.density)))
    tanks = []
    for key, fill in zip(keys[1], fills):
        name, x, y, bottom, length, width, height = _TANKS[key] if type(key) is int else key
        mass = RHO*length*width*height*fill
        fsm = RHO*length*width**3/12 if 0 < fill < 1 else 0.
        tanks.append(Load(name, mass, x, y, bottom+height*fill/2, fsm))
    preset = _FIXED + (ref.fuel,)
    fixed = tuple(preset[k] if type(k) is int else Load(k[0], k[4], *k[1:4]) for k in keys[2])
    rows = (*fixed, *holds, *tanks)
    if len({w.name.casefold() for w in rows}) != len(rows):
        invalid("Use a unique name for each load")
    return Study(case, ref, tuple(holds), limits, tuple(tanks), fills, fixed,
                 _sum(rows), _sum((*preset, ref.cargo)), keys)


@dataclass(frozen=True)
class Preview:
    draft: float
    forward_trim: float
    heel_rad: float
    trim_rad: float
    km: float
    gm: float
    gz: tuple[tuple[float, float], ...]  # signed heel radians and metres


def _inside(d, a, b):
    extent = max(_HALF*abs(a), _SHOULDER*abs(a)+BEAM/2*abs(b))
    return extent < min(d, DEPTH-d)


def _checked(study):
    if (type(study) is not Study or type(study.holds) is not tuple
            or len(study.holds) > 64 or any(type(h) is not Load for h in study.holds)):
        invalid("Expected a Training BULKER study")
    # Reject inconsistent snapshots, including changed derived fields.
    original = load(study.case, tuple(h.kg for h in study.holds), study.fractions, layout=study.layout)
    if original != study:
        raise StabilityError(ErrorCode.SOURCE_STALE, "Reload the changed study")
    return original


@dataclass(frozen=True)
class LoadBox:
    load: Load
    length: float
    width: float
    height: float
    fraction: float
    filled_height: float


@dataclass(frozen=True)
class Arrangement:
    plan: tuple[tuple[float, float], ...]
    profile: tuple[tuple[float, float], ...]
    cargo: tuple[LoadBox, ...]
    ballast: tuple[LoadBox, ...]


def _boxes(s):
    # z(V) = floor + V/(2 A). Clear beam between the two wing tanks.
    breadth = BEAM - 2*_BALLAST[-1][5]
    cargo = []
    for i, hold, fraction in zip(s.layout[0], s.holds, s.volume_ratios):
        if type(i) is not int:
            cargo.append(LoadBox(hold, *i[4:], fraction, i[6]*fraction))
            continue
        _, z0, _, z1 = _HOLDS[i]
        volume = GRAIN.holds[i]/GRAIN.density
        area = (volume - ORE.holds[i]/ORE.density)/(2*(z1-z0))
        cargo.append(LoadBox(hold, area/breadth, breadth, volume/area, fraction,
                             hold.kg/(s.reference.density*area)))
    tanks = []
    for key, tank, fraction in zip(s.layout[1], s.ballast, s.fractions):
        dims = (_TANKS[key] if type(key) is int else key)[4:]
        tanks.append(LoadBox(tank, *dims, fraction, dims[2]*fraction))
    return tuple(cargo), tuple(tanks)



@dataclass(frozen=True)
class Inertia:
    """Body axes at actual loaded CG. Component tensors use that same origin."""
    tensor: tuple[tuple[float, ...], ...]
    radii: tuple[float, float, float]
    contributions: tuple[tuple[str, tuple[tuple[float, ...], ...]], ...]


def _body_moment(load, centre, variances):
    # Convert a mass-weighted second moment to I = tr(S) identity - S.
    # All component shapes have zero intrinsic products at their own CG.
    d = (load.x-centre.x, load.y-centre.y, load.z-centre.z)
    m = load.kg
    return tuple(tuple(
        m * fsum(variances[k]+d[k]**2 for k in range(3) if k != i)
        if i == j else -m*(d[i]*d[j])
        for j in range(3)) for i in range(3))


def _box_variances(length, width, height):
    return length**2/12, width**2/12, height**2/12


def loading_inertia(study, *, allow_reference=False):
    """Explicit training estimate, kg m² and m. No fluid added mass or virtual rise."""
    if allow_reference is not True:
        raise StabilityError(ErrorCode.CAPABILITY_UNSUPPORTED, "Explicit teaching model opt-in required")
    s = _checked(study)
    parts = []

    def add(w, variances):
        parts.append((w.name, _body_moment(w, s.total, variances)))

    # Separable linear density biases over the tapered prism give the reported
    # lightship x and z centroids without changing the raw even moments.
    light = s.fixed[0]
    dx, dz = light.x-_HALF, light.z-DEPTH/2
    xx, yy, zz = _I_PITCH/_AREA, _I_ROLL/_AREA, DEPTH**2/12
    if abs(dx)*_HALF > xx or abs(dz)*DEPTH/2 > zz or light.y != 0:
        invalid("Lightship centroid outside the linear density model")
    add(light, (xx-dx*dx, yy, zz-dz*dz))
    for w in s.fixed[1:]:
        add(w, (0., 0., 0.))  # No intrinsic dimensions for the service groups.

    for group in _boxes(s):
        for box in group:
            add(box.load, _box_variances(box.length, box.width, box.filled_height))
    tensor = tuple(tuple(fsum(moment[i][j] for _, moment in parts)
                         for j in range(3)) for i in range(3))
    radii = tuple(sqrt(tensor[i][i]/s.total.kg) for i in range(3))
    return Inertia(tensor, radii, tuple(parts))


def calculate(study, *, allow_reference=False):
    """Bounded analytic equilibrium. No extrapolation past a deck or keel edge."""
    if allow_reference is not True:
        raise StabilityError(ErrorCode.CAPABILITY_UNSUPPORTED, "Explicit teaching model opt-in required")
    original = _checked(study)
    g = original.total
    volume = g.kg/RHO
    d = volume/_AREA
    roll, pitch = _I_ROLL/volume, _I_PITCH/volume
    km = d/2 + roll
    virtual_kg = g.z + g.fsm_kg_m/g.kg
    gm = km - virtual_kg
    if gm <= 0 or d >= DEPTH:
        raise StabilityError(ErrorCode.CAPABILITY_UNSUPPORTED, "Requires positive upright GM and freeboard")

    # For z=d+aX+bY the buoyancy centroid rises by u=(pitch*a²+roll*b²)/2.
    # The two horizontal moment equations share that single unknown.
    def slopes(u):
        return (g.x-_HALF)/(pitch+d/2-virtual_kg+u), g.y/(gm+u)

    lo, hi = 0., DEPTH
    for _ in range(48):
        u = (lo+hi)/2
        a, b = slopes(u)
        if (pitch*a*a + roll*b*b)/2 > u:
            lo = u
        else:
            hi = u
    if not _inside(d, a, b):
        raise StabilityError(ErrorCode.QUERY_DEGENERATE, "Waterplane reaches deck or keel. Redistribute loads.")
    heel = -atan(b)
    trim = -atan(a*cos(heel))
    points = []
    for degree in range(-60, 61):
        phi = radians(degree)
        ax, by = -tan(trim)/cos(phi), -tan(phi)
        if _inside(d, ax, by):
            rise = (pitch*ax*ax + roll*by*by)/2
            points.append((phi, g.y*cos(phi)+(gm+rise)*sin(phi)))
    return Preview(d, LENGTH*a, heel, trim, km, gm, tuple(points))
