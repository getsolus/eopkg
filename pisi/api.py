# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

import fcntl
import os
import re
import signal

import pisi
import pisi.atomicoperations
import pisi.blacklist
import pisi.config
import pisi.context as ctx
import pisi.db.componentdb
import pisi.db.filesdb
import pisi.db.groupdb
import pisi.db.historydb
import pisi.db.installdb
import pisi.db.packagedb
import pisi.db.repodb
import pisi.errors
import pisi.file
import pisi.metadata
import pisi.operations.check
import pisi.operations.helper
import pisi.operations.history
import pisi.operations.install
import pisi.operations.remove
import pisi.operations.upgrade
import pisi.pgraph as pgraph
import pisi.signalhandler as signalhandler
import pisi.uri
import pisi.util
from pisi import translate as _
from pisi.events import Operation, PkgInfo


def locked(func):
    """
    Decorator for synchronizing privileged functions
    """

    def wrapper(*__args, **__kw):
        try:
            lock = open(
                pisi.util.join_path(pisi.context.config.lock_dir(), "pisi"), "w"
            )
        except IOError:
            raise pisi.errors.PrivilegeError(
                _("You have to be root for this operation.")
            )

        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            ctx.locked = True
        except IOError:
            if not ctx.locked:
                raise pisi.errors.AnotherInstanceError(
                    _(
                        "Another instance of eopkg is running. Only one instance is allowed."
                    )
                )

        reason = f"Performing {func.__name__} operation"

        conn = None
        inhibit_fd = None
        inhibit_file = None
        conn, inhibit_fd = pisi.util.systemd_inhibit(reason)
        if inhibit_fd is not None:
            inhibit_file = inhibit_fd.to_file("wb")

        try:
            pisi.db.invalidate_caches()
            ret = func(*__args, **__kw)
            pisi.db.update_caches()
            return ret
        finally:
            ctx.locked = False
            lock.close()
            if inhibit_file:
                inhibit_file.close()
            if conn:
                conn.close()

    return wrapper


def set_userinterface(ui):
    """
    Set the user interface where the status information will be send
    @param ui: User interface
    """
    ctx.ui = ui


def set_io_streams(stdout=None, stderr=None):
    """
    Set standart i/o streams
    Used by Buildfarm
    @param stdout: Standart output
    @param stderr: Standart input
    """
    if stdout:
        ctx.stdout = stdout
    if stderr:
        ctx.stderr = stderr


def set_can_configure(configure):
    """Specify whether we're allowed to run usysconf"""
    ctx.can_usysconf = configure


def set_options(options):
    """
    Set various options of pisi
    @param options: option set

           >>> options = pisi.config.Options()

           options.destdir     # pisi destination directory where operations will take effect
           options.username    # username that for reaching remote repository
           options.password    # password that for reaching remote repository
           options.debug       # flag controlling debug output
           options.verbose     # flag controlling verbosity of the output messages
           options.output_dir  # build and delta operations package output directory
    """
    ctx.config.set_options(options)


def list_needs_restart():
    """
    Return a list of packages that need a service restart.
    """
    return pisi.db.installdb.InstallDB().list_needs_restart()


def list_needs_reboot():
    """
    Return a list of packages that need a system reboot.
    """
    return pisi.db.installdb.InstallDB().list_needs_reboot()


def list_auto_installed():
    """
    Return a list of packages that have been automatically installed.
    """
    return pisi.db.installdb.InstallDB().list_auto_installed()


def add_needs_restart(package):
    """
    Add a new package to service restart list.
    """
    pisi.db.installdb.InstallDB().mark_needs_restart(package)


def add_needs_reboot(package):
    """
    Add a new package to system reboot list.
    """
    pisi.db.installdb.InstallDB().mark_needs_reboot(package)


def add_auto_installed(package):
    """
    Add a new package to the auto installed list.
    """
    pisi.db.installdb.InstallDB().mark_auto_installed(package)


def remove_needs_restart(package):
    """
    Remove a package from service restart list. Passing "*" will clear whole list.
    """
    pisi.db.installdb.InstallDB().clear_needs_restart(package)


def remove_needs_reboot(package):
    """
    Remove a package from system reboot list. Passing "*" will clear whole list.
    """
    pisi.db.installdb.InstallDB().clear_needs_reboot(package)


