#!/usr/bin/env sh

# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Aidan Murphy

# export some OCI annotations as env vars:

export ORG_OPENCONTAINERS_IMAGE_VERSION=$(awk -F'"' '/^__version__[[:space:]]*=/{print $2; exit}' plom_server/__init__.py)
echo ORG_OPENCONTAINERS_IMAGE_VERSION="$ORG_OPENCONTAINERS_IMAGE_VERSION"

# TODO: use gitlab's $CI_PIPELINE_CREATED_AT ?
export ORG_OPENCONTAINERS_IMAGE_CREATED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo ORG_OPENCONTAINERS_IMAGE_CREATED="$ORG_OPENCONTAINERS_IMAGE_CREATED"

# TODO: grep from .mailmap or gitlab @username? This should be contact information, not just names
export ORG_OPENCONTAINERS_IMAGE_AUTHORS=""
echo ORG_OPENCONTAINERS_IMAGE_AUTHORS="$ORG_OPENCONTAINERS_IMAGE_AUTHORS"

export ORG_OPENCONTAINERS_IMAGE_URL="https://hub.docker.com/r/plomgrading/server"
echo ORG_OPENCONTAINERS_IMAGE_URL="$ORG_OPENCONTAINERS_IMAGE_URL"

# TODO: somewhere to exclusively document the container or env vars?
export ORG_OPENCONTAINERS_IMAGE_DOCUMENTATION=""
echo ORG_OPENCONTAINERS_IMAGE_DOCUMENTATION="$ORG_OPENCONTAINERS_IMAGE_DOCUMENTATION"

# TODO: use gitlab's $CI_PROJECT_URL?
export ORG_OPENCONTAINERS_IMAGE_SOURCE="https://gitlab.com/plom/plom/"
echo ORG_OPENCONTAINERS_IMAGE_SOURCE="$ORG_OPENCONTAINERS_IMAGE_SOURCE"

# TODO: I think the git hash is sufficient? use gitlab's $CI_COMMIT_SHA?
export ORG_OPENCONTAINERS_IMAGE_REVISION="$(git rev-parse HEAD)"
echo ORG_OPENCONTAINERS_IMAGE_REVISION="$ORG_OPENCONTAINERS_IMAGE_REVISION"

# vendor and authors are the same, so leave this blank
export ORG_OPENCONTAINERS_IMAGE_VENDOR=""
echo ORG_OPENCONTAINERS_IMAGE_VENDOR="$ORG_OPENCONTAINERS_IMAGE_VENDOR"

# TODO: probably some way to get this from the LICENSE.md, or pyproject.toml
export ORG_OPENCONTAINERS_IMAGE_LICENSES="AGPL-3.0-or-later"
echo ORG_OPENCONTAINERS_IMAGE_LICENSES="$ORG_OPENCONTAINERS_IMAGE_LICENSES"

# not relevant
# export ORG_OPENCONTAINERS_IMAGE_REF_NAME=""

# TODO: scrape from pyproject.toml?
export ORG_OPENCONTAINERS_IMAGE_TITLE="Plom"
echo ORG_OPENCONTAINERS_IMAGE_TITLE="$ORG_OPENCONTAINERS_IMAGE_TITLE"

export ORG_OPENCONTAINERS_IMAGE_DESCRIPTION="Plom is Paperless Open Marking"
echo ORG_OPENCONTAINERS_IMAGE_DESCRIPTION="$ORG_OPENCONTAINERS_IMAGE_DESCRIPTION"

# WET: see Containerfile
# this must be the fully qualified uri - don't assume it's docker
export ORG_OPENCONTAINERS_IMAGE_BASE_NAME="docker.io/library/ubuntu:24.04"
echo ORG_OPENCONTAINERS_IMAGE_BASE_NAME="$ORG_OPENCONTAINERS_IMAGE_BASE_NAME"

# this *must* be correct - i.e., inject this into the container build
export ORG_OPENCONTAINERS_IMAGE_BASE_DIGEST="$(docker buildx imagetools inspect $ORG_OPENCONTAINERS_IMAGE_BASE_NAME | awk '/^Digest:/{print $2; exit}')"
echo ORG_OPENCONTAINERS_IMAGE_BASE_DIGEST="$ORG_OPENCONTAINERS_IMAGE_BASE_DIGEST"
