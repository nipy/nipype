# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:
import os
import re
import copy
import simplejson
import glob
import os.path as op
from subprocess import Popen
import hashlib
from collections import namedtuple

import pytest
import nipype
import nipype.interfaces.io as nio
from nipype.interfaces.base.traits_extension import isdefined
from nipype.interfaces.base import Undefined, TraitError
from nipype.utils.filemanip import dist_is_editable

# Check for boto
noboto = False
try:
    import boto
    from boto.s3.connection import S3Connection, OrdinaryCallingFormat
except ImportError:
    noboto = True

# Check for boto3
noboto3 = False
try:
    import boto3
    from botocore.utils import fix_s3_host
except ImportError:
    noboto3 = True

# Check for paramiko
try:
    import paramiko

    no_paramiko = False

    # Check for localhost SSH Server
    # FIXME: Tests requiring this are never run on CI
    try:
        proxy = None
        client = paramiko.SSHClient()
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect("127.0.0.1", username=os.getenv("USER"), sock=proxy, timeout=10)

        no_local_ssh = False

    except (
        paramiko.SSHException,
        paramiko.ssh_exception.NoValidConnectionsError,
        OSError,
    ):
        no_local_ssh = True

except ImportError:
    no_paramiko = True
    no_local_ssh = True

# Check for fakes3
from subprocess import check_call, CalledProcessError

try:
    ret_code = check_call(["which", "fakes3"], stdout=open(os.devnull, "wb"))
    fakes3 = ret_code == 0
except CalledProcessError:
    fakes3 = False

# check for bids
have_pybids = True
try:
    import bids

    filepath = os.path.realpath(os.path.dirname(bids.__file__))
    datadir = os.path.realpath(os.path.join(filepath, "tests/data/"))
except ImportError:
    have_pybids = False


def test_datagrabber():
    dg = nio.DataGrabber()
    assert dg.inputs.template == Undefined
    assert dg.inputs.base_directory == Undefined
    assert dg.inputs.template_args == {"outfiles": []}


@pytest.mark.skipif(noboto, reason="boto library is not available")
def test_s3datagrabber():
    dg = nio.S3DataGrabber()
    assert dg.inputs.template == Undefined
    assert dg.inputs.local_directory == Undefined
    assert dg.inputs.template_args == {"outfiles": []}


templates1 = {
    "model": "interfaces/{package}/model.py",
    "preprocess": "interfaces/{package}/pre*.py",
}
templates2 = {"converter": "interfaces/dcm{to!s}nii.py"}
templates3 = {"model": "interfaces/{package.name}/model.py"}


@pytest.mark.parametrize(
    "SF_args, inputs_att, expected",
    [
        (
            {"templates": templates1},
            {"package": "fsl"},
            {
                "infields": ["package"],
                "outfields": ["model", "preprocess"],
                "run_output": {
                    "model": op.join(
                        op.dirname(nipype.__file__), "interfaces/fsl/model.py"
                    ),
                    "preprocess": op.join(
                        op.dirname(nipype.__file__), "interfaces/fsl/preprocess.py"
                    ),
                },
                "node_output": ["model", "preprocess"],
            },
        ),
        (
            {"templates": templates1, "force_lists": True},
            {"package": "spm"},
            {
                "infields": ["package"],
                "outfields": ["model", "preprocess"],
                "run_output": {
                    "model": [
                        op.join(op.dirname(nipype.__file__), "interfaces/spm/model.py")
                    ],
                    "preprocess": [
                        op.join(
                            op.dirname(nipype.__file__), "interfaces/spm/preprocess.py"
                        )
                    ],
                },
                "node_output": ["model", "preprocess"],
            },
        ),
        (
            {"templates": templates1},
            {"package": "fsl", "force_lists": ["model"]},
            {
                "infields": ["package"],
                "outfields": ["model", "preprocess"],
                "run_output": {
                    "model": [
                        op.join(op.dirname(nipype.__file__), "interfaces/fsl/model.py")
                    ],
                    "preprocess": op.join(
                        op.dirname(nipype.__file__), "interfaces/fsl/preprocess.py"
                    ),
                },
                "node_output": ["model", "preprocess"],
            },
        ),
        (
            {"templates": templates2},
            {"to": 2},
            {
                "infields": ["to"],
                "outfields": ["converter"],
                "run_output": {
                    "converter": op.join(
                        op.dirname(nipype.__file__), "interfaces/dcm2nii.py"
                    )
                },
                "node_output": ["converter"],
            },
        ),
        (
            {"templates": templates3},
            {"package": namedtuple("package", ["name"])("fsl")},
            {
                "infields": ["package"],
                "outfields": ["model"],
                "run_output": {
                    "model": op.join(
                        op.dirname(nipype.__file__), "interfaces/fsl/model.py"
                    )
                },
                "node_output": ["model"],
            },
        ),
    ],
)
def test_selectfiles(tmpdir, SF_args, inputs_att, expected):
    tmpdir.chdir()
    base_dir = op.dirname(nipype.__file__)
    dg = nio.SelectFiles(base_directory=base_dir, **SF_args)
    for key, val in inputs_att.items():
        setattr(dg.inputs, key, val)

    assert dg._infields == expected["infields"]
    assert sorted(dg._outfields) == expected["outfields"]
    assert sorted(dg._outputs().get()) == expected["node_output"]

    res = dg.run()
    for key, val in expected["run_output"].items():
        assert getattr(res.outputs, key) == val


