# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

# autoxml generates __init__ and assigns these attributes at runtime.
# pyright: reportUninitializedInstanceVariable=false

import pisi
import pisi.version
import pisi.pxml.autoxml as autoxml


class Relation(metaclass=autoxml.autoxml):
    s_Package = [autoxml.String, autoxml.MANDATORY]
    package: "str"
    a_version = [autoxml.String, autoxml.OPTIONAL]
    version: "str | None"
    a_versionFrom = [autoxml.String, autoxml.OPTIONAL]
    versionFrom: "str | None"
    a_versionTo = [autoxml.String, autoxml.OPTIONAL]
    versionTo: "str | None"
    a_release = [autoxml.String, autoxml.OPTIONAL]
    release: "str | None"
    a_releaseFrom = [autoxml.String, autoxml.OPTIONAL]
    releaseFrom: "str | None"
    a_releaseTo = [autoxml.String, autoxml.OPTIONAL]
    releaseTo: "str | None"

    def satisfies_relation(self, version, release):
        if self.version and version != self.version:
            return False
        else:
            v = pisi.version.make_version(version)

            if self.versionFrom and v < pisi.version.make_version(self.versionFrom):
                return False

            if self.versionTo and v > pisi.version.make_version(self.versionTo):
                return False

        if self.release and release != self.release:
            return False
        else:
            r = int(release)

            if self.releaseFrom and r < int(self.releaseFrom):
                return False

            if self.releaseTo and r > int(self.releaseTo):
                return False

        return True


def installed_package_satisfies(relation):
    # Local import to break the relation <-> db import cycle.
    import pisi.db

    installdb = pisi.db.installdb.InstallDB()
    pkg_name = relation.package
    if hasattr(relation, "type") and relation.type == "pkgconfig":
        pkg = installdb.get_package_by_pkgconfig(pkg_name)
        if pkg:
            return relation.satisfies_relation(pkg.version, pkg.release)
        else:
            return False
    elif hasattr(relation, "type") and relation.type == "pkgconfig32":
        pkg = installdb.get_package_by_pkgconfig32(pkg_name)
        if pkg:
            return relation.satisfies_relation(pkg.version, pkg.release)
        else:
            return False
    if not installdb.has_package(pkg_name):
        return False
    else:
        pkg = installdb.get_package(pkg_name)
        return relation.satisfies_relation(pkg.version, pkg.release)
