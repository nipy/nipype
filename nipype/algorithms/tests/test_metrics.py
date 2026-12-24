# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:

import numpy as np
import nibabel as nb
from nipype.testing import example_data
from ..metrics import FuzzyOverlap


def test_fuzzy_overlap(tmpdir):
    tmpdir.chdir()

    # Tests with tissue probability maps
    in_mask = example_data("tpms_msk.nii.gz")
    tpms = [example_data("tpm_%02d.nii.gz" % i) for i in range(3)]
    out = FuzzyOverlap(in_ref=tpms[0], in_tst=tpms[0]).run().outputs
    assert out.dice == 1

    out = FuzzyOverlap(in_mask=in_mask, in_ref=tpms[0], in_tst=tpms[0]).run().outputs
    assert out.dice == 1

    out = FuzzyOverlap(in_mask=in_mask, in_ref=tpms[0], in_tst=tpms[1]).run().outputs
    assert 0 < out.dice < 1

    out = FuzzyOverlap(in_ref=tpms, in_tst=tpms).run().outputs
    assert out.dice == 1.0

    out = FuzzyOverlap(in_mask=in_mask, in_ref=tpms, in_tst=tpms).run().outputs
    assert out.dice == 1.0

    # Tests with synthetic 3x3x3 images
    data = np.zeros((3, 3, 3), dtype=float)
    data[0, 0, 0] = 0.5
    data[2, 2, 2] = 0.25
    data[1, 1, 1] = 0.3
    nb.Nifti1Image(data, np.eye(4)).to_filename("test1.nii.gz")

    data = np.zeros((3, 3, 3), dtype=float)
    data[0, 0, 0] = 0.6
    data[1, 1, 1] = 0.3
    nb.Nifti1Image(data, np.eye(4)).to_filename("test2.nii.gz")

    out = FuzzyOverlap(in_ref="test1.nii.gz", in_tst="test2.nii.gz").run().outputs
    assert np.allclose(out.dice, 0.82051)

    # Just considering the mask, the central pixel
    # that raised the index now is left aside.
    data = np.zeros((3, 3, 3), dtype=np.uint8)
    data[0, 0, 0] = 1
    data[2, 2, 2] = 1
    nb.Nifti1Image(data, np.eye(4)).to_filename("mask.nii.gz")

    out = (
        FuzzyOverlap(
            in_ref="test1.nii.gz", in_tst="test2.nii.gz", in_mask="mask.nii.gz"
        )
        .run()
        .outputs
    )
    assert np.allclose(out.dice, 0.74074)


def test_fuzzy_overlap_weighting(tmpdir):
    tmpdir.chdir()

    # Two classes: the first one covers 2 voxels, the second one 4
    ref0 = np.zeros((3, 3, 3), dtype=float)
    ref0[0, 0, 0] = 1.0
    ref0[0, 0, 1] = 1.0
    tst0 = np.zeros((3, 3, 3), dtype=float)
    tst0[0, 0, 0] = 1.0
    tst0[0, 0, 1] = 0.5

    ref1 = np.zeros((3, 3, 3), dtype=float)
    ref1[1, :2, :2] = 1.0
    tst1 = np.zeros((3, 3, 3), dtype=float)
    tst1[1, :2, :2] = 0.5

    for name, data in zip(("ref0", "tst0", "ref1", "tst1"), (ref0, tst0, ref1, tst1)):
        nb.Nifti1Image(data, np.eye(4)).to_filename("%s.nii.gz" % name)

    in_ref = ["ref0.nii.gz", "ref1.nii.gz"]
    in_tst = ["tst0.nii.gz", "tst1.nii.gz"]

    jaccards = np.array([0.75, 0.5])
    dices = 2.0 * jaccards / (jaccards + 1.0)

    out = FuzzyOverlap(in_ref=in_ref, in_tst=in_tst).run().outputs
    assert np.allclose(out.class_fji, jaccards)
    assert np.isclose(out.jaccard, jaccards.mean())

    for weighting, weights in (
        ("volume", np.array([1 / 2, 1 / 4])),
        ("squared_vol", np.array([1 / 4, 1 / 16])),
    ):
        weights = weights / weights.sum()
        out = (
            FuzzyOverlap(in_ref=in_ref, in_tst=in_tst, weighting=weighting)
            .run()
            .outputs
        )
        assert np.allclose(out.class_fji, jaccards)
        assert np.isclose(out.jaccard, weights.dot(jaccards))
        assert np.isclose(out.dice, weights.dot(dices))
