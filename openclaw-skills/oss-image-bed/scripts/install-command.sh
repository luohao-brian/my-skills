#!/bin/bash
# Bind the installed command to this skill and a prepared virtual environment.
set -eu
if [[ $# -lt 2 || $# -gt 3 || "$1" != /* || "$2" != /* ]]; then
    echo "Usage: bash install-command.sh /path/to/venv /path/to/bin [--login | /path/to/trusted.env]" >&2
    exit 2
fi
python_bin="$1/bin/python"
target="$2/oss-image-bed"
config=${3:-}
script="$(cd "$(dirname "$0")" && pwd -P)/image_bed.py"
[[ -f "$script" && -x "$python_bin" ]] || { echo "Missing script or virtual environment" >&2; exit 1; }
if [[ -n $config && $config != --login && ( $config != /* || ! -f $config || ! -r $config ) ]]; then
    echo "Expected an absolute, readable environment file" >&2
    exit 2
fi
"$python_bin" -IB -c 'import sys, requests, importlib.util as u
if sys.prefix == sys.base_prefix or not any(u.find_spec(m) for m in ("tos", "oss2")):
    sys.exit("Prepare a virtual environment with the storage SDK first")'
mkdir -p "$2"
marker='# Managed by oss-image-bed/scripts/install-command.sh'
if [[ -e "$target" || -L "$target" ]]; then
    if [[ ! -f "$target" || -L "$target" ]] || ! grep -Fxq "$marker" "$target"; then
        echo "Existing command is not managed by this installer" >&2
        exit 1
    fi
fi
tmp=$(mktemp "$target.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
{
    printf '#!/bin/bash\n%s\nset -eu\npython_bin=%q\nscript=%q\nconfig=%q\n' "$marker" "$python_bin" "$script" "$config"
    cat <<'COMMAND'
if [[ $config == --login ]]; then
    if [[ -z ${IMAGE_BED_PROVIDER:-} || -z ${IMAGE_BED_ACCESS_KEY:-} || -z ${IMAGE_BED_SECRET_KEY:-} ||
          -z ${IMAGE_BED_BUCKET:-} || -z ${IMAGE_BED_REGION:-} ]]; then
        exec /bin/bash -lc 'exec "$@"' oss-image-bed "$python_bin" -IB "$script" "$@"
    fi
elif [[ -n $config ]]; then
    # Read only the image-bed exports. The agent shell may filter credentials.
    keys=(IMAGE_BED_PROVIDER IMAGE_BED_ACCESS_KEY IMAGE_BED_SECRET_KEY IMAGE_BED_REGION
          IMAGE_BED_BUCKET IMAGE_BED_ENDPOINT IMAGE_BED_CUSTOM_DOMAIN)
    unset "${keys[@]}"
    while IFS= read -r -d '' pair; do
        export "$pair"
    done < <(
        set +u
        source "$config" >/dev/null || exit 1
        for key in "${keys[@]}"; do
            [[ -z ${!key} ]] || printf '%s=%s\0' "$key" "${!key}"
        done
    )
fi
exec "$python_bin" -IB "$script" "$@"
COMMAND
} > "$tmp"
/bin/bash -n "$tmp"
chmod 755 "$tmp"
if [[ ! -x "$target" ]] || ! cmp -s "$target" "$tmp"; then
    mv -f "$tmp" "$target"
fi
