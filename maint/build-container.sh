#!/usr/bin/env sh

# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Aidan Murphy

# Run from the project root to build the Plom server container image:
#    ./maint/build-container.sh myregistry/my_plom_img_name:0.1.0
# --push is optional and pushes the built image directly to the registry.

if [ "$#" -ne 1 ] && [ "$#" -ne 2 ]; then
	echo "Usage: $0 <image_reference> [--push]"
	exit 1
fi

if [ -z "$1" ]; then
	echo "must provide a non-empty reference for built image"
	exit 1
fi

if [ -n "$2" ] && [ "$2" != "--push" ]; then
	echo '"--push" is the only acceptable flag'
	exit 1
fi

IMAGE_REF="$1"
PUSH="$2"

##################################################################
# gather container annotations

ORG_OPENCONTAINERS_IMAGE_VERSION=$(awk -F'"' '/^__version__[[:space:]]*=/{print $2; exit}' plom_server/__init__.py)

ORG_OPENCONTAINERS_IMAGE_CREATED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# TODO: grep from .mailmap or gitlab @username? This should be contact information, not just names
ORG_OPENCONTAINERS_IMAGE_AUTHORS=""

ORG_OPENCONTAINERS_IMAGE_URL="https://hub.docker.com/r/plomgrading/server"

# TODO: somewhere to exclusively document the container or env vars?
ORG_OPENCONTAINERS_IMAGE_DOCUMENTATION=""

ORG_OPENCONTAINERS_IMAGE_SOURCE=$(awk -F'"' '/^Repository[[:space:]]*=/{print $2; exit}' pyproject.toml)

ORG_OPENCONTAINERS_IMAGE_REVISION="$(git rev-parse HEAD)"

# vendor and authors are the same, so leave this blank
ORG_OPENCONTAINERS_IMAGE_VENDOR=""

ORG_OPENCONTAINERS_IMAGE_LICENSES=$(awk -F'"' '/^license[[:space:]]*=/{print $2; exit}' pyproject.toml)

# not relevant
# ORG_OPENCONTAINERS_IMAGE_REF_NAME=""

ORG_OPENCONTAINERS_IMAGE_TITLE=$(awk -F"'" '/^name[[:space:]]*=/{print $2; exit}' pyproject.toml)

ORG_OPENCONTAINERS_IMAGE_DESCRIPTION=$(awk -F"'" '/^description[[:space:]]*=/{print $2; exit}' pyproject.toml)

ORG_OPENCONTAINERS_IMAGE_BASE_NAME="$(awk -F'"' '/^ARG[[:space:]]BASE_IMAGE*=/{print $2; exit}' Containerfile)"

# this *must* be correct - i.e., inject this into the container build
ORG_OPENCONTAINERS_IMAGE_BASE_DIGEST=$(docker buildx imagetools inspect $ORG_OPENCONTAINERS_IMAGE_BASE_NAME | awk '/^Digest:/{print $2; exit}')

##################################################################
# actually build the image

BASE_IMAGE="${ORG_OPENCONTAINERS_IMAGE_BASE_NAME}@${ORG_OPENCONTAINERS_IMAGE_BASE_DIGEST}"
echo "Using base image ${BASE_IMAGE}"

# TODO: probably a better way to do this, but it needs to run in bare shell, not bash
docker build --build-arg BASE_IMAGE=${BASE_IMAGE} \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.version=$ORG_OPENCONTAINERS_IMAGE_VERSION" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.created=$ORG_OPENCONTAINERS_IMAGE_CREATED" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.authors=$ORG_OPENCONTAINERS_IMAGE_AUTHORS" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.url=$ORG_OPENCONTAINERS_IMAGE_URL" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.documentation=$ORG_OPENCONTAINERS_IMAGE_DOCUMENTATION" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.source=$ORG_OPENCONTAINERS_IMAGE_SOURCE" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.revision=$ORG_OPENCONTAINERS_IMAGE_REVISION" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.vendor=$ORG_OPENCONTAINERS_IMAGE_VENDOR" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.licenses=$ORG_OPENCONTAINERS_IMAGE_LICENSES" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.title=$ORG_OPENCONTAINERS_IMAGE_TITLE" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.description=$ORG_OPENCONTAINERS_IMAGE_DESCRIPTION" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.base.name=$ORG_OPENCONTAINERS_IMAGE_BASE_NAME" \
       --annotation "manifest,manifest-descriptor:org.opencontainers.image.base.digest=$ORG_OPENCONTAINERS_IMAGE_BASE_DIGEST" \
       --label "org.opencontainers.image.version=$ORG_OPENCONTAINERS_IMAGE_VERSION" \
       --label "org.opencontainers.image.created=$ORG_OPENCONTAINERS_IMAGE_CREATED" \
       --label "org.opencontainers.image.authors=$ORG_OPENCONTAINERS_IMAGE_AUTHORS" \
       --label "org.opencontainers.image.url=$ORG_OPENCONTAINERS_IMAGE_URL" \
       --label "org.opencontainers.image.documentation=$ORG_OPENCONTAINERS_IMAGE_DOCUMENTATION" \
       --label "org.opencontainers.image.source=$ORG_OPENCONTAINERS_IMAGE_SOURCE" \
       --label "org.opencontainers.image.revision=$ORG_OPENCONTAINERS_IMAGE_REVISION" \
       --label "org.opencontainers.image.vendor=$ORG_OPENCONTAINERS_IMAGE_VENDOR" \
       --label "org.opencontainers.image.licenses=$ORG_OPENCONTAINERS_IMAGE_LICENSES" \
       --label "org.opencontainers.image.title=$ORG_OPENCONTAINERS_IMAGE_TITLE" \
       --label "org.opencontainers.image.description=$ORG_OPENCONTAINERS_IMAGE_DESCRIPTION" \
       --label "org.opencontainers.image.base.name=$ORG_OPENCONTAINERS_IMAGE_BASE_NAME" \
       --label "org.opencontainers.image.base.digest=$ORG_OPENCONTAINERS_IMAGE_BASE_DIGEST" \
       --tag $IMAGE_REF . -f Containerfile $PUSH