def test_selectfiles_valueerror():
    """Test ValueError when force_lists has field that isn't in template."""
    base_dir = op.dirname(nipype.__file__)
    templates = {
        "model": "interfaces/{package}/model.py",
        "preprocess": "interfaces/{package}/pre*.py",
    }
    force_lists = ["model", "preprocess", "registration"]
    sf = nio.SelectFiles(templates, base_directory=base_dir, force_lists=force_lists)
    with pytest.raises(ValueError):
        sf.run()


@pytest.mark.skipif(noboto, reason="boto library is not available")
def test_s3datagrabber_communication(tmpdir):
    dg = nio.S3DataGrabber(
        infields=["subj_id", "run_num"], outfields=["func", "struct"]
    )
    dg.inputs.anon = True
    dg.inputs.bucket = "openfmri"
    dg.inputs.bucket_path = "ds001/"
    dg.inputs.local_directory = tmpdir.strpath
    dg.inputs.sort_filelist = True
    dg.inputs.template = "*"
    dg.inputs.field_template = dict(
        func="%s/BOLD/task001_%s/bold.nii.gz",
        struct="%s/anatomy/highres001_brain.nii.gz",
    )
    dg.inputs.subj_id = ["sub001", "sub002"]
    dg.inputs.run_num = ["run001", "run003"]
    dg.inputs.template_args = dict(func=[["subj_id", "run_num"]], struct=[["subj_id"]])
    res = dg.run()
    func_outfiles = res.outputs.func
    struct_outfiles = res.outputs.struct

    # check for all files
    assert (
        os.path.join(
            dg.inputs.local_directory, "/sub001/BOLD/task001_run001/bold.nii.gz"
        )
        in func_outfiles[0]
    )
    assert os.path.exists(func_outfiles[0])
    assert (
        os.path.join(
            dg.inputs.local_directory, "/sub001/anatomy/highres001_brain.nii.gz"
        )
        in struct_outfiles[0]
    )
    assert os.path.exists(struct_outfiles[0])
    assert (
        os.path.join(
            dg.inputs.local_directory, "/sub002/BOLD/task001_run003/bold.nii.gz"
        )
        in func_outfiles[1]
    )
    assert os.path.exists(func_outfiles[1])
    assert (
        os.path.join(
            dg.inputs.local_directory, "/sub002/anatomy/highres001_brain.nii.gz"
        )
        in struct_outfiles[1]
    )
    assert os.path.exists(struct_outfiles[1])


