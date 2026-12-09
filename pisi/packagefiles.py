# SPDX-FileCopyrightText: 2026 Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

"""Package files index used for searching files against remote packages."""

# autoxml generates __init__ and assigns these attributes at runtime.
# pyright: reportUninitializedInstanceVariable=false

import os
from xml.sax.saxutils import escape

import pisi
import pisi.file
from pisi import metadata
from pisi import translate as _
from pisi.pxml import autoxml, xmlfile


class Error(pisi.Error):
    pass


class PackageFileList(metaclass=autoxml.autoxml):
    """File list for a single binary package."""

    t_Name = [autoxml.String, autoxml.MANDATORY]
    name: "str"
    t_Version = [autoxml.String, autoxml.OPTIONAL]
    version: "str | None"
    t_Release = [autoxml.String, autoxml.OPTIONAL]
    release: "str | None"
    t_Files = [[autoxml.String], autoxml.OPTIONAL, "Files/File"]
    files: "list[str]"

    def __str__(self):
        return "%s-%s-%s" % (self.name, self.version, self.release)


class FilesIndex(xmlfile.XmlFile, metaclass=autoxml.autoxml):
    """Files index for a repository.

    This can be used as a regular autoxml object for reading an existing
    files index, or as a streaming writer while building one. Streaming
    avoids keeping every path for every package in memory at once.
    """

    tag = "PISI"

    t_Packages = [[PackageFileList], autoxml.OPTIONAL, "Packages/Package"]
    packages: "list[PackageFileList]"

    _writer: "pisi.file.File | None"

    def init(self):
        self._writer = None

    def begin(self, uri, sha1sum=False, compress=0, sign=None):
        """Open the output file and write the XML header."""
        if self._writer is not None:
            raise Error(_("Files index output is already open"))

        self._writer = pisi.file.File(
            uri,
            pisi.file.File.write,
            sha1sum=sha1sum,
            compress=compress,
            sign=sign,
        )
        self._writer.write("<PISI>\n")
        self._writer.write("    <Packages>\n")

    def add_package(self, package: metadata.Package, files: "list[str]"):
        """Write one package and its file paths to the index."""
        if self._writer is None:
            raise Error(_("Files index output is not open"))

        if not package.name:
            return

        writer = self._writer
        writer.write("        <Package>\n")
        writer.write("            <Name>%s</Name>\n" % escape(package.name))

        if package.version:
            writer.write(
                "            <Version>%s</Version>\n" % escape(package.version)
            )
        if package.release:
            writer.write(
                "            <Release>%s</Release>\n" % escape(package.release)
            )

        if files:
            writer.write("            <Files>\n")
            for path in sorted(files):
                writer.write("                <File>%s</File>\n" % escape(path))
            writer.write("            </Files>\n")

        writer.write("        </Package>\n")

    def end(self):
        """Write the XML footer and close the output file."""
        if self._writer is None:
            return

        self._writer.write("    </Packages>\n")
        self._writer.write("</PISI>\n")
        self._writer.close()
        self._writer = None

    def abort(self):
        """Close and remove a partially written files index."""
        if self._writer is None:
            return

        localfile = self._writer.localfile
        try:
            self._writer.local_file().close()
        finally:
            self._writer = None

        if not localfile:
            return

        try:
            os.unlink(localfile)
        except OSError:
            pass
