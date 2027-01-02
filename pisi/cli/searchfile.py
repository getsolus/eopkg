# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

import optparse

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

    def _search_local(self):
        return {path: pisi.api.search_file(path) for path in self.args}

    def _search_remote(self, missing):
        if not pisi.api.has_active_repositories():
            if self.options.remote_only:
                ctx.ui.error(_("No active repositories found"))
                return None
            ctx.ui.debug(
                _("No active repositories; skipping remote file search.")
            )
            return (), False

        try:
            matches, searched_repos = pisi.api.search_remote_file(
                self.args,
                allow_download=True,
                warn_unavailable=bool(missing),
            )
        except pisi.operations.filesindex.NeedElevation as e:
            ctx.ui.info(str(e))
            ctx.reexec_with_pkexec(
                assume_yes=True,
                error_message=_(
                    "Unable to elevate privileges to download the files index: %s"
                ),
            )
            return (), False
        except pisi.Error as e:
            ctx.ui.warning(str(e))
            return (), False

        return matches, bool(searched_repos)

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

    def _print_remote(self, match):
        quiet = ctx.get_option("quiet")
        long = ctx.get_option("long")

        if quiet:
            ctx.ui.info(match.package)
            return

        if long:
            version = "-".join(
                part for part in (match.version, match.release) if part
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

    def _iter_unseen_remote(self, matches, local_results):
        quiet = ctx.get_option("quiet")
        local_files = {
            path: {
                (pkg, pkg_file)
                for pkg, files in (local_results.get(path) or [])
                for pkg_file in files
            }
            for path in self.args
        }
        seen = {}

        for term, match in matches:
            key = (
                (match.repo, match.package)
                if quiet
                else (match.repo, match.package, match.path)
            )
            term_seen = seen.setdefault(term, set())
            if key in term_seen:
                continue

            # Avoid repeating paths which are already owned by an installed
            # package. Remote packages which are not installed are still shown.
            if (match.package, match.path) in local_files.get(term, ()):
                continue

            term_seen.add(key)
            yield term, match

    def _print_remote_results(self, matches, local_results):
        found = set()
        try:
            for term, match in self._iter_unseen_remote(
                matches, local_results
            ):
                found.add(term)
                self._print_remote(match)
        except pisi.Error as e:
            ctx.ui.warning(str(e))
        return found

    def _print_local_results(self, local_results):
        found = set()
        for path in self.args:
            if not ctx.get_option("quiet"):
                ctx.ui.info(_("Searching for %s") % path)

            found_local = local_results.get(path) or []
            if found_local:
                found.add(path)
                self._print_local(found_local)
        return found

    def _report_missing(self, found, remote_searched):
        for path in self.args:
            if path in found:
                continue

            if self.options.remote_only:
                message = _(
                    "Path '%s' does not belong to an available package"
                )
            elif remote_searched:
                message = _(
                    "Path '%s' does not belong to an installed or "
                    "available package"
                )
            else:
                message = _(
                    "Path '%s' does not belong to an installed package"
                )
            ctx.ui.error(message % path)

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
        local_results = {} if remote_only else self._search_local()
        missing = [path for path in self.args if not local_results.get(path)]

        remote_matches = ()
        remote_searched = False
        if not local_only:
            remote = self._search_remote(missing)
            if remote is None:
                return
            remote_matches, remote_searched = remote

        found = self._print_local_results(local_results)
        found.update(
            self._print_remote_results(remote_matches, local_results)
        )
        self._report_missing(found, remote_searched)