def test_datagrabber_order(tmpdir):
    for file_name in [
        "sub002_L1_R1.q",
        "sub002_L1_R2.q",
        "sub002_L2_R1.q",
        "sub002_L2_R2.qd",
        "sub002_L3_R10.q",
        "sub002_L3_R2.q",
    ]:
        tmpdir.join(file_name).open("a").close()

    dg = nio.DataGrabber(infields=["sid"])
    dg.inputs.base_directory = tmpdir.strpath
    dg.inputs.template = "%s_L%d_R*.q*"
    dg.inputs.template_args = {"outfiles": [["sid", 1], ["sid", 2], ["sid", 3]]}
    dg.inputs.sid = "sub002"
    dg.inputs.sort_filelist = True
    res = dg.run()
    outfiles = res.outputs.outfiles

    assert "sub002_L1_R1" in outfiles[0][0]
    assert "sub002_L1_R2" in outfiles[0][1]
    assert "sub002_L2_R1" in outfiles[1][0]
    assert "sub002_L2_R2" in outfiles[1][1]
    assert "sub002_L3_R2" in outfiles[2][0]
    assert "sub002_L3_R10" in outfiles[2][1]


def test_datagrabber_single_file(tmpdir):
    """Regression test for issue #3732: DataGrabber fails with TypeError
    when only one file matches the template."""
    # Create a single matching file
    subdir = tmpdir.mkdir('sub1')
    subdir.join('MyFile-A.nii.gz').open('a').close()

    dg = nio.DataGrabber()
    dg.inputs.base_directory = tmpdir.strpath
    dg.inputs.template = '%s/MyFile-A.nii.gz'
    dg.inputs.template_args = {'outfiles': [['sub1']]}
    dg.inputs.sort_filelist = True
    res = dg.run()
    outfiles = res.outputs.outfiles
    # Single file should return a string, not a list
    assert isinstance(outfiles, str), f'Expected string, got {{type(outfiles)}}'
    assert 'MyFile-A.nii.gz' in outfiles


def test_datagrabber_single_glob_match(tmpdir):
    """Regression test for issue #3732: DataGrabber with glob template
    fails when only one file matches."""
    subdir = tmpdir.mkdir('sub1')
    subdir.join('MyFile-A.nii.gz').open('a').close()

    dg = nio.DataGrabber()
    dg.inputs.base_directory = tmpdir.strpath
    dg.inputs.template = '*/MyFile-A.nii.gz'
    dg.inputs.template_args = {'outfiles': [[]]}
    dg.inputs.sort_filelist = True
    # This used to raise: TypeError: 'in <string>' requires string as left operand, not NoneType
    res = dg.run()
    outfiles = res.outputs.outfiles
    assert isinstance(outfiles, str), f'Expected string, got {{type(outfiles)}}'
    assert 'MyFile-A.nii.gz' in outfiles


def test_datasink():
    ds = nio.DataSink()
    assert ds.inputs.parameterization
    assert ds.inputs.base_directory == Undefined
    assert ds.inputs.strip_dir == Undefined
    assert ds.inputs._outputs == {}

    ds = nio.DataSink(base_directory="foo")
    assert ds.inputs.base_directory == "foo"

    ds = nio.DataSink(infields=["test"])
    assert "test" in ds.inputs.copyable_trait_names()


# Make dummy input file
@pytest.fixture(scope="module")
def dummy_input(request, tmpdir_factory):
    """
    Function to create a dummy file
    """
    # Init variables

    input_path = tmpdir_factory.mktemp("input_data").join("datasink_test_s3.txt")

    # Create input file
    input_path.write_binary(b"ABCD1234")

    # Return path
    return str(input_path)


