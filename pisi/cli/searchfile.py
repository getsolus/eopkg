# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

import optparse
import os
import sys

import pisi
import pisi.context as ctx
import pisi.operations.filesindex
from pisi import translate as _
from pisi.cli import command


class SearchFile(command.Command, metaclass=command.autocommand):
    __doc__ = _(
        """Search for a file

Usage: search-file <path1> <path2> ... <pathn>

Finds the installed package which contains the specified file. Repository
files indexes are also searched when available, so results may include
packages which are not installed. The user is prompted to download missing or
out-of-date file indexes for configured repositories. Use --local-only or
--remote-only to restrict the search to one of the two sources.
"""
    )

    def __init__(self, args):
        super().__init__(args)

    name = ("search-file", "sf")

    def setup_options(self):
        group = optparse.OptionGroup(self.parser, _("search-file options"))
        group.add_option(
            "-l",
            "--long",
            action="store_true",
            default=False,
            help=_("Show in long format"),
        )
        group.add_option(
            "-q",
            "--quiet",
            action="store_true",
            default=False,
            help=_("Show only package name"),
        )
        group.add_option(
            "--local-only",
            action="store_true",
            default=False,
            help=_("Only search installed packages"),
        )
        group.add_option(
            "--remote-only",
            action="store_true",
            default=False,
            help=_("Only search repository files indexes"),
        )
        self.parser.add_option_group(group)

    def _print_local(self, found):
        quiet = ctx.get_option("quiet")
        seen = set()
        for pkg, files in found:
            for pkg_file in files:
                key = pkg if quiet else (pkg, pkg_file)
                if key in seen:
                    continue
                seen.add(key)

                if quiet:
                    ctx.ui.info(pkg)
                else:
                    ctx.ui.info(_("Package %s has file /%s") % (pkg, pkg_file))

    def _print_remote(self, matches):
        quiet = ctx.get_option("quiet")
        long = ctx.get_option("long")
        seen = set()
        for match in matches:
            key = (
                (match.repo, match.package)
                if quiet
                else (match.repo, match.package, match.path)
            )
            if key in seen:
                continue
            seen.add(key)

            if quiet:
                ctx.ui.info(match.package)
                continue

            if long:
                version = "-".join(
                    part
                    for part in (match.version, match.release)
                    if part
                )
                package = (
                    f"{match.package} ({version})"
                    if version
                    else match.package
                )
                ctx.ui.info(
                    _("Package %s has file /%s in repository %s")
                    % (package, match.path, match.repo)
                )
            else:
                ctx.ui.info(
                    _("Package %s has file /%s (repository: %s)")
                    % (match.package, match.path, match.repo)
                )

    def _reexec_with_pkexec(self, error):
        if os.geteuid() == 0:
            raise pisi.Error(
                _(
                    "Unable to store the files index for repository %s in %s."
                )
                % (error.repo, error.path)
            )

        ctx.ui.info(str(error))
        args = list(sys.argv)
        # FIXME: Hmm this is quite ugly!
        if "-y" not in args and "--yes-all" not in args:
            if len(args) > 1:
                args.insert(2, "-y")
            else:
                args.append("-y")

        try:
            os.execv("/usr/bin/pkexec", ["/usr/bin/pkexec", "--keep-cwd"] + args)
        except OSError as e:
            raise pisi.Error(
                _("Unable to elevate privileges to download the files index: %s")
                % e
            )

    def run(self):
        self.init(database=True, write=False)

        if not self.args:
            self.help()
            return

        local_only = self.options.local_only
        remote_only = self.options.remote_only
        if local_only and remote_only:
            # TRANSLATORS: --local-only and --remote-only are command line options and should not be translated.
            ctx.ui.error(
                _("You cannot specify both --local-only and --remote-only")
            )
            return

        # Search installed packages first. Remote files indexes are only
        # consulted for paths which no installed package owns.
        local_results = {}
        if not remote_only:
            local_results = {
                path: pisi.api.search_file(path) for path in self.args
            }
        missing = [path for path in self.args if not local_results.get(path)]

        remote_results = {}
        remote_searched = False
        if not local_only:
            if pisi.api.has_active_repositories():
                try:
                    remote_results, searched_repos = pisi.api.search_remote_file(
                        self.args,
                        allow_download=True,
                        warn_unavailable=bool(missing),
                    )
                    remote_searched = bool(searched_repos)
                except pisi.operations.filesindex.NeedElevation as e:
                    self._reexec_with_pkexec(e)
                except pisi.Error as e:
                    ctx.ui.warning(str(e))
            elif remote_only:
                ctx.ui.error(_("No active repositories found"))
                return
            else:
                ctx.ui.debug(
                    _("No active repositories; skipping remote file search.")
                )

        for path in self.args:
            if not ctx.get_option("quiet"):
                ctx.ui.info(_("Searching for %s") % path)

            found_local = local_results.get(path) or []
            found_remote = remote_results.get(path) or []

            # Avoid repeating paths which are already owned by an installed
            # package. Remote packages which are not installed are still shown.
            local_files = {
                (pkg, pkg_file)
                for pkg, files in found_local
                for pkg_file in files
            }
            found_remote = [
                match
                for match in found_remote
                if (match.package, match.path) not in local_files
            ]

            self._print_local(found_local)
            self._print_remote(found_remote)

            if not found_local and not found_remote:
                if remote_only:
                    ctx.ui.error(
                        _("Path '%s' does not belong to an available package")
                        % path
                    )
                elif remote_searched:
                    ctx.ui.error(
                        _(
                            "Path '%s' does not belong to an installed or "
                            "available package"
                        )
                        % path
                    )
                else:
                    ctx.ui.error(
                        _("Path '%s' does not belong to an installed package")
                        % path
                    )