def remove_auto_install(package):
    """
    Remove a package from the auto install list. Passing "*" will clear whole list.
    """
    pisi.db.installdb.InstallDB().clear_auto_installed(package)


def list_pending():
    """
    Return a list of configuration pending packages -> list_of_strings
    """
    return pisi.db.installdb.InstallDB().list_pending()


def list_installed():
    """
    Return a list of installed packages -> list_of_strings
    """
    return pisi.db.installdb.InstallDB().list_installed()


def list_obsoleted(repo=None):
    """
    Return a list of obsoleted packages -> list_of_strings
    @param repo: Repository of the obsoleted packages. If repo is None than returns
    a list of all the obsoleted packages in all the repositories
    """
    return pisi.db.packagedb.PackageDB().get_obsoletes(repo)


def list_replaces(repo=None):
    """
    Return a dictionary of the replaced packages in the given repository
    @param repo: Repository of the replaced packages. If repo is None than returns
    a dictionary of all the replaced packages in all the repositories

    {'gaim':['pidgin'], 'gimp-i18n':['gimp-i18n-tr', 'gimp-18n-de', ...]}

    gaim replaced by pidgin and gimp-i18n is divided into smaller packages which also
    replaces gimp-i18n
    """
    return pisi.db.packagedb.PackageDB().get_replaces(repo)


def list_available(repo=None):
    """
    Return a list of available packages in the given repository -> list_of_strings
    @param repo: Repository of the packages. If repo is None than returns
    a list of all the available packages in all the repositories
    """
    return pisi.db.packagedb.PackageDB().list_packages(repo)


def list_newest(repo=None, since=None):
    """
    Return a list of newest packages in the given repository -> list_of_strings since
    last update or before.
    @param repo: Repository of the packages. If repo is None than returns a list of
    all the newest packages from all the repositories.
    @param since: yyyy-mm-dd formatted
    """
    return pisi.db.packagedb.PackageDB().list_newest(repo, since)


def list_upgradable():
    """
    Return a list of packages that are upgraded in the repository -> list_of_strings
    """
    installdb = pisi.db.installdb.InstallDB()
    packagedb = pisi.db.packagedb.PackageDB()
    is_upgradable = pisi.operations.upgrade.is_upgradable
    installed = installdb.list_installed()

    upgradable = [
        name for name in installed if is_upgradable(name, installdb, packagedb)
    ]
    # replaced packages can not pass is_upgradable test, so we add them manually
    upgradable.extend(list_replaces())

    # consider also blacklist filtering
    upgradable = pisi.blacklist.exclude_from(upgradable, ctx.const.blacklist)

    return upgradable


def list_repos(only_active=True):
    """
    Return a list of the repositories -> list_of_strings
    @param only_active: return only the active repos list -> list_of_strings
    """
    return pisi.db.repodb.RepoDB().list_repos(only_active)


def get_install_order(packages):
    """
    Return a list of packages in the installation order with extra needed
    dependencies -> list_of_strings
    @param packages: list of package names -> list_of_strings
    """
    install_order = pisi.operations.install.plan_install_pkg_names
    i_graph, order = install_order(packages)
    return order


def get_remove_order(packages, autoremove=False):
    """
    Return a list of packages in the remove order -> list_of_strings
    @param packages: list of package names -> list_of_strings
    """
    if autoremove is True:
        remove_order = pisi.operations.remove.plan_autoremove
    else:
        remove_order = pisi.operations.remove.plan_remove
    i_graph, order = remove_order(packages)
    return order


def get_upgrade_order(packages):
    """
    Return a list of packages in the upgrade order with extra needed
    dependencies -> list_of_strings
    @param packages: list of package names -> list_of_strings
    """
    upgrade_order = pisi.operations.upgrade.plan_upgrade
    i_graph, order = upgrade_order(packages)
    return order


def get_base_upgrade_order(packages):
    """
    Return a list of packages of the system.base component that needs to be upgraded
    or installed in install order -> list_of_strings
    All the packages of the system.base component must be installed on the system
    @param packages: list of package names -> list_of_strings
    """
    upgrade_order = pisi.operations.upgrade.upgrade_base
    order = upgrade_order(packages)
    return list(order)