# Test datasink writes to s3 properly
@pytest.mark.skipif(
    noboto3 or not fakes3, reason="boto3 or fakes3 library is not available"
)
def test_datasink_to_s3(dummy_input, tmpdir):
    """
    This function tests to see if the S3 functionality of a DataSink
    works properly
    """
    # Init variables
    ds = nio.DataSink()
    bucket_name = "test"
    container = "outputs"
    attr_folder = "text_file"
    output_dir = "s3://" + bucket_name
    # Local temporary filepaths for testing
    fakes3_dir = tmpdir.strpath
    input_path = dummy_input

    # Start up fake-S3 server
    proc = Popen(
        ["fakes3", "-r", fakes3_dir, "-p", "4567"], stdout=open(os.devnull, "wb")
    )

    # Init boto3 s3 resource to talk with fakes3
    resource = boto3.resource(
        aws_access_key_id="mykey",
        aws_secret_access_key="mysecret",
        service_name="s3",
        endpoint_url="http://127.0.0.1:4567",
        use_ssl=False,
    )
    resource.meta.client.meta.events.unregister("before-sign.s3", fix_s3_host)

    # Create bucket
    bucket = resource.create_bucket(Bucket=bucket_name)

    # Prep datasink
    ds.inputs.base_directory = output_dir
    ds.inputs.container = container
    ds.inputs.bucket = bucket
    setattr(ds.inputs, attr_folder, input_path)

    # Run datasink
    ds.run()

    # Get MD5sums and compare
    key = "/".join([container, attr_folder, os.path.basename(input_path)])
    obj = bucket.Object(key=key)
    dst_md5 = obj.e_tag.replace('"', "")
    src_md5 = hashlib.md5(open(input_path, "rb").read()).hexdigest()

    # Kill fakes3
    proc.kill()

    # Make sure md5sums match
    assert src_md5 == dst_md5


# Test AWS creds read from env vars
@pytest.mark.skipif(
    noboto3 or not fakes3, reason="boto3 or fakes3 library is not available"
)
def test_aws_keys_from_env():
    """
    Function to ensure the DataSink can successfully read in AWS
    credentials from the environment variables
    """

    # Init variables
    ds = nio.DataSink()
    aws_access_key_id = "ABCDACCESS"
    aws_secret_access_key = "DEFGSECRET"

    # Set env vars
    os.environ["AWS_ACCESS_KEY_ID"] = aws_access_key_id
    os.environ["AWS_SECRET_ACCESS_KEY"] = aws_secret_access_key

    # Call function to return creds
    access_key_test, secret_key_test = ds._return_aws_keys()

    # Assert match
    assert aws_access_key_id == access_key_test
    assert aws_secret_access_key == secret_key_test


# Test the local copy attribute
def test_datasink_localcopy(dummy_input, tmpdir):
    """
    Function to validate DataSink will make local copy via local_copy
    attribute
    """

    # Init variables
    local_dir = tmpdir.strpath
    container = "outputs"
    attr_folder = "text_file"

    # Make dummy input file and datasink
    input_path = dummy_input

    ds = nio.DataSink()

    # Set up datasink
    ds.inputs.container = container
    ds.inputs.local_copy = local_dir

    setattr(ds.inputs, attr_folder, input_path)

    # Expected local copy path
    local_copy = os.path.join(
        local_dir, container, attr_folder, os.path.basename(input_path)
    )

    # Run the datasink
    ds.run()

    # Check md5sums of both
    src_md5 = hashlib.md5(open(input_path, "rb").read()).hexdigest()
    dst_md5 = hashlib.md5(open(local_copy, "rb").read()).hexdigest()

    # Perform test
    assert src_md5 == dst_md5


def test_datasink_substitutions(tmpdir):
    indir = tmpdir.mkdir("-Tmp-nipype_ds_subs_in")
    outdir = tmpdir.mkdir("-Tmp-nipype_ds_subs_out")
    files = []
    for n in ["ababab.n", "xabababyz.n"]:
        f = str(indir.join(n))
        files.append(f)
        open(f, "w")
    ds = nio.DataSink(
        parameterization=False,
        base_directory=str(outdir),
        substitutions=[("ababab", "ABABAB")],
        # end archoring ($) is used to assure operation on the filename
        # instead of possible temporary directories names matches
        # Patterns should be more comprehendable in the real-world usage
        # cases since paths would be quite more sensible
        regexp_substitutions=[
            (r"xABABAB(\w*)\.n$", r"a-\1-b.n"),
            ("(.*%s)[-a]([^%s]*)$" % ((os.path.sep,) * 2), r"\1!\2"),
        ],
    )
    setattr(ds.inputs, "@outdir", files)
    ds.run()
    assert sorted(
        [os.path.basename(x) for x in glob.glob(os.path.join(str(outdir), "*"))]
    ) == [
        "!-yz-b.n",
        "ABABAB.n",
    ]  # so we got re used 2nd and both patterns


