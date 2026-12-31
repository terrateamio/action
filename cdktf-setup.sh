#!/usr/bin/env bash

set -e

. /usr/local/proxy/lib/install.sh

NODE_VERSION=$(tool_version node)
NODE_DIR=$(tool_dir node "${NODE_VERSION}")
CDKTF_LOCK="${TOOL_LIB}/cdktf"

install_node() {
    local base="https://nodejs.org/dist/v${NODE_VERSION}"

    fetch node "${NODE_VERSION}" "${base}/node-v${NODE_VERSION}-linux-${TOOL_ARCH/amd64/x64}.tar.gz" \
        "${base}/SHASUMS256.txt" "$1/node.tar.gz" \
        && tar -C "$1" --strip-components=1 -xzf "$1/node.tar.gz" \
        && rm -f "$1/node.tar.gz"
}

install_tool "${NODE_DIR}" install_node
ln -sfn "${NODE_DIR}" /usr/local/node
ln -sf /usr/local/node/bin/* /usr/local/bin/

# The CLI goes into the node_modules of the repository, where the code of a stack finds `cdktf` and
# `constructs`. A repository with npm files of its own keeps them, and gets the same version.
if [ -z "${CDKTF_VERSION:-}" ] && [ ! -e package.json ] && [ ! -e package-lock.json ] && [ ! -e node_modules ]; then
    cp "${CDKTF_LOCK}/package.json" "${CDKTF_LOCK}/package-lock.json" .
    PACKAGE=()
else
    PACKAGE=("cdktf-cli@${CDKTF_VERSION:-$(jq -r '.dependencies["cdktf-cli"]' "${CDKTF_LOCK}/package.json")}")
fi

# Retry a few times, in case the network is fickle.
npm install "${PACKAGE[@]}" \
    || npm install "${PACKAGE[@]}" \
    || npm install "${PACKAGE[@]}" \
    || npm install "${PACKAGE[@]}"