def get_conflicts(packages):
    """
    Return a tuple of the conflicting packages information -> tuple
    @param packages: list of package names -> list_of_strings

    >>> (pkgs, within, pairs) = pisi.api.get_conflicts(packages)
    >>>
    >>> pkgs # list of packages that are installed and conflicts with the
             # given packages list -> list_of_strings
    >>> [...]
    >>> within # list of packages that already conflict with each other
               # in the given packages list -> list_of_strings
    >>> [...]
    >>> pairs # dictionary of conflict information that contains which package in the
              # given packages list conflicts with which of the installed packages

    >>> {'imlib2': <class pisi.conflict.Conflict>, 'valgrind': <class pisi.conflict.Conflict>,
    'libmp4v2':'<class pisi.conflict.Conflict>}

    >>> print map(lambda c:str(pairs[c]), pairs)
    >>> ['imblib', 'callgrind', 'faad2 release >= 3']
    """
    return pisi.conflict.calculate_conflicts(packages, pisi.db.packagedb.PackageDB())


def check(package, config=False):
    """
    Returns a dictionary that contains a list of both corrupted and missing files
    @param package: name of the package to be checked
    @param config: _only_ check the config files of the package, default behaviour is to check all the files
    of the package but the config files
    """
    return pisi.operations.check.check_package(package, config)


def search_package(terms, lang=None, repo=None):
    """
    Return a list of packages that contains all the given terms either in its name, summary or
    description -> list_of_strings
    @param terms: a list of terms used to search package -> list_of_strings
    @param lang: language of the summary and description
    @param repo: Repository of the packages. If repo is None than returns a list of all the packages
    in all the repositories that meets the search
    """
    packagedb = pisi.db.packagedb.PackageDB()
    return packagedb.search_package(terms, lang, repo)


def search_installed(terms, lang=None):
    """
    Return a list of components that contains all the given terms either in its name, summary or
    description -> list_of_strings
    @param terms: a list of terms used to search components -> list_of_strings
    @param lang: language of the summary and description
    """
    installdb = pisi.db.installdb.InstallDB()
    return installdb.search_package(terms, lang)


def search_component(terms, lang=None, repo=None):
    """
    Return a list of components that contains all the given terms either in its name, summary or
    description -> list_of_strings
    @param terms: a list of terms used to search components -> list_of_strings
    @param lang: language of the summary and description
    @param repo: Repository of the components. If repo is None than returns a list of all the components
    in all the repositories that meets the search
    """
    componentdb = pisi.db.componentdb.ComponentDB()
    return componentdb.search_component(terms, lang, repo)


def search_file(term):
    """
    Returns a tuple of package and matched files list that matches the files of the installed
    packages -> list_of_tuples
    @param term: used to search file -> list_of_strings

    >>> files = pisi.api.search_file("kvm-")

    >>> print files

    >>> [("kvm", (["lib/modules/2.6.18.8-86/extra/kvm-amd.ko","lib/modules/2.6.18.8-86/extra/kvm-intel.ko"])),]
    """
    filesdb = pisi.db.filesdb.FilesDB()
    if term.startswith("/"):  # FIXME: why? why?
        term = term[1:]
    return filesdb.search_file(term)


def search_remote_file(
    terms, repo=None, allow_download=True, warn_unavailable=True
):
    """
    Search the files indexes of the configured repositories.

    Returns a tuple of a match iterator and the list of repositories whose
    files indexes were actually searched. The iterator yields
    ``(term, FileMatch)`` pairs as matches are found, where ``term`` is the
    original search string and ``FileMatch`` is a
    `pisi.db.filesindexdb.FileMatch` entry.
    """
    from pisi.operations.filesindex import search_files

    return search_files(
        terms,
        repo=repo,
        allow_download=allow_download,
        warn_unavailable=warn_unavailable,
    )


def fetch(packages=[], path=os.path.curdir, repo=None):
    """
    Fetches the given packages from the repository without installing, just downloads the packages.
    @param packages: list of package names -> list_of_strings
    @param path: path to where the packages will be downloaded. If not given, packages will be downloaded
    to the current working directory.
    """

    from pisi.fetcher import Fetcher

    packagedb = pisi.db.packagedb.PackageDB()
    repodb = pisi.db.repodb.RepoDB()
    fetcher = Fetcher()

    if repo and not repodb.has_repo(repo):
        ctx.ui.error(_(f"Unable to resolve repository: {repo}"))
        return

    fetch_items = []

    for name in packages:
        resource = packagedb.get_resource(name, repo=repo)
        resource.local_path = os.path.join(path, resource.uri.filename())
        ctx.ui.info(_(f"Package {name} found in repository {resource.repo}"))

        if os.path.exists(
            resource.local_path
        ) and resource.expected_hash == pisi.util.sha1_file(resource.local_path):
            ctx.ui.warning(_(f"{resource.uri.filename()} package already fetched"))
            continue

        fetch_items.append(resource)

    if fetch_items:
        fetcher.fetch_multi(fetch_items)