@pytest.mark.parametrize(
    "case_name,kwargs_fn,absent_rel,expected_rel",
    [
        (
            "container",
            lambda base: dict(
                base_directory=str(base),
                container="olddir",
                substitutions=[("olddir", "newdir")],
            ),
            "olddir",
            os.path.join("newdir", "out", "a.txt"),
        ),
        (
            "base_directory",
            lambda base: dict(
                base_directory=str(base / "olddir"),
                substitutions=[("olddir", "newdir")],
            ),
            "olddir",
            os.path.join("newdir", "out", "a.txt"),
        ),
        (
            "nested_container",
            lambda base: dict(
                base_directory=str(base),
                container=os.path.join("nested", "olddir"),
                substitutions=[(os.path.join("nested", "olddir"), "newdir")],
            ),
            "nested",
            os.path.join("newdir", "out", "a.txt"),
        ),
        (
            "cross_boundary_regexp",
            lambda base: dict(
                base_directory=str(base),
                container="olddir",
                regexp_substitutions=[
                    (
                        rf"{re.escape(os.sep)}olddir{re.escape(os.sep)}",
                        os.sep.replace("\\", r"\\")
                        + "newdir"
                        + os.sep.replace("\\", r"\\"),
                    )
                ],
            ),
            "olddir",
            os.path.join("newdir", "out", "a.txt"),
        ),
        (
            "non_idempotent_once",
            lambda base: dict(
                base_directory=str(base),
                container="olddir",
                substitutions=[("olddir", "olddir_v2")],
            ),
            "olddir",
            os.path.join("olddir_v2", "out", "a.txt"),
        ),
        (
            "local_copy",
            lambda base: dict(
                local_copy=str(base / "olddir"),
                substitutions=[("olddir", "newdir")],
            ),
            "olddir",
            os.path.join("newdir", "out", "a.txt"),
        ),
    ],
)
def test_datasink_substitutions_no_empty_dir(
    tmp_path, case_name, kwargs_fn, absent_rel, expected_rel
):
    """Regression test for issue #3498: substitutions must not leave empty dirs."""
    src_a = tmp_path / "inputs" / "a.txt"
    src_a.parent.mkdir(parents=True)
    src_a.write_text("alpha")

    base = tmp_path / case_name
    ds = nio.DataSink(parameterization=False, **kwargs_fn(base))
    ds.inputs.out = str(src_a)
    res = ds.run()

    expected = base / expected_rel
    assert not (base / absent_rel).exists()
    assert not (base / "olddir_v2_v2").exists()
    assert expected.read_text() == "alpha"
    assert res.outputs.out_file == [str(expected)]


def test_datasink_substitutions_preserves_preexisting_and_partial(tmp_path):
    """Substitutions never remove pre-existing dirs and handle partial matches."""
    src_dir = tmp_path / "inputs"
    src_dir.mkdir()
    src_a = src_dir / "a.txt"
    src_b = src_dir / "b.txt"
    src_a.write_text("alpha")
    src_b.write_text("beta")

    # Pre-existing directory with user files is preserved untouched
    base_pre = tmp_path / "preexisting"
    existing_old = base_pre / "olddir"
    existing_old.mkdir(parents=True)
    (existing_old / "keep.txt").write_text("keep")
    ds_pre = nio.DataSink(
        base_directory=str(base_pre),
        container="olddir",
        substitutions=[("olddir", "newdir")],
        parameterization=False,
    )
    ds_pre.inputs.out = str(src_a)
    ds_pre.run()
    assert (existing_old / "keep.txt").read_text() == "keep"
    assert (base_pre / "newdir" / "out" / "a.txt").read_text() == "alpha"

    # Partial substitution across two files populates both destinations cleanly
    sep_re = re.escape(os.sep)
    sep_rep = os.sep.replace("\\", r"\\")
    base_part = tmp_path / "partial"
    ds_part = nio.DataSink(
        base_directory=str(base_part),
        container="olddir",
        regexp_substitutions=[
            (
                rf"olddir{sep_re}out{sep_re}a\.txt$",
                f"newdir{sep_rep}out{sep_rep}a.txt",
            )
        ],
        parameterization=False,
    )
    ds_part.inputs.out = [str(src_a), str(src_b)]
    ds_part.run()
    assert (base_part / "newdir" / "out" / "a.txt").read_text() == "alpha"
    assert (base_part / "olddir" / "out" / "b.txt").read_text() == "beta"


