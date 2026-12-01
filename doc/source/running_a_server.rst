.. Plom documentation
   Copyright (C) 2022-2024, 2026 Colin B. Macdonald
   Copyright (C) 2023 Philip D. Loewen
   Copyright (C) 2026 Aidan Murphy
   Copyright (C) 2026 Deep Shah
   SPDX-License-Identifier: AGPL-3.0-or-later

Running your own server
=======================

Plom has several components.  One of these is the Plom server,
used both for preparing new assessments and for coordinating grading.

This page details running a publicly exposed server for production use
with **live data**. If you are interested in running a server for
non-production use, please see
:doc:`Installing the Plom Server <install-server>`.

.. note::
    We're not experts on hosting services.  The following are some
    suggestions and things Plom server admins should keep in mind,
    based on our experience.  Your mileage may vary!


Containerisation
----------------
Each Plom container requires its own database.  Currently these are
limited to PostgreSQL.  One can either run one PostgreSQL server container
per Plom container, or share a PostgreSQL server between multiple Plom
containers.
Each Plom server release is documented on
`gitlab <https://gitlab.com/plom/plom/-/releases>`_, and container images
are available and currently hosted on DockerHub.


Databases
---------
PostgreSQL is the only officially supported database backend. Plom's startup
patterns were developed with Postgres in mind, in particular they assume
the provided database credentials are sufficient to create a new database, and
then immediately read and write to it.

MySQL and MariaDB aren't officially supported, though could be made to work
by an enthusiastic sys-admin. As of December 1st 2026, you would need
to clone the Plom server repository, uncomment the `mysqlclient` deps
in requirements.txt and pyproject.toml, and rebuild the container.

SQLite isn't officially supported, and doesn't work.

Database configuration is performed through environment variables, pick a backend::

    PLOM_DATABASE_BACKEND=postgres
    PLOM_DATABASE_BACKEND=mysql
    PLOM_DATABASE_BACKEND=sqlite

Then configure as appropriate. For example::

    PLOM_DATABASE_NAME=my_plom_db
    PLOM_DATABASE_USER=my_username
    PLOM_DATABASE_PASSWORD=my_password
    PLOM_DATABASE_HOSTNAME=my_postgres_container
    PLOM_DATABASE_PORT=my_nonstandard_port

External ML service
-------------------
Optional features such as examinee ID prediction and MCQ checkbox detection use an external
`lightweight-compute-server <https://gitlab.com/plom/lightweight-compute-server>`_ ML service.
For the provided ``compose.yaml``, set its base URL and bearer token in the
private, git-ignored ``.env`` file::

    PLOM_ML_SERVICE_URL=https://ml.example.edu
    PLOM_ML_SERVICE_TOKEN=replace-with-the-issued-token

Use the base URL without ``/docs`` or ``/omr/infer``, keep the token secret,
and restart Plom after changing either value.

Security
--------
While the Plom container contains some security measures, it
would be unsafe (and irresponsible) to expose the minimally viable
``plom``+``postgres`` containers on a public network without a reverse-proxy.
`Nginx <https://docs.nginx.com/nginx/admin-guide/web-server/reverse-proxy/>`_,
and `Apache <https://httpd.apache.org/docs/2.4/howto/reverse_proxy.html>`_
are both good options for a reverse proxy.

Backups
-------
Make them. An idealised Plom container is stateless, but the current
iteration unfortunately carries some state: you
should backup the container volume of the Plom container and appropriate backups
of the database.

OrcaSequestration
-----------------
The Plom project provides some scripts for deploying and managing production
servers, contained in the
`OrcaSequestration <https://gitlab.com/plom/orcasequestration>`_.
repository.

These orca scripts are designed to be easy to use and broadly applicable,
at the cost of some efficiency (e.g., it's not necessary for each
plom container to have a separate nginx reverse-proxy, but this simplifies
deployment for the admin).  This approach is subject to change and patches are welcome.