@locked
def upgrade(packages=[], repo=None):
    """
    Upgrades the given packages, if no package given upgrades all the packages
    @param packages: list of package names -> list_of_strings
    @param repo: name of the repository that only the packages from that repo going to be upgraded
    """
    pisi.db.historydb.HistoryDB().create_history("upgrade")
    return pisi.operations.upgrade.upgrade(packages, repo)


@locked
def remove(packages, ignore_dependency=False, ignore_safety=False):
    """
    Removes the given packages from the system
    @param packages: list of package names -> list_of_strings
    @param ignore_dependency: removes packages without looking into theirs reverse deps if True
    @param ignore_safety: system.base packages can also be removed if True
    """
    pisi.db.historydb.HistoryDB().create_history("remove")
    return pisi.operations.remove.remove(
        packages, ignore_dependency, ignore_safety, force_prompt=True
    )


@locked
def autoremove(packages, ignore_dependency=False, ignore_safety=False):
    """
    Removes the given packages from the system along with automatically installed packages
    @param packages: list of package names -> list_of_strings
    @param ignore_dependency: removes packages without looking into theirs reverse deps if True
    @param ignore_safety: system.base packages can also be removed if True
    """
    pisi.db.historydb.HistoryDB().create_history("remove")
    return pisi.operations.remove.remove(
        packages, ignore_dependency, ignore_safety, autoremove=True
    )


@locked
def remove_orphans(ignore_dependency=False, ignore_safety=False):
    pisi.db.historydb.HistoryDB().create_history("remove")
    return pisi.operations.remove.remove_orphans(ignore_dependency, ignore_safety)


@locked
def install(
    packages,
    reinstall=False,
    ignore_file_conflicts=False,
    ignore_package_conflicts=False,
):
    """
    Returns True if no errors occured during the operation
    @param packages: list of package names -> list_of_strings
    @param reinstall: reinstalls already installed packages else ignores
    @param ignore_file_conflicts: Ignores file conflicts during the installation and continues to install
    packages.
    @param ignore_package_conflicts: Ignores package conflicts during the installation and continues to
    install packages.
    """

    pisi.db.historydb.HistoryDB().create_history("install")

    if not ctx.get_option("ignore_file_conflicts"):
        ctx.set_option("ignore_file_conflicts", ignore_file_conflicts)

    if not ctx.get_option("ignore_package_conflicts"):
        ctx.set_option("ignore_package_conflicts", ignore_package_conflicts)

    # Install pisi package files or pisi packages from a repository
    if packages and packages[0].endswith(ctx.const.package_suffix):
        return pisi.operations.install.install_pkg_files(packages, reinstall)
    else:
        return pisi.operations.install.install_pkg_names(packages, reinstall)


@locked
def takeback(operation):
    """
    Takes back the system to a previous state. Uses pisi history to find out which packages were
    installed at the time _after_ the given operation that the system is requested to be taken back.
    @param operation: number of the operation that the system will be taken back -> integer
    """

    historydb = pisi.db.historydb.HistoryDB()
    historydb.create_history("takeback")

    pisi.operations.history.takeback(operation)


def get_takeback_plan(operation):
    """
    Calculates and returns the plan of the takeback operation that contains information of which
    packages are going to be removed and which packages are going to be installed
    @param operation: number of the operation that the system will be taken back -> integer
    """

    beinstalled, beremoved, configs = pisi.operations.history.plan_takeback(operation)
    return beinstalled, beremoved


@locked
def set_repo_activity(name, active):
    """
    Changes the activity status of a  repository. Inactive repositories will have no effect on
    upgrades and installs.
    @param name: name of the repository
    @param active: the new repository status
    """
    repodb = pisi.db.repodb.RepoDB()
    if active:
        repodb.activate_repo(name)
    else:
        repodb.deactivate_repo(name)
    pisi.db.regenerate_caches()