def test_datasink_substitutions_dir_relative_and_empty(tmp_path, monkeypatch):
    """Check directory sources, relative base_directory, zero outputs, and missing src."""
    src_dir = tmp_path / "inputs"
    src_folder = src_dir / "payload"
    src_folder.mkdir(parents=True)
    src_a = src_dir / "a.txt"
    src_a.write_text("alpha")
    (src_folder / "inner.txt").write_text("inner")

    # Directory source with substituted container (and remove_dest_dir=True)
    base_dir = tmp_path / "dirsrc"
    stale_dst = base_dir / "newdir" / "payload"
    stale_dst.mkdir(parents=True)
    (stale_dst / "stale.txt").write_text("stale")
    ds_dir = nio.DataSink(
        base_directory=str(base_dir),
        container="olddir",
        substitutions=[("olddir", "newdir")],
        parameterization=False,
        remove_dest_dir=True,
    )
    setattr(ds_dir.inputs, "@out", str(src_folder))
    ds_dir.run()
    assert not (base_dir / "olddir").exists()
    assert not (stale_dst / "stale.txt").exists()
    assert (stale_dst / "inner.txt").read_text() == "inner"

    # Relative base_directory resolves to absolute path without creating olddir
    base_rel = tmp_path / "relcase"
    base_rel.mkdir()
    monkeypatch.chdir(base_rel)
    ds_rel = nio.DataSink(
        base_directory="relbase",
        container="olddir",
        substitutions=[("olddir", "newdir")],
        parameterization=False,
    )
    ds_rel.inputs.out = str(src_a)
    res_rel = ds_rel.run()
    assert not (base_rel / "relbase" / "olddir").exists()
    expected_rel = os.path.abspath(os.path.join("relbase", "newdir", "out", "a.txt"))
    assert os.path.isabs(res_rel.outputs.out_file[0])
    assert res_rel.outputs.out_file == [expected_rel]
    assert os.path.isfile(expected_rel)

    # Zero outputs creates no empty directories
    base_empty = tmp_path / "empty"
    ds_empty = nio.DataSink(
        base_directory=str(base_empty),
        container="olddir",
        substitutions=[("olddir", "newdir")],
    )
    res_empty = ds_empty.run()
    assert res_empty.outputs.out_file == []
    assert not base_empty.exists()

    # Missing source path creates no empty destination directories
    base_missing = tmp_path / "missing"
    ds_missing = nio.DataSink(
        base_directory=str(base_missing),
        container="olddir",
        substitutions=[("olddir", "newdir")],
        parameterization=False,
    )
    ds_missing.inputs.out = str(src_dir / "does_not_exist.txt")
    res_missing = ds_missing.run()
    assert res_missing.outputs.out_file == []
    assert not base_missing.exists()


@pytest.fixture()
def _temp_analyze_files(tmpdir):
    """Generate temporary analyze file pair."""
    img_dir = tmpdir.mkdir("img")
    orig_img = img_dir.join("orig.img")
    orig_hdr = img_dir.join("orig.hdr")
    orig_img.open("w")
    orig_hdr.open("w")
    return orig_img.strpath, orig_hdr.strpath


def test_datasink_copydir_1(_temp_analyze_files, tmpdir):
    orig_img, orig_hdr = _temp_analyze_files
    outdir = tmpdir
    pth, fname = os.path.split(orig_img)
    ds = nio.DataSink(
        base_directory=outdir.mkdir("basedir").strpath, parameterization=False
    )
    setattr(ds.inputs, "@outdir", pth)
    ds.run()
    sep = os.path.sep
    assert tmpdir.join("basedir", pth.split(sep)[-1], fname).check()


