# shellcheck shell=bash disable=SC2034,SC2154
# Sourced by the proxies of the tools that the runner installs during a job.

TOOL_LIB="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
TOOL_ROOT=/opt/runner-tools
TOOL_ARCH=$(uname -m | sed 's/x86_64/amd64/; s/aarch64/arm64/')
CHECKSUM_MISMATCH=90

# tool_version <tool>: the default version of the tool.
tool_version() {
    awk -v tool="$1" '$1 == tool { print $2; exit }' "${TOOL_LIB}/checksums"
}

# tool_dir <tool> <version>: the directory that holds this version of the tool.
tool_dir() {
    echo "${TOOL_ROOT}/$1-${2//[^0-9A-Za-z.+-]/_}"
}

# vendor_checksum <url> <file name>: the checksum of the file in the checksum file of the vendor.
# Prints nothing when the vendor has none.
vendor_checksum() {
    curl -fsSL --retry 3 "$1" 2> /dev/null | awk -v name="$2" '
        (NF == 1 || $2 == name || $2 == "*" name) && length($1) == 64 && $1 !~ /[^0-9A-Fa-f]/ {
            print tolower($1)
            exit
        }' || true
}

# fetch <tool> <version> <url> <checksums url> <destination>
#
# A file that differs from its checksum ends the job. A version that the user sets can be older
# than the checksum files of its vendor: it installs with a warning.
fetch() {
    local tool=$1 version=$2 url=$3 checksums_url=$4 dest=$5 expected actual

    curl -fsSL --retry 3 -o "${dest}" "${url}" || return 1

    expected=$(awk -v tool="${tool}" -v version="${version}" -v arch="${TOOL_ARCH}" \
        '$1 == tool && $2 == version && $3 == arch { print $4 }' \
        "${TOOL_LIB}/checksums" "${TOOL_LIB}/checksums-stategraph")
    if [ -z "${expected}" ]; then
        expected=$(vendor_checksum "${checksums_url}" "${url##*/}")
    fi
    if [ -z "${expected}" ]; then
        echo "WARNING: no checksum found for ${tool} ${version}, the download is not verified." >&2
        return 0
    fi

    actual=$(sha256sum "${dest}" | cut -d ' ' -f 1)
    if [ "${actual}" != "${expected}" ]; then
        rm -f "${dest}"
        echo "ERROR: the checksum of ${url} is ${actual}, expected ${expected}. ${tool} ${version} is not installed." >&2
        return "${CHECKSUM_MISMATCH}"
    fi
}

# install_tool <directory> <command...>
#
# Runs the command with the directory as its last argument, once for each directory. Parallel
# steps wait for the first one. The output goes to stderr, because stdout belongs to the tool.
install_tool() {
    local dir=$1 status=0
    shift

    if [ ! -e "${dir}/.installed" ]; then
        mkdir -p "${TOOL_ROOT}"
        exec 9> "${dir}.lock"
        flock 9
        if [ ! -e "${dir}/.installed" ]; then
            rm -rf "${dir}"
            mkdir -p "${dir}"
            "$@" "${dir}" >&2 9>&- || status=$?
            if [ "${status}" -eq 0 ]; then
                touch "${dir}/.installed"
            fi
        fi
        exec 9>&-
    fi
    return "${status}"
}

# install_or_use <bundled binary> <directory> <binary in the directory> <command...>
#
# Sets TOOL_BIN to the binary to run. A version that does not install or start, for example because
# it does not support the Python of the image, falls back to the bundled one for the whole job.
install_or_use() {
    local bundled=$1 dir=$2 bin=$3 status=0
    shift 3

    TOOL_BIN="${dir}/${bin}"
    if [ ! -e "${dir}.failed" ]; then
        install_tool "${dir}" "$@" || status=$?
        if [ "${status}" -eq "${CHECKSUM_MISMATCH}" ]; then
            exit 1
        elif [ "${status}" -ne 0 ]; then
            touch "${dir}.failed"
        fi
    fi
    if [ -e "${dir}.failed" ]; then
        echo "WARNING: ${dir##*/} did not install, the version of the image runs instead." >&2
        TOOL_BIN="${bundled}"
    fi
}

# install_python <directory>, with the pip arguments in PIP_ARGS.
install_python() {
    python3 -m venv "$1" && "$1/bin/pip" install --disable-pip-version-check --no-cache-dir "${PIP_ARGS[@]}"
}
