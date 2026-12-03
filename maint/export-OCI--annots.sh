

# export some OCI annotations as env vars:

export ORG_OPENCONTAINERS_IMAGE_VERSION=$(awk -F'"' '/^__version__[[:space:]]*=/{print $2; exit}' plom_server/__init__.py)

# TODO: use gitlab's $CI_PIPELINE_CREATED_AT ?
export ORG_OPENCONTAINER_IMAGE_CREATED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# grep somewhere from project - this should be contact information, not just names
export ORG_OPENCONTAINERS_IMAGE_AUTHORS="TODO"

export ORG_OPENCONTAINERS_IMAGE_URL="https://hub.docker.com/r/plomgrading/server"

# TODO: somewhere to exclusively document the container or env vars?
export ORG_OPENCONTAINERS_IMAGE_DOCUMENTATION="TODO"

# TODO: use gitlab's $CI_PROJECT_URL?
export ORG_OPENCONTAINER_IMAGE_SOURCE="https://gitlab.com/plom/plom/"

# TODO: I think the git hash is sufficient? use gitlab's $CI_COMMIT_SHA?
export ORG_OPENCONTAINER_IMAGE_REVISION="$(git rev-parse HEAD)"

export ORG_OPENCONTAINER_IMAGE_VENDOR=""

# TODO: probably some way to get this from the LICENSE.md, or pyproject.toml
export ORG_OPENCONTAINER_IMAGE_LICENSES="AGPL-3.0-or-later"

# not relevant
# export ORG_OPENCONTAINER_IMAGE_REF_NAME=""

# TODO: scrape from pyproject.toml?
export ORG_OPENCONTAINER_IMAGE_TITLE="Plom"

export ORG_OPENCONTAINER_IMAGE_DESCRIPTION="Plom is Paperless Open Marking"

# WET: see Containerfile
export ORG_OPENCONTAINER_IMAGE_BASE_NAME="docker.io/ubuntu:24.04"

# TODO: probably better not to specify this unless we can guarantee it's correct
# i.e., we need to inject this into the Containerfile before building...
# export ORG_OPENCONTAINER_IMAGE_BASE_DIGEST="$(docker buildx imagetools inspect $ORG_OPENCONTAINER_IMAGE_BASE_NAME)"

