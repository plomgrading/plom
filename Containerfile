# SPDX-License-Identifier: FSFAP
# Copyright (C) 2019-2023 Andrew Rechnitzer
# Copyright (C) 2019-2026 Colin B. Macdonald
# Copyright (C) 2021 Peter Lee
# Copyright (C) 2023 Julian Lapenna
# Copyright (C) 2026 Aidan Murphy
#
# Copying and distribution of this file, with or without modification,
# are permitted in any medium without royalty provided the copyright
# notice and this notice are preserved.  This file is offered as-is,
# without any warranty.

# use the fully qualified ref name - don't assume it's docker
ARG BASE_IMAGE="docker.io/library/ubuntu:24.04"
FROM ${BASE_IMAGE}
# Core deps for Plom server
RUN apt-get -y update && \
    DEBIAN_FRONTEND=noninteractive apt-get -y install tzdata && \
    apt-get --no-install-recommends -y install \
        cmake make g++ \
        dvipng latexmk texlive-latex-extra texlive-fonts-recommended texlive-pictures \
        libpango-1.0-0 libpangocairo-1.0-0 \
	pkg-config default-libmysqlclient-dev \
        git file \
        python3 \
        python3-dev \
        python3-pip \
        python3-setuptools \
        python3-wheel \
        python3-pytest && \
    apt-get -yq autoclean

# Core python deps for Plom server
COPY requirements.txt /src/
WORKDIR /src
ENV PIP_BREAK_SYSTEM_PACKAGES=1
# RUN pip install -U --no-cache-dir pip
# --ignore-installed: don't try to uninstall system packages (i.e., "packaging")
RUN pip install --no-cache-dir --ignore-installed -r requirements.txt

# Minimal deps for Qt, e.g., to support installing client inside container for testing
RUN apt-get -y update && \
    apt-get --no-install-recommends -y install \
    libgl1 libxcb-cursor0 libegl1 libxkbcommon0 libdbus-1-3 \
    libglib2.0-0  && \
    apt-get -yq autoclean

# Plom source code
COPY . /src
RUN pip install --no-cache-dir .

# Pre-populate js/css so the running container is more self-contained
# (see also settings.py file where this path also appears)
RUN mkdir -p /var/lib/plom/static && \
    python3 plom_server/get_js.py /var/lib/plom/static

# Container state should be written here
RUN mkdir /exam

# non-root user
RUN useradd --create-home --uid 1001 plom && \
    chown plom:plom /exam

# WET: manually enter $HOME because it's not set until the user opens a shell
ENV PATH="/home/plom/.local/bin:$PATH"

USER plom
EXPOSE 8000
WORKDIR /exam
CMD ["plom-server"]