def test_datasink_copydir_2(_temp_analyze_files, tmpdir):
    orig_img, orig_hdr = _temp_analyze_files
    pth, fname = os.path.split(orig_img)
    ds = nio.DataSink(
        base_directory=tmpdir.mkdir("basedir").strpath, parameterization=False
    )
    ds.inputs.remove_dest_dir = True
    ds.inputs.outdir = pth
    ds.run()
    sep = os.path.sep
    assert not tmpdir.join("basedir", pth.split(sep)[-1], fname).check()
    assert tmpdir.join("basedir", "outdir", pth.split(sep)[-1], fname).check()


def test_datafinder_depth(tmpdir):
    outdir = tmpdir.strpath
    os.makedirs(os.path.join(outdir, "0", "1", "2", "3"))

    df = nio.DataFinder()
    df.inputs.root_paths = os.path.join(outdir, "0")
    for min_depth in range(4):
        for max_depth in range(min_depth, 4):
            df.inputs.min_depth = min_depth
            df.inputs.max_depth = max_depth
            result = df.run()
            expected = [f"{x}" for x in range(min_depth, max_depth + 1)]
            for path, exp_fname in zip(result.outputs.out_paths, expected):
                _, fname = os.path.split(path)
                assert fname == exp_fname


def test_datafinder_unpack(tmpdir):
    outdir = tmpdir.strpath
    single_res = os.path.join(outdir, "findme.txt")
    open(single_res, "a").close()
    open(os.path.join(outdir, "dontfindme"), "a").close()

    df = nio.DataFinder()
    df.inputs.root_paths = outdir
    df.inputs.match_regex = r".+/(?P<basename>.+)\.txt"
    df.inputs.unpack_single = True
    result = df.run()
    print(result.outputs.out_paths)
    assert result.outputs.out_paths == single_res


def test_freesurfersource():
    fss = nio.FreeSurferSource()
    assert fss.inputs.hemi == "both"
    assert fss.inputs.subject_id == Undefined
    assert fss.inputs.subjects_dir == Undefined


def test_freesurfersource_incorrectdir():
    fss = nio.FreeSurferSource()
    with pytest.raises(TraitError):
        fss.inputs.subjects_dir = "path/to/no/existing/directory"


def test_jsonsink_input():
    ds = nio.JSONFileSink()
    assert ds.inputs._outputs == {}

    ds = nio.JSONFileSink(in_dict={"foo": "var"})
    assert ds.inputs.in_dict == {"foo": "var"}

    ds = nio.JSONFileSink(infields=["test"])
    assert "test" in ds.inputs.copyable_trait_names()


@pytest.mark.parametrize(
    "inputs_attributes",
    [{"new_entry": "someValue"}, {"new_entry": "someValue", "test": "testInfields"}],
)
def test_jsonsink(tmpdir, inputs_attributes):
    tmpdir.chdir()
    js = nio.JSONFileSink(infields=["test"], in_dict={"foo": "var"})
    setattr(js.inputs, "contrasts.alt", "someNestedValue")
    expected_data = {"contrasts": {"alt": "someNestedValue"}, "foo": "var"}
    for key, val in inputs_attributes.items():
        setattr(js.inputs, key, val)
        expected_data[key] = val

    res = js.run()
    with open(res.outputs.out_file) as f:
        data = simplejson.load(f)

    assert data == expected_data


# There are three reasons these tests will be skipped:
@pytest.mark.skipif(not have_pybids, reason="Pybids is not installed")
@pytest.mark.skipif(
    not dist_is_editable("pybids"), reason="Pybids is not installed in editable mode"
)
def test_bids_grabber(tmpdir):
    tmpdir.chdir()
    bg = nio.BIDSDataGrabber()
    bg.inputs.base_dir = os.path.join(datadir, "ds005")
    bg.inputs.subject = "01"
    results = bg.run()
    assert "sub-01_T1w.nii.gz" in map(os.path.basename, results.outputs.T1w)
    assert "sub-01_task-mixedgamblestask_run-01_bold.nii.gz" in map(
        os.path.basename, results.outputs.bold
    )


