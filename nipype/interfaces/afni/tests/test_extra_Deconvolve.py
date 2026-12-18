"""Test afni deconvolve"""

from ..model import Deconvolve


def test_x1dstop():
    deconv = Deconvolve()
    deconv.inputs.out_file = "file.nii"
    assert "out_file" in deconv._list_outputs()
    deconv.inputs.x1D_stop = True
    assert "out_file" not in deconv._list_outputs()
    assert "cbucket" not in deconv._list_outputs()


def test_gltsym_prefix():
    deconv = Deconvolve()
    spec = deconv.inputs.trait("gltsym")
    # only the literal "SYM: " prefix is removed, not leading S/Y/M characters
    formatted = deconv._format_arg("gltsym", spec, ["SYM: Sedan -Mini", "+Houses"])
    assert formatted == "-gltsym 'SYM: Sedan -Mini' -gltsym 'SYM: +Houses'"