@locked
def delete_cache():
    """
    Deletes cached packages, cached archives, build dirs, db caches
    """
    ctx.ui.info(_("Cleaning package cache %s...") % ctx.config.cached_packages_dir())
    pisi.util.clean_dir(ctx.config.cached_packages_dir())
    ctx.ui.info(_("Cleaning source archive cache %s...") % ctx.config.archives_dir())
    pisi.util.clean_dir(ctx.config.archives_dir())
    ctx.ui.info(_("Cleaning temporary directory %s...") % ctx.config.tmp_dir())
    pisi.util.clean_dir(ctx.config.tmp_dir())
    for cache in [
        x for x in os.listdir(ctx.config.cache_root_dir()) if x.endswith(".cache")
    ]:
        cache_file = pisi.util.join_path(ctx.config.cache_root_dir(), cache)
        ctx.ui.info(_("Removing cache file %s...") % cache_file)
        os.unlink(cache_file)


@locked
def snapshot():
    """
    Takes snapshot of the system packages. The snapshot is only a record of which packages are currently
    installed. The record is kept by pisi history mechanism as it works automatically on install, remove
    and upgrade operations.
    """

    installdb = pisi.db.installdb.InstallDB()
    historydb = pisi.db.historydb.HistoryDB()
    historydb.create_history("snapshot")

    li = installdb.list_installed()

    with ctx.ui.work_phase(1, Operation.SNAPSHOT) as phase:
        phase.add_item(_("Snapshot"), len(li))
        processed = 0
        for name in li:
            package = installdb.get_package(name)
            historydb.add_package(pkgBefore=package, operation="snapshot")
            # Save changed config files of the package in snapshot
            for f in installdb.get_files(name).list:
                if f.type == "config" and pisi.util.config_changed(f):
                    fpath = pisi.util.join_path(ctx.config.dest_dir(), f.path)
                    historydb.save_config(name, fpath)

            processed += 1
            phase.update_item(_("Snapshot"), processed)
        phase.finish_item(_("Snapshot"))

    historydb.update_history()


def calculate_download_size(packages):
    """
    Returns the total download size and the cached size of the packages.
    @param packages: list of package names -> list_of_strings
    """
    total_size, cached_size = pisi.operations.helper.calculate_download_sizes(packages)
    return total_size, cached_size


def get_package_requirements(packages):
    """
    Returns a dict with two keys - systemRestart, serviceRestart - with package lists as their values
    @param packages: list of package names -> list_of_strings

    >>> lu = pisi.api.list_upgrades()

    >>> requirements = pisi.api.get_package_requirements(lu)

    >>> print requirements
    >>> { "systemRestart":["kernel", "module-alsa-driver"], "serviceRestart":["mysql-server", "memcached", "postfix"] }

    """

    actions = ("systemRestart", "serviceRestart")
    requirements = dict((action, []) for action in actions)

    installdb = pisi.db.installdb.InstallDB()
    packagedb = pisi.db.packagedb.PackageDB()

    for i_pkg in packages:
        try:
            pkg = packagedb.get_package(i_pkg)
        except Exception:  # FIXME: Should catch RepoItemNotFound exception
            pass

        version, release, build = installdb.get_version(i_pkg)
        pkg_actions = pkg.get_update_actions(release)

        for action_name in pkg_actions:
            if action_name in actions:
                requirements[action_name].append(pkg.name)

    return requirements


# ****** Danger Zone Below! Tressspassers' eyes will explode! ********** #


def package_graph(A, packagedb, ignore_installed=False, reverse=False):
    """Construct a package relations graph.

    Graph will contain all dependencies of packages A, if ignore_installed
    option is True, then only uninstalled deps will be added.

    """

    ctx.ui.debug("A = %s" % str(A))

    # try to construct a pisi graph of packages to
    # install / reinstall

    G_f = pgraph.PGraph(packagedb)  # construct G_f

    # find the "install closure" graph of G_f by package
    # set A using packagedb
    for x in A:
        G_f.add_package(x)
    B = A
    # state = {}
    while len(B) > 0:
        Bp = set()
        for x in B:
            pkg = packagedb.get_package(x)
            # print pkg
            if reverse:
                for name, dep in packagedb.get_rev_deps(x):
                    if ignore_installed:
                        if dep.satisfied_by_installed():
                            continue
                    if not name in G_f.vertices():
                        Bp.add(name)
                    G_f.add_dep(name, dep)
            else:
                for dep in pkg.runtimeDependencies():
                    if ignore_installed:
                        if dep.satisfied_by_installed():
                            continue
                    if not dep.package in G_f.vertices():
                        Bp.add(str(dep.package))
                    G_f.add_dep(x, dep)
        B = Bp
    return G_f


