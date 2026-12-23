# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:
import nibabel as nb
import numpy as np

import numpy.testing as npt
import pytest
from .. import rapidart as ra
from ...interfaces.base import Bunch, Undefined


def test_ad_init():
    ad = ra.ArtifactDetect(use_differences=[True, False])
    assert ad.inputs.use_differences[0]
    assert not ad.inputs.use_differences[1]


# Columns of the x translation and of the first rotation in each native format
@pytest.mark.parametrize(
    "source, column, step",
    [
        ("SPM", 0, 0.5),
        ("FSL", 3, 0.5),
        ("AFNI", 4, 0.5),
        ("FSFAST", 4, 0.5),
        ("SPM", 3, 0.5),
        ("FSL", 0, 0.5),
        ("AFNI", 0, np.rad2deg(0.5)),
        ("FSFAST", 0, np.rad2deg(0.5)),
    ],
)
def test_ad_separate_thresholds(tmp_path, monkeypatch, source, column, step):
    monkeypatch.chdir(tmp_path)
    data = np.random.default_rng(0).normal(100, 1, (10, 10, 10, 10))
    nb.Nifti1Image(data.astype(np.float32), np.eye(4)).to_filename("func.nii")
    motion = np.zeros((10, 6))
    motion[5:, column] = step
    np.savetxt("motion.par", motion)
    # A step of 0.5 (mm or rad) exceeds only the threshold of its own kind
    is_translation = column == {"SPM": 0, "FSL": 3, "AFNI": 4, "FSFAST": 4}[source]
    ra.ArtifactDetect(
        realigned_files="func.nii",
        realignment_parameters="motion.par",
        parameter_source=source,
        use_norm=Undefined,
        translation_threshold=0.3 if is_translation else 1.0,
        rotation_threshold=1.0 if is_translation else 0.3,
        zintensity_threshold=100,
        mask_type="spm_global",
        use_differences=[True, False],
        save_plot=False,
    ).run()
    assert (tmp_path / "art.func_outliers.txt").read_text().split() == ["5"]


def test_ad_output_filenames():
    ad = ra.ArtifactDetect()
    outputdir = "/tmp"
    f = "motion.nii"
    (
        outlierfile,
        intensityfile,
        statsfile,
        normfile,
        plotfile,
        displacementfile,
        maskfile,
    ) = ad._get_output_filenames(f, outputdir)
    assert outlierfile == "/tmp/art.motion_outliers.txt"
    assert intensityfile == "/tmp/global_intensity.motion.txt"
    assert statsfile == "/tmp/stats.motion.txt"
    assert normfile == "/tmp/norm.motion.txt"
    assert plotfile == "/tmp/plot.motion.png"
    assert displacementfile == "/tmp/disp.motion.nii"
    assert maskfile == "/tmp/mask.motion.nii"


def test_ad_get_affine_matrix():
    matrix = ra._get_affine_matrix(np.array([0]), "SPM")
    npt.assert_equal(matrix, np.eye(4))
    # test translation
    params = [1, 2, 3]
    matrix = ra._get_affine_matrix(params, "SPM")
    out = np.eye(4)
    out[0:3, 3] = params
    npt.assert_equal(matrix, out)
    # test rotation
    params = np.array([0, 0, 0, np.pi / 2, np.pi / 2, np.pi / 2])
    matrix = ra._get_affine_matrix(params, "SPM")
    out = np.array([0, 0, 1, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1]).reshape((4, 4))
    npt.assert_almost_equal(matrix, out)
    # test scaling
    params = np.array([0, 0, 0, 0, 0, 0, 1, 2, 3])
    matrix = ra._get_affine_matrix(params, "SPM")
    out = np.array([1, 0, 0, 0, 0, 2, 0, 0, 0, 0, 3, 0, 0, 0, 0, 1]).reshape((4, 4))
    npt.assert_equal(matrix, out)
    # test shear
    params = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 3])
    matrix = ra._get_affine_matrix(params, "SPM")
    out = np.array([1, 1, 2, 0, 0, 1, 3, 0, 0, 0, 1, 0, 0, 0, 0, 1]).reshape((4, 4))
    npt.assert_equal(matrix, out)


def test_ad_get_norm():
    params = np.array(
        [
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            np.pi / 4,
            np.pi / 4,
            np.pi / 4,
            0,
            0,
            0,
            -np.pi / 4,
            -np.pi / 4,
            -np.pi / 4,
        ]
    ).reshape((3, 6))
    norm, _ = ra._calc_norm(params, False, "SPM")
    npt.assert_almost_equal(norm, np.array([18.86436316, 37.74610158, 31.29780829]))
    norm, _ = ra._calc_norm(params, True, "SPM")
    npt.assert_almost_equal(norm, np.array([0.0, 143.72192614, 173.92527131]))


def test_sc_init():
    sc = ra.StimulusCorrelation(concatenated_design=True)
    assert sc.inputs.concatenated_design


def test_sc_populate_inputs():
    sc = ra.StimulusCorrelation()
    inputs = Bunch(
        realignment_parameters=None,
        intensity_values=None,
        spm_mat_file=None,
        concatenated_design=None,
    )
    assert set(sc.inputs.__dict__.keys()) == set(inputs.__dict__.keys())


def test_sc_output_filenames():
    sc = ra.StimulusCorrelation()
    outputdir = "/tmp"
    f = "motion.nii"
    corrfile = sc._get_output_filenames(f, outputdir)
    assert corrfile == "/tmp/qa.motion_stimcorr.txt"
