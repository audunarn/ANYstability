"""Independent rounded-load checks and balance of the teaching waterplane."""
from dataclasses import replace
import math

import pytest

from anystability.errors import ErrorCode, StabilityError
from anystability.reference import bulker as b


@pytest.mark.parametrize("case", ["ore", "grain"])
def test_loading_envelopes_match_masses_and_centres(case):
    s = b.load(case, ballast_fractions=(0, .25, .5, .75, 1., 0))
    model = s.arrangement
    assert max(x for x, y in model.plan) == b.LENGTH
    assert max(y for x, y in model.plan) == b.BEAM/2
    assert max(z for x, z in model.profile) == b.DEPTH
    for boxes, loads, rho in ((model.cargo, s.holds, s.reference.density),
                              (model.ballast, s.ballast, b.RHO)):
        assert tuple(box.load for box in boxes) == loads
        for box in boxes:
            assert box.filled_height == pytest.approx(box.height*box.fraction)
            assert box.length*box.width*box.filled_height*rho == pytest.approx(box.load.kg)
    empty = b.load(case, holds_kg=(0.,)*len(s.holds)).arrangement
    for full, bare in zip(model.cargo, empty.cargo):
        assert bare.filled_height == 0
        assert full.load.z-full.filled_height/2 == pytest.approx(bare.load.z)
    with pytest.raises(StabilityError):
        _ = replace(s, fractions=(0.,)*6).arrangement


@pytest.mark.parametrize("case,mass,gm,delta", [
    ("ore", 65573200, 7.43227238, 0), ("grain", 64508700, 3.14553113, 990)])
def test_two_load_ledgers(case, mass, gm, delta):
    s = b.load(case)
    assert s.replay.kg == mass
    assert s.total.kg == mass + delta
    assert s.replay_gm == pytest.approx(gm, abs=1e-8)
    assert abs(s.replay_gm-s.reference.gm) < .004
    assert s.reference.displacement-s.replay.kg == 100
    assert len(s.holds) == 5
    if case == "ore":
        assert .35 < s.volume_ratios[0] < .36
    else:
        assert s.volume_ratios == (1.,)*5
    assert s.total.z != s.replay.z


def test_tank_edits_and_snapshot():
    fill = [.5, 0, 0, 0, 0, 0]
    s = b.load("ore", ballast_fractions=fill)
    fill[0] = 1
    assert s.fractions[0] == .5
    assert s.total.kg == 65573200 + 46*10*.9*1020
    assert s.total.fsm_kg_m == pytest.approx(2961700 + 1020*46*1000/12)
    assert b.load("ore", ballast_fractions=fill).total.fsm_kg_m == 2961700
    assert b.load("ore", [0]*5).total.kg == 13573200


@pytest.mark.parametrize("case", ["ore", "grain"])
def test_balance_by_independent_plan_strip_integration(case):
    s = b.load(case, ballast_fractions=(.25, 0, 0, .65, 0, 0))
    r = b.calculate(s, allow_reference=True)
    # Simpson integration in x, exact polynomials on the two wedges and middle.
    # Integrate the four vertical column moments directly, independently of I.
    v = mx = my = mz = 0.
    a = -math.tan(r.trim_rad)/math.cos(r.heel_rad)
    c = -math.tan(r.heel_rad)
    for start, end in ((0,28), (28,165), (165,193)):
        for x, scale in ((start,1), ((start+end)/2,4), (end,1)):
            width = 32*min(x/28, 1, (193-x)/28)
            dx = scale*(end-start)/6
            h = r.draft + a*(x-96.5)
            v += dx*width*h
            mx += dx*width*h*x
            my += dx*c*width**3/12
            mz += dx*width*(h**2+c**2*width**2/12)/2
    g = s.total
    assert v*1020 == pytest.approx(g.kg, abs=1e-6)
    dz = mz/v - g.z - g.fsm_kg_m/g.kg
    assert abs(mx/v-g.x+a*dz) < 1e-10
    assert abs(my/v-g.y+c*dz) < 1e-10
    assert r.forward_trim == pytest.approx(193*a)
    assert dict(r.gz)[0.] == pytest.approx(g.y)
    assert max(phi for phi,_ in r.gz) < math.radians(30)
    assert r.gm != s.replay_gm


@pytest.mark.parametrize("args", [
    ("unknown",), ("ore", [0]*6), ("grain", [1e10]*5), ("ore", [True]*5),
    ("ore", [-1]*5), ("grain", [math.nan]*5), ("ore", None, [1.1]*6),
    ("ore", None, [math.inf]*6), ("ore", None, [0]*5)])
def test_refusals(args):
    with pytest.raises(StabilityError) as err:
        b.load(*args)
    assert err.value.code == ErrorCode.INPUT_INVALID


def test_opt_in_integrity_and_envelope():
    s = b.load("grain")
    with pytest.raises(StabilityError):
        b.calculate(s)
    with pytest.raises(StabilityError):
        b.calculate(replace(s, total=s.replay), allow_reference=True)
    bow = b.calculate(b.load("ore", [11e6,11e6,0,0,0]), allow_reference=True)
    assert bow.draft - bow.forward_trim/2 > 0
    with pytest.raises(StabilityError, match="deck or keel"):
        b.calculate(b.load("ore", [0,0,0,0,10e6]), allow_reference=True)