def generate_pending_order(A):
    # returns pending package list in reverse topological order of dependency
    installdb = pisi.db.installdb.InstallDB()
    G_f = pgraph.PGraph(installdb)  # construct G_f
    for x in A:
        G_f.add_package(x)
    B = A
    while len(B) > 0:
        Bp = set()
        for x in B:
            pkg = installdb.get_package(x)
            for dep in pkg.runtimeDependencies():
                if dep.package in G_f.vertices():
                    G_f.add_dep(x, dep)
        B = Bp
    if ctx.get_option("debug"):
        import sys

        G_f.write_graphviz(sys.stdout)
    order = G_f.topological_sort()
    order.reverse()

    return order


@locked
def configure_pending(packages=None):
    # start with pending packages
    # configure them in reverse topological order of dependency
    installdb = pisi.db.installdb.InstallDB()
    if not packages:
        packages = installdb.list_pending()
    else:
        packages = set(packages).intersection(installdb.list_pending())

    try:
        ctx.exec_usysconf()
    except Exception as e:
        raise e

    # Clear legacy "needs configuration" flag
    order = generate_pending_order(packages)
    with ctx.ui.work_phase(len(order), Operation.CONFIGURE) as phase:
        for x in order:
            if installdb.has_package(x):
                pkginfo = installdb.get_package(x)
                pkg_path = installdb.package_path(x)
                m = pisi.metadata.MetaData()
                metadata_path = pisi.util.join_path(pkg_path, ctx.const.metadata_xml)
                m.read(metadata_path)
                # FIXME: we need a full package info here!
                pkg_info = PkgInfo(
                    name=x,
                    version=str(pkginfo.version),
                    release=pkginfo.release,
                    summary=pkginfo.summary,
                )
                phase.add_item(x, 1, pkg_info=pkg_info)
                phase.finish_item(x)
            installdb.clear_pending(x)


def info(package, installed=False):
    if package.endswith(ctx.const.package_suffix):
        return info_file(package)
    else:
        metadata, files, repo = info_name(package, installed)
        return metadata, files


def info_file(package_fn):
    if not os.path.exists(package_fn):
        raise pisi.Error(_("File %s not found") % package_fn)

    package = pisi.package.Package(package_fn)
    package.read()
    return package.metadata, package.files


def info_name(package_name, useinstalldb=False, repo=None):
    """Fetch package information for the given package."""

    installdb = pisi.db.installdb.InstallDB()
    packagedb = pisi.db.packagedb.PackageDB()
    if useinstalldb:
        package = installdb.get_package(package_name)
        repo = None
    else:
        package, repo = packagedb.get_package_repo(package_name, repo)

    metadata = pisi.metadata.MetaData()
    metadata.package = package
    metadata.source = None
    # TODO: fetch the files from server if possible (wow, you maniac -- future exa)
    if useinstalldb and installdb.has_package(package.name):
        try:
            files = installdb.get_files(package.name)
        except pisi.Error as e:
            ctx.ui.warning(e)
            files = None
    else:
        files = None
    return metadata, files, repo


