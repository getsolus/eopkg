# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

import optparse

import pisi.context as ctx
from pisi import translate as _
from pisi.cli import command

usage = _(
    """Index eopkg files in a given directory

Usage: index <directory> ...

This command searches for all eopkg files in a directory, collects eopkg
tags from them and accumulates the information in an XML index. The
index is written to the current directory as 'eopkg-index.xml' by
default. In particular, it indexes both source and binary packages.

If you give multiple directories, the command still works, but puts
everything in a single index file.

Use --files-index to additionally write a separate index of package
file paths as 'eopkg-files.xml' in the same output directory. It can
be used for searching files in non-installed packages.
"""
)


class Index(command.Command, metaclass=command.autocommand):
    __doc__ = usage

    def __init__(self, args):
        super().__init__(args)

    name = ("index", "ix")

    def setup_options(self):
        group = optparse.OptionGroup(self.parser, _("index options"))

        group.add_option(
            "-a",
            "--absolute-urls",
            action="store_true",
            default=False,
            help=_("Store absolute links for indexed files."),
        )

        group.add_option(
            "-o",
            "--output",
            metavar="DIR",
            action="store",
            default=".",
            help=_("Index output directory."),
        )

        group.add_option(
            "--compression-types",
            action="store",
            default="xz",
            help=_("Comma-separated compression types " "for index file. Valid options are \"xz\" and \"bz2\". Defaults to \"xz\"."),
        )

        group.add_option(
            "--skip-signing",
            action="store_true",
            default=False,
            help=_("Do not sign index."),
        )

        group.add_option(
            "--files-index",
            action="store_true",
            default=False,
            help=_("Also build a separate index of package file paths."),
        )

        self.parser.add_option_group(group)

    def run(self):
        self.init(database=True, write=False)

        from pisi.api import index
        from pisi.file import File

        ctypes = {"bz2": File.COMPRESSION_TYPE_BZ2, "xz": File.COMPRESSION_TYPE_XZ}
        compression = 0
        for type_str in str(ctx.get_option("compression_types") or "xz").split(","):
            compression |= ctypes.get(type_str, 0)

        output_dir = str(ctx.get_option("output") or ".")

        index(
            self.args or ["."],
            output_dir,
            skip_signing=bool(ctx.get_option("skip_signing")),
            compression=compression,
            files_index=bool(ctx.get_option("files_index")),
        )