@pytest.mark.skipif(not have_pybids, reason="Pybids is not installed")
@pytest.mark.skipif(
    not dist_is_editable("pybids"), reason="Pybids is not installed in editable mode"
)
def test_bids_fields(tmpdir):
    tmpdir.chdir()
    bg = nio.BIDSDataGrabber(infields=["subject"], outfields=["dwi"])
    bg.inputs.base_dir = os.path.join(datadir, "ds005")
    bg.inputs.subject = "01"
    bg.inputs.output_query["dwi"] = dict(datatype="dwi")
    results = bg.run()
    assert "sub-01_dwi.nii.gz" in map(os.path.basename, results.outputs.dwi)


@pytest.mark.skipif(not have_pybids, reason="Pybids is not installed")
@pytest.mark.skipif(
    not dist_is_editable("pybids"), reason="Pybids is not installed in editable mode"
)
def test_bids_infields_outfields(tmpdir):
    tmpdir.chdir()
    infields = ["infield1", "infield2"]
    outfields = ["outfield1", "outfield2"]
    bg = nio.BIDSDataGrabber(infields=infields)
    for outfield in outfields:
        bg.inputs.output_query[outfield] = {"key": "value"}

    for infield in infields:
        assert infield in bg.inputs.traits()
        assert not (isdefined(bg.inputs.get()[infield]))

    for outfield in outfields:
        assert outfield in bg._outputs().traits()

    # now try without defining outfields
    bg = nio.BIDSDataGrabber()
    for outfield in ["T1w", "bold"]:
        assert outfield in bg._outputs().traits()


@pytest.mark.skipif(no_paramiko, reason="paramiko library is not available")
@pytest.mark.skipif(no_local_ssh, reason="SSH Server is not running")
def test_SSHDataGrabber(tmpdir):
    """Test SSHDataGrabber by connecting to localhost and collecting some data."""
    old_cwd = tmpdir.chdir()

    source_dir = tmpdir.mkdir("source")
    source_hdr = source_dir.join("somedata.hdr")
    source_dat = source_dir.join("somedata.img")
    source_hdr.ensure()  # create
    source_dat.ensure()  # create

    # ssh client that connects to localhost, current user, regardless of
    # ~/.ssh/config
    def _mock_get_ssh_client(self):
        proxy = None
        client = paramiko.SSHClient()
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect("127.0.0.1", username=os.getenv("USER"), sock=proxy, timeout=10)
        return client

    MockSSHDataGrabber = copy.copy(nio.SSHDataGrabber)
    MockSSHDataGrabber._get_ssh_client = _mock_get_ssh_client

    # grabber to get files from source_dir matching test.hdr
    ssh_grabber = MockSSHDataGrabber(infields=["test"], outfields=["test_file"])
    ssh_grabber.inputs.base_directory = str(source_dir)
    ssh_grabber.inputs.hostname = "127.0.0.1"
    ssh_grabber.inputs.field_template = dict(test_file="%s.hdr")
    ssh_grabber.inputs.template = ""
    ssh_grabber.inputs.template_args = dict(test_file=[["test"]])
    ssh_grabber.inputs.test = "somedata"
    ssh_grabber.inputs.sort_filelist = True

    runtime = ssh_grabber.run()

    # did we successfully get the header?
    assert runtime.outputs.test_file == str(tmpdir.join(source_hdr.basename))
    # did we successfully get the data?
    assert (
        tmpdir.join(source_hdr.basename)  # header file
        .new(ext=".img")  # data file
        .check(file=True, exists=True)
    )  # exists?

    old_cwd.chdir()


def test_ExportFile(tmp_path):
    test_in = tmp_path / "in.txt"
    test_in.write_text("test string", encoding='utf-8')
    i = nio.ExportFile()
    i.inputs.in_file = str(test_in)
    i.inputs.out_file = str(tmp_path / "out.tsv")
    i.inputs.check_extension = True
    with pytest.raises(RuntimeError):
        i.run()
    i.inputs.check_extension = False
    i.run()
    assert (tmp_path / "out.tsv").read_text() == "test string"
    i.inputs.out_file = str(tmp_path / "out.txt")
    i.inputs.check_extension = True
    i.run()
    assert (tmp_path / "out.txt").read_text() == "test string"
    with pytest.raises(FileExistsError):
        i.run()
    i.inputs.clobber = True
    i.run()
    assert (tmp_path / "out.txt").read_text() == "test string"
