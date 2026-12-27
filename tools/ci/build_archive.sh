#!/bin/bash

echo "Building archive"

source tools/ci/activate.sh

set -eu

# Required dependencies
echo "INSTALL_TYPE = $INSTALL_TYPE"

set -x

if [ "$INSTALL_TYPE" == "sdist" ]; then
    python setup.py egg_info  # check egg_info while we're here
    python setup.py sdist
    ARCHIVE=$( ls dist/*.tar.gz )
    export ARCHIVE
elif [ "$INSTALL_TYPE" == "wheel" ]; then
    python setup.py bdist_wheel
    ARCHIVE=$( ls dist/*.whl )
    export ARCHIVE
elif [ "$INSTALL_TYPE" == "archive" ]; then
    export ARCHIVE="package.tar.gz"
    git archive -o $ARCHIVE HEAD
elif [ "$INSTALL_TYPE" == "pip" ]; then
    export ARCHIVE="."
fi

set +eux
