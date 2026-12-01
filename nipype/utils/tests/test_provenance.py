# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:
import json

from nibabel.optpkg import optional_package
import prov.model as pm
import pytest

_, have_rdflib5, _ = optional_package("rdflib", min_version="5.0.0")

from nipype.utils.provenance import ProvStore, nipype_ns, safe_encode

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


@pytest.mark.parametrize("value, text", [(True, "true"), (False, "false")])
def test_safe_encode_boolean(value, text):
    literal = safe_encode(value)
    assert literal.datatype == pm.XSD["boolean"]
    assert literal.value == text
    assert safe_encode(value, as_literal=False) is value
    assert safe_encode(int(value)).datatype == pm.XSD["integer"]
    assert json.loads(safe_encode({"flag": value}).value)["flag"] is value


@needs_rdflib5
def test_provenance_boolean(tmp_path, monkeypatch):
    from rdflib import Graph, Literal, Namespace

    from nipype import config
    from nipype.interfaces.utility import IdentityInterface

    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(config._config["execution"], "write_provenance", "true")
    inputs = {"flag": False, "number": 0, "text": "false"}
    IdentityInterface(fields=list(inputs)).run(**inputs)

    graph = Graph().parse(str(tmp_path / "provenance.ttl"), format="turtle")
    prov = Namespace(pm.PROV.uri)
    nipype = Namespace(nipype_ns.uri)
    input_ids = {
        str(port): graph.value(usage, prov["entity"])
        for usage, port in graph.subject_objects(nipype["inPort"])
    }
    assert len(set(input_ids.values())) == len(inputs)
    assert set(graph.objects(input_ids["flag"], prov["value"])) == {Literal(False)}
