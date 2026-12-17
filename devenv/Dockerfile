# Conary dev container. Fedora 45 is the current stable release (46 is rawhide).
FROM fedora:45
RUN dnf install -y --setopt=install_weak_deps=False \
        python3 python3-devel python3.11 python3-cython python3-pytest python3-pytest-timeout \
        python3-pyflakes python3-pycryptodomex python3-rpm python3-psycopg2 python3-webob gcc glibc-static make git openssl openssl-devel zlib-devel sqlite-devel \
        elfutils-libelf-devel which findutils diffutils file \
        cpio rpm-build patch unzip xz-lzma-compat python-unversioned-command \
        squid cmake lzop breezy desktop-file-utils python3-setuptools libcap libcap-devel gcc-c++ popt-devel perl-File-Find genisoimage \
        cvs mercurial subversion perl-CGI \
        postgresql-server python3-gunicorn nginx \
        dosfstools mtools e2fsprogs util-linux dracut dnf5-plugins \
    && dnf clean all \
    && git config --system --add safe.directory '*' \
    && setcap cap_sys_chroot=ep "$(readlink -f /usr/bin/python3)"
# The RPM capsule tests need to chroot as the non-root test user; this file
# capability on the container's python is what conary_test.requireChroot checks.
# rMake's build users: the server runs as rmake, chroot builds as rmake-chroot
# (rootfactory.createRmakeUsers, commands/chroothelper). System accounts: no
# home, no login shell, uids below 1000 so they never clash with a host uid.
RUN useradd --system -M -s /sbin/nologin rmake \
    && useradd --system -M -s /sbin/nologin rmake-chroot
# devenv/run runs as the invoking host user; give that uid/gid a passwd and
# group entry so getpwuid/getgrgid work (file ownership tests). Reuse an
# existing group with that gid (Fedora gid 20 is games).
ARG DEV_UID=1000
ARG DEV_GID=1000
RUN (getent group "$DEV_GID" >/dev/null || groupadd -g "$DEV_GID" devgroup) \
    && (getent passwd "$DEV_UID" >/dev/null \
        || useradd -u "$DEV_UID" -g "$DEV_GID" -M -d /tmp -s /bin/bash -K UID_MIN=1 devuser)
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /src