def index(
    dirs=None,
    output_dir=".",
    skip_signing=False,
    compression=0,
    files_index=False,
):
    """Accumulate eopkg XML files in a directory, and write an index.

    The main index is written as `eopkg-index.xml` in *output_dir*. If
    *files_index* is true, `eopkg-files.xml` is written alongside it.
    """

    from pisi.index import Index
    from pisi.packagefiles import FilesIndex

    if os.path.exists(output_dir) and not os.path.isdir(output_dir):
        raise pisi.Error(
            _("Index output path '%s' is not a directory") % output_dir
        )
    if not os.path.exists(output_dir):
        basename = os.path.basename(os.path.normpath(output_dir))
        if basename.endswith((".xml", ".xml.xz", ".xml.bz2", ".xml.zst")):
            raise pisi.Error(
                _("Index output path '%s' looks like a file; pass a directory")
                % output_dir
            )
    pisi.util.ensure_dirs(output_dir)

    if not files_index:
        try:
            stale_files_index = any(
                name.startswith(ctx.const.files_index)
                for name in os.listdir(output_dir)
            )
        except OSError:
            stale_files_index = False

        if stale_files_index:
            ctx.ui.warning(
                _(
                    "Existing files index data in %s was not regenerated and "
                    "may be stale. Remote file searches can return outdated "
                    "results. Regenerate the files index or remove the stale "
                    "artifacts."
                )
                % output_dir
            )

    output = os.path.join(output_dir, ctx.const.index_file)
    files_output = (
        os.path.join(output_dir, ctx.const.files_index)
        if files_index
        else None
    )

    sign = None if skip_signing else pisi.file.File.detached
    files_index_obj = None
    if files_output:
        files_index_obj = FilesIndex()
        files_index_obj.begin(
            files_output, sha1sum=True, compress=compression, sign=sign
        )

    index = Index()
    index.distribution = None
    if not dirs:
        dirs = ["."]
    try:
        for repo_dir in dirs:
            repo_dir = str(repo_dir)
            ctx.ui.info(_("Building index of eopkg files under %s") % repo_dir)
            index.index(repo_dir, files_index=files_index_obj)
    except Exception:
        if files_index_obj is not None:
            files_index_obj.abort()
        raise

    if files_index_obj is not None:
        files_index_obj.end()
        ctx.ui.info(_("Files index file written"))

    index.write(output, sha1sum=True, compress=compression, sign=sign)
    ctx.ui.info(_("Index file written"))


@locked
def add_repo(name, indexuri, at=None):
    if not re.match(r"^[0-9%s\-\\_\\.\s]*$" % str(pisi.util.letters()), name):
        raise pisi.Error(_("Not a valid repo name."))
    repodb = pisi.db.repodb.RepoDB()

    new_indexuri = pisi.urlcheck.switch_from_legacy(indexuri)

    if repodb.has_repo_url(new_indexuri, only_active=False):
        repo = repodb.get_repo_by_url(new_indexuri)
        ctx.ui.warning(
            _("Repo already present with name %s and same URL. Removing first.") % repo
        )
        repodb.remove_repo(repo)

    if repodb.has_repo(name):
        repodb.remove_repo(name)

    if new_indexuri != indexuri:
        ctx.ui.warning("Legacy repo found. Attempting rewrite.")

    repo = pisi.db.repodb.Repo(pisi.uri.URI(new_indexuri))
    repodb.add_repo(name, repo, at=at)
    pisi.db.flush_caches()
    ctx.ui.info(_("Repo %s added to system.") % name)


@locked
def remove_repo(name):
    repodb = pisi.db.repodb.RepoDB()
    if repodb.has_repo(name):
        repodb.remove_repo(name)
        pisi.db.flush_caches()
        ctx.ui.info(_("Repo %s removed from system.") % name)
    else:
        raise pisi.Error(_("Repository %s does not exist. Cannot remove.") % name)


@locked
def update_repos(repos, force=False):
    pisi.db.historydb.HistoryDB().create_history("repoupdate")
    updated = False
    try:
        for repo in repos:
            updated |= __update_repo(repo, force)
    finally:
        if updated:
            pisi.db.regenerate_caches()


@locked
def update_repo(repo, force=False):
    pisi.db.historydb.HistoryDB().create_history("repoupdate")
    updated = __update_repo(repo, force)
    if updated:
        pisi.db.regenerate_caches()


def __update_repo(repo, force=False):
    from pisi.index import Index

    signal_handler = signalhandler.SignalHandler()

    ctx.ui.action(_("Updating repository: %s") % repo)
    ctx.ui.info(_("Disabling keyboard interrupts for file operations."))
    signal_handler.disable_signal(signal.SIGINT)

    repodb = pisi.db.repodb.RepoDB()
    index = Index()
    if repodb.has_repo(repo):
        repouri = repodb.get_repo(repo).indexuri.get_uri()
        try:
            index.read_uri_of_repo(repouri, repo)
        except pisi.file.AlreadyHaveException as e:
            ctx.ui.info(_("%s repository information is up-to-date.") % repo)
            if force:
                ctx.ui.info(_("Updating database at any rate as requested"))
                index.read_uri_of_repo(repouri, repo, force=force)
            else:
                return False

        pisi.db.historydb.HistoryDB().update_repo(repo, repouri, "update")
        repodb.check_distribution(repo)
        ctx.ui.info(_("Package database updated."))
    else:
        raise pisi.Error(_("No repository named %s found.") % repo)

    return True


