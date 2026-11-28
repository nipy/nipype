# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:
from nibabel.optpkg import optional_package
import pytest

_, have_rdflib5, _ = optional_package("rdflib", min_version="5.0.0")

from nipype.utils.provenance import ProvStore, safe_encode

needs_rdflib5 = pytest.mark.skipif(
    not have_rdflib5, reason="Test requires rdflib 5.0.0 or higher"
)


@needs_rdflib5
@pytest.mark.timeout(60)
def test_provenance(tmpdir):
    from nipype.interfaces.base import CommandLine

    tmpdir.chdir()
    ps = ProvStore()
    results = CommandLine("echo hello").run()
    ps.add_results(results)
    provn = ps.g.get_provn()
    assert "echo hello" in provn


@needs_rdflib5
@pytest.mark.timeout(60)
def test_provenance_exists(tmpdir):
    tmpdir.chdir()
    from nipype import config
    from nipype.interfaces.base import CommandLine

    provenance_state = config.get("execution", "write_provenance")
    hash_state = config.get("execution", "hash_method")
    config.enable_provenance()
    CommandLine("echo hello").run()
    config.set("execution", "write_provenance", provenance_state)
    config.set("execution", "hash_method", hash_state)
    assert tmpdir.join("provenance.provn").check()


def test_safe_encode():
    a = "\xc3\xa9lg"
    out = safe_encode(a)
    assert out.value == a


def test_safe_encode_pathlike_in_containers(tmp_path):
    """Paths inside a dict or list are encoded as their strings (#3815)."""
    import json
    from pathlib import Path

    missing = Path("/nonexistent/nipype-provenance-test")
    assert json.loads(safe_encode({"raw": missing}).value) == {"raw": str(missing)}
    assert json.loads(safe_encode([missing, 1]).value) == [str(missing), 1]

    # an existing path is encoded as the equivalent string would be
    as_string = safe_encode({"raw": str(tmp_path)}).value
    assert safe_encode({"raw": tmp_path}).value == as_string


def test_safe_encode_object_in_container_keeps_container():
    """An object that is pickled no longer replaces the whole container."""
    import base64
    import json
    import pickle
    from fractions import Fraction

    # Fraction has no __dict__, so safe_encode pickles it
    for encoded in (
        json.loads(safe_encode({"a": 1, "thing": Fraction(1, 3)}).value)["thing"],
        json.loads(safe_encode([1, Fraction(1, 3)]).value)[1],
    ):
        assert pickle.loads(base64.b64decode(encoded)) == Fraction(1, 3)