@pytest.mark.parametrize("case", ["ore", "grain"])
def test_distributed_inertia_correct_origin_and_products(case):
    s = b.load(case, ballast_fractions=[.5, 0., 0., 1., .25, 0.])
    result = b.loading_inertia(s, allow_reference=True)
    components = dict(result.contributions)
    g = s.total
    # Centroid of the aft port half tank is at z=0.45 m.
    tank = components["DB aft P"]
    m = 46*10*.9*1020
    assert tank[0][0] == pytest.approx(m*((10**2+.9**2)/12+(6-g.y)**2+(.45-g.z)**2))
    assert tank[0][1] == pytest.approx(-m*(60-g.x)*(6-g.y))
    assert all(v == 0 for row in components["Wing S"] for v in row)
    # Directly sum products in original datum then translate once to G.
    loads = s.fixed+s.holds+s.ballast
    for i, axis in enumerate("xyz"):
        assert result.radii[i]**2 * g.kg == pytest.approx(result.tensor[i][i])
        for j, other in enumerate("xyz"):
            assert result.tensor[i][j] == result.tensor[j][i]
            if i != j:
                expected = g.kg*getattr(g,axis)*getattr(g,other) - math.fsum(
                    w.kg*getattr(w,axis)*getattr(w,other) for w in loads)
                assert result.tensor[i][j] == pytest.approx(expected, rel=1e-10)


def test_lightship_and_hold_spreads():
    s = b.load("grain")
    moments = dict(b.loading_inertia(s, allow_reference=True).contributions)
    g, light = s.total, s.fixed[0]
    # Integrate transverse variance of the rectangle and two triangular ends.
    yy = (137*32*32**2/12 + 28*32*32**2/24)/(165*32)
    zz = 19.5**2/12 - (11.26-9.75)**2
    assert moments["Lightship"][0][0]/light.kg == pytest.approx(
        yy+zz+g.y**2+(light.z-g.z)**2)
    h = s.holds[0]
    height = 2*(10.58-5.26)/(1-(11000/2.4)/(9571/.7358))
    assert moments["Hold 1"][0][0]/h.kg == pytest.approx(
        (26**2+height**2)/12+g.y**2+(h.z-g.z)**2)
    partial = b.load("grain", [h.kg/2,0,0,0,0])
    inertia = b.loading_inertia(partial, allow_reference=True)
    assert dict(inertia.contributions)["Hold 1"][0][0]/(h.kg/2) == pytest.approx(
        (26**2+(height/2)**2)/12+partial.total.y**2+(partial.holds[0].z-partial.total.z)**2)


def test_inertia_requires_consistent_reference_and_does_not_add_virtual_mass():
    s = b.load("ore")
    with pytest.raises(StabilityError):
        b.loading_inertia(s)
    with pytest.raises(StabilityError):
        b.loading_inertia(replace(s, total=s.replay), allow_reference=True)
    inertia = b.loading_inertia(s, allow_reference=True)
    assert len(inertia.contributions) == 18
    assert sum(x[0][0] for _,x in inertia.contributions) == pytest.approx(inertia.tensor[0][0])
    assert inertia.radii != b.loading_inertia(b.load("grain"), allow_reference=True).radii

def test_variable_arrangement_and_inertia():
    import json
    layout = [[4, ("New hold", 90, 0, 2, 8, 6, 4)],
              [5, ("Test tank", 96, -3, 0, 10, 4, 2)],
              [0, 2, ("Crane", 74, 2, 22, 12000)]]
    s = b.load("grain", [0, 96*b.GRAIN.density], [0, .5], layout=layout)
    assert s.holds[0].name == "Hold 5" and s.ballast[0].name == "Wing S"
    assert s.holds[1].z == pytest.approx(3)
    assert s.volume_ratios == pytest.approx((0, .5))
    assert s.ballast[1].kg == 40*b.RHO
    assert s.ballast[1].z == .5
    assert s.ballast[1].fsm_kg_m == pytest.approx(b.RHO*10*4**3/12)
    assert s.total.kg == pytest.approx(s.fixed[0].kg+s.fixed[1].kg+12000+96*b.GRAIN.density+40*b.RHO)
    assert s.replay == b.load("grain").replay
    assert s.arrangement.cargo[1].filled_height == pytest.approx(2.)
    assert len(b.loading_inertia(s, allow_reference=True).radii) == 3
    layout[0].clear()
    assert b.load("grain", [0, 96*b.GRAIN.density], [0, .5],
                  layout=json.loads(json.dumps(s.layout))) == s


def test_no_compartments_and_added_mass():
    a = b.load("ore", [], [], layout=((), (), (0,)))
    assert not a.arrangement.cargo and not a.arrangement.ballast
    assert a.total.kg == a.fixed[0].kg
    assert min(b.loading_inertia(a, allow_reference=True).radii) > 0
    s = b.load("ore")
    layout = (*s.layout[:2], (*s.layout[2], ("Deck cargo", 95., 1., 20., 50000.)))
    changed = b.load("ore", layout=layout)
    assert b.calculate(changed, allow_reference=True).draft > b.calculate(s, allow_reference=True).draft
    assert changed.total.kg-s.total.kg == 50000
    assert b.loading_inertia(changed, allow_reference=True).radii != b.loading_inertia(s, allow_reference=True).radii


@pytest.mark.parametrize("layout", [
    ([], [], []), ([0, 0], [], [0]), ([True], [], [0]), ([], [6], [0]),
    ([], [], [0, ("Lightship", 1, 1, 1, 1)]),
    ([("Box", 2, 0, 0, 4, 10, 1)], [], [0]),
    ([], [("Box", 96, 0, 0, 10, 1, math.nan)], [0]),
    ([], [], [0, ("x", 90, 1, 3, -100)]),
])
def test_bad_layout(layout):
    with pytest.raises(StabilityError):
        b.load("ore", layout=layout)
