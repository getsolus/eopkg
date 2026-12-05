# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

# autoxml generates __init__ and assigns these attributes at runtime.
# pyright: reportUninitializedInstanceVariable=false

import os
import time
from functools import cmp_to_key

from pisi import context as ctx
from pisi import Error
from pisi import translate as _
from pisi.events import Operation as EventOperation
from pisi.pxml import autoxml, xmlfile


# Valid package operations
_HISTORY_OPERATIONS = frozenset(
    op.value.name
    for op in (
        EventOperation.INSTALL,
        EventOperation.REINSTALL,
        EventOperation.UPGRADE,
        EventOperation.DOWNGRADE,
        EventOperation.REMOVE,
        EventOperation.SNAPSHOT,
    )
)

# Valid history operations
_LOGGABLE_OPERATIONS = frozenset(
    op.value.name
    for op in (
        EventOperation.INSTALL,
        EventOperation.UPGRADE,
        EventOperation.REMOVE,
        EventOperation.SNAPSHOT,
        EventOperation.TAKEBACK,
        EventOperation.REPOUPDATE,
    )
)


class PackageInfo(metaclass=autoxml.autoxml):
    a_version = [autoxml.String, autoxml.MANDATORY]
    version: "str"
    a_release = [autoxml.String, autoxml.MANDATORY]
    release: "str"

    def __str__(self):
        # FIXME: Do not get these from the config file
        distro_id = ctx.config.values.general.distribution_id
        arch = ctx.config.values.general.architecture

        return "-".join((self.version, self.release, distro_id, arch))


class Repo(metaclass=autoxml.autoxml):
    a_operation = [autoxml.String, autoxml.MANDATORY]
    operation: "str"

    t_Name = [autoxml.String, autoxml.MANDATORY]
    name: "str"
    t_Uri = [autoxml.String, autoxml.MANDATORY]
    uri: "str"

    def __str__(self):
        # "update", "remove", "add"
        operation = ""
        if self.operation == "update":
            return _("%s repository is updated.") % self.name
        elif self.operation == "add":
            pass  # TBD
        elif self.operation == "remove":
            pass  # TBD


class Package(metaclass=autoxml.autoxml):
    a_operation = [autoxml.String, autoxml.MANDATORY]
    operation: "str"
    a_type = [autoxml.String, autoxml.OPTIONAL]
    type: "str | None"

    t_Name = [autoxml.String, autoxml.MANDATORY]
    name: "str"
    t_Before = [PackageInfo, autoxml.OPTIONAL]
    before: "PackageInfo | None"
    t_After = [PackageInfo, autoxml.OPTIONAL]
    after: "PackageInfo | None"

    def __str__(self):
        # "upgrade", "remove", "install", "reinstall", "downgrade"
        operation = ""
        if self.operation == "upgrade":
            if self.type == "delta":
                return _("%s is upgraded from %s to %s with delta.") % (
                    self.name,
                    self.before,
                    self.after,
                )
            else:
                return _("%s is upgraded from %s to %s.") % (
                    self.name,
                    self.before,
                    self.after,
                )
        elif self.operation == "remove":
            return _("%s %s is removed.") % (self.name, self.before)
        elif self.operation == "install":
            return _("%s %s is installed.") % (self.name, self.after)
        elif self.operation == "reinstall":
            return _("%s %s is reinstalled.") % (self.name, self.after)
        elif self.operation == "downgrade":
            return _("%s is downgraded from %s to %s.") % (
                self.name,
                self.before,
                self.after,
            )
        else:
            return ""


class Operation(metaclass=autoxml.autoxml):
    a_type = [autoxml.String, autoxml.MANDATORY]
    type: "str"
    a_date = [autoxml.String, autoxml.MANDATORY]
    date: "str"
    a_time = [autoxml.String, autoxml.MANDATORY]
    time: "str"

    t_Packages = [[Package], autoxml.OPTIONAL, "Package"]
    packages: "list[Package]"
    t_Repos = [[Repo], autoxml.OPTIONAL, "Repository"]
    repos: "list[Repo]"

    def __str__(self):
        return self.type


class History(xmlfile.XmlFile, metaclass=autoxml.autoxml):
    tag = "PISI"

    t_Operation = [Operation, autoxml.MANDATORY]
    operation: "Operation"

    def create(self, operation):
        if operation not in _LOGGABLE_OPERATIONS:
            raise Error(_("Unknown package operation"))

        opno = self._get_latest()
        self.histfile = "%s_%s.xml" % (opno, operation)

        year, month, day, hour, minute = time.localtime()[0:5]
        self.operation.type = operation
        self.operation.date = "%s-%02d-%02d" % (year, month, day)
        self.operation.time = "%02d:%02d" % (hour, minute)
        self.operation.no = opno

    def update_repo(self, name, uri, operation=None):
        repo = Repo()
        repo.operation = operation
        repo.name = name
        repo.uri = uri
        self.operation.repos.append(repo)

    # @param otype is currently only used to hold if an upgrade is from "delta"
    def add(self, pkgBefore=None, pkgAfter=None, operation=None, otype=None):
        if operation not in _HISTORY_OPERATIONS:
            raise Error(_("Unknown package operation"))

        package = Package()
        package.operation = operation
        package.type = otype
        package.name = (pkgAfter and pkgAfter.name) or (pkgBefore and pkgBefore.name)

        if not pkgBefore:
            package.before = None

        if not pkgAfter:
            package.after = None

        for histInfo, pkgInfo in [
            (package.before, pkgBefore),
            (package.after, pkgAfter),
        ]:
            if pkgInfo:
                histInfo.version = str(pkgInfo.version)
                histInfo.release = str(pkgInfo.release)

        self.operation.packages.append(package)

    def update(self):
        self.write(os.path.join("%s/%s", ctx.config.history_dir(), self.histfile))

    def _get_latest(self):
        files = [h for h in os.listdir(ctx.config.history_dir()) if h.endswith(".xml")]
        if not files:
            return "001"

        def extract_prefix(s):
            i = s.find("_")
            return int(s[:i]) if i != -1 else int(s)

        files.sort(key=extract_prefix)
        no, opxml = files[-1].split("_")
        return "%03d" % (int(no) + 1)
