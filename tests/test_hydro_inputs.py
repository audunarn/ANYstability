import math
import pytest

from anystability.errors import StabilityError
from anystability.hydro_inputs import box_loading, floating_mass, restoring_check


def test_displacement_does_not_imply_vertical_cg_or_inertia():
    assert floating_mass(32, [1., -2., -0.5], 1025) == {"mass_kg": 32800, "cg_xy_m": [1., -2.]}
    with pytest.raises(StabilityError):
        floating_mass(32, [1., -2., -0.5], -1)


def test_two_half_cubes_give_uniform_cube_radii():
    data = box_loading([[12, 9.5, 0, -1, 1, 2, 2], [12, 10.5, 0, -1, 1, 2, 2]])
    assert data["mass_kg"] == 24 and data["cg_m"] == [10, 0, -1]
    assert data["radii_m"] == pytest.approx([math.sqrt(2/3)]*3)


@pytest.mark.parametrize("rows", [[], [[0]*7], [[1, 0, 0, 0, -1, 1, 1]],
                                   [[1, 0, 0, 0, 1, 1, 1], [1, 1, 1, 0, 1, 1, 1]]])
def test_mass_refusals(rows):
    with pytest.raises(StabilityError):
        box_loading(rows)


def test_free_heave_schur_complement_and_coupled_unstable_mode():
    # Energy = 5*(z+2*r-p)^2 + 10*(r*r+4*r*p+p*p)
    result = restoring_check([[10, 20, -10], [20, 60, 20], [-10, 20, 30]], 2, 10)
    assert result == dict(roll_m=1., pitch_m=1., coupling_m=2., least_m=-1.)
    with pytest.raises(StabilityError):
        restoring_check([[1, 0, 0], [0, 1, 2], [0, 3, 1]], 1, 10)
    with pytest.raises(StabilityError):
        restoring_check([[0, 0, 0]]*3, 1, 10)