# FIXME: rebuild_db is only here for filesdb and it really is ugly. we should not need any rebuild.
@locked
def rebuild_db(files=False):
    signal_handler = signalhandler.SignalHandler()

    # save parameters and shutdown pisi
    options = ctx.config.options
    ui = ctx.ui
    pisi._cleanup()

    # reinitialize everything
    set_userinterface(ui)
    set_options(options)

    ctx.ui.info(_("Disabling keyboard interrupts for file operations."))
    signal_handler.disable_signal(signal.SIGINT)

    filesdb = pisi.db.filesdb.FilesDB()
    filesdb.init(force_rebuild=True)


############# FIXME: this was a quick fix. ##############################

# api was importing other module's functions and providing them as api functions. This is wrong.
# these are quick fixes for this problem. The api functions should be in this module.

# from pisi.operations import install, remove, upgrade, emerge
# from pisi.operations import plan_install_pkg_names as plan_install
# from pisi.operations import plan_remove, plan_upgrade, upgrade_base, calculate_conflicts
# from pisi.build import build_until
# from pisi.atomicoperations import resurrect_package, build


def calculate_conflicts(*args, **kw):
    return pisi.conflict.calculate_conflicts(*args, **kw)


def build_until(*args, **kw):
    from pisi.operations.build import build_until

    return build_until(*args, **kw)


def build(*args, **kw):
    return pisi.atomicoperations.build(*args, **kw)


########################################################################


## Deletes the cached pisi packages to keep the package cache dir within cache limits
#  @param all When set all the cached packages will be deleted
@locked
def clearCache(all=False):
    import glob

    def getPackageLists(pkgList):
        latest = {}
        for f in pkgList:
            try:
                name, full_version = pisi.util.parse_package_name(f)
                version, release, build = pisi.util.split_version(full_version)

                release = int(release)
                if name in latest:
                    lversion, lrelease = latest[name]
                    if lrelease > release:
                        continue

                latest[name] = full_version, release

            except:
                pass

        latestVersions = []
        for pkg in latest:
            latestVersions.append("%s-%s" % (pkg, latest[pkg][0]))

        oldVersions = list(set(pkgList) - set(latestVersions))
        return oldVersions, latestVersions

    def getRemoveOrder(cacheDir, pkgList):
        sizes = {}
        for pkg in pkgList:
            sizes[pkg] = os.stat(
                os.path.join(cacheDir, pkg) + ctx.const.package_suffix
            ).st_size

        # sort dictionary by value from PEP-265
        from operator import itemgetter

        return sorted(iter(list(sizes.items())), key=itemgetter(1), reverse=False)

    def removeOrderByLimit(cacheDir, order, limit):
        totalSize = 0
        for pkg, size in order:
            totalSize += size
            if totalSize >= limit:
                try:
                    os.remove(os.path.join(cacheDir, pkg) + ctx.const.package_suffix)
                except OSError:
                    pass

    def removeAll(cacheDir):
        cached = glob.glob("%s/*.eopkg" % cacheDir) + glob.glob("%s/*.part" % cacheDir)
        for pkg in cached:
            try:
                os.remove(pkg)
            except OSError:
                pass

    cacheDir = ctx.config.cached_packages_dir()

    pkgList = [
        os.path.basename(x).split(ctx.const.package_suffix)[0]
        for x in glob.glob("%s/*.eopkg" % cacheDir)
    ]
    if not all:
        # Cache limits from pisi.conf
        config = pisi.configfile.ConfigurationFile("/etc/eopkg/eopkg.conf")
        cacheLimit = (
            int(config.get("general", "package_cache_limit")) * 1024 * 1024
        )  # is this safe?
        if not cacheLimit:
            return

        old, latest = getPackageLists(pkgList)
        order = getRemoveOrder(cacheDir, latest) + getRemoveOrder(cacheDir, old)
        removeOrderByLimit(cacheDir, order, cacheLimit)
    else:
        removeAll(cacheDir)


def has_active_repositories() -> bool:
    """
    Check whether there are any active repositories configured
    on the system.

        Returns:
            has_repos (bool): True if there are any active repositories
    """
    active_repos = pisi.db.repodb.RepoDB().list_repos(True)
    has_repos = len(active_repos) > 0
    return has_repos
