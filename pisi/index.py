# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

"""eopkg source/package index"""

import multiprocessing
import os
import shutil

import pisi
import pisi.context as ctx
import pisi.file
import pisi.package
from pisi import component, group, metadata, packagefiles, specfile, util
from pisi import translate as _
from pisi.pxml import autoxml, xmlfile


class Error(pisi.Error):
    pass


class Index(xmlfile.XmlFile, metaclass=autoxml.autoxml):
    tag = "PISI"

    t_Distribution = [component.Distribution, autoxml.OPTIONAL]
    t_Specs = [[specfile.SpecFile], autoxml.OPTIONAL, "SpecFile"]
    t_Packages = [[metadata.Package], autoxml.OPTIONAL, "Package"]
    # t_Metadatas = [ [metadata.MetaData], autoxml.optional, "MetaData"]
    t_Components = [[component.Component], autoxml.OPTIONAL, "Component"]
    t_Groups = [[group.Group], autoxml.OPTIONAL, "Group"]

    def read_uri(self, uri, tmpdir, force=False):
        return self.read(
            uri,
            tmpDir=tmpdir,
            sha1sum=not force,
            compress=pisi.file.File.COMPRESSION_TYPE_AUTO,
            sign=pisi.file.File.detached,
            copylocal=True,
            nodecode=True,
        )

    # read index for a given repo, force means download even if remote not updated
    def read_uri_of_repo(self, uri, repo=None, force=False):
        """Read PSPEC file"""
        if repo:
            tmpdir = os.path.join(ctx.config.index_dir(), repo)
        else:
            tmpdir = os.path.join(ctx.config.tmp_dir(), "index")
            util.clean_dir(tmpdir)

        util.ensure_dirs(tmpdir)

        # write uri
        with open(util.join_path(tmpdir, "uri"), "w") as urlfile:
            urlfile.write(uri)

        self.read_uri(uri, tmpdir, force)

        if not repo:
            repo = self.distribution.name()
            # and what do we do with it? move it to index dir properly
            newtmpdir = os.path.join(ctx.config.index_dir(), repo)
            util.clean_dir(newtmpdir)  # replace newtmpdir
            shutil.move(tmpdir, newtmpdir)

    def check_signature(self, filename, repo):
        tmpdir = os.path.join(ctx.config.index_dir(), repo)
        pisi.file.File.check_signature(filename, tmpdir)

    @staticmethod
    def _imap_chunksize(num_tasks):
        """Return the ``Pool.imap`` chunk size for the files index run.

        Mirrors the batching heuristic used by ``Pool.map`` and clamps the
        result to ``[1, 64]``. Packages can carry very large file lists, so
        bigger batches would inflate the memory held while results are returned.
        ``imap`` preserves input order for any chunk size, so determinism is
        unaffected.
        """
        try:
            workers = max(1, multiprocessing.cpu_count())
        except NotImplementedError:
            workers = 1

        batches = workers * 4
        # ceil(num_tasks / batches)
        return max(1, min(64, (num_tasks + batches - 1) // batches))

    def index(self, repo_uri, files_index: "packagefiles.FilesIndex | None" = None):
        self.repo_dir = repo_uri

        packages = []
        deltas = {}

        for root, dirs, files in os.walk(repo_uri):
            # Filter hidden directories
            # TODO: Add --exclude-dirs parameter to CLI and filter according
            # directories here
            dirs[:] = [d for d in dirs if not d.startswith(".")]

            for fn in files:
                if fn.endswith(ctx.const.delta_package_suffix):
                    name, _version = util.parse_package_name(fn)
                    deltas.setdefault(name, []).append(os.path.join(root, fn))
                elif fn.endswith(ctx.const.package_suffix):
                    packages.append(os.path.join(root, fn))

                if fn == "components.xml":
                    self.components.extend(add_components(os.path.join(root, fn)))
                if fn == "distribution.xml":
                    self.distribution = add_distro(os.path.join(root, fn))
                if fn == "groups.xml":
                    self.groups.extend(add_groups(os.path.join(root, fn)))

        ctx.ui.info("")

        try:
            obsoletes_list = list(map(str, self.distribution.obsoletes))
        except AttributeError:
            obsoletes_list = []

        latest_packages = []
        with_files = files_index is not None

        for pkg in util.filter_latest_packages(packages):
            pkg_name = util.parse_package_name(os.path.basename(pkg))[0]
            if pkg_name.endswith(ctx.const.debug_name_suffix):
                pkg_name = util.remove_suffix(ctx.const.debug_name_suffix, pkg_name)
            if pkg_name not in obsoletes_list:
                # Currently, multiprocessing.Pool.map method accepts methods
                # with single parameters only. So we have to send our
                # parameters as a tuple to workaround that

                latest_packages.append((pkg, deltas, repo_uri, with_files))

        # Keep the generated index deterministic so its checksum does not
        # change between builds purely due to filesystem iteration order.
        latest_packages.sort(key=lambda params: params[0])

        if not latest_packages:
            ctx.ui.warning(_("No packages found in %s") % repo_uri)
            return

        pool = multiprocessing.Pool()

        try:
            # Add binary packages to index using a process pool
            if ctx.ui.show_verbose:
                ctx.ui.info(_("Adding packages to index:"))
            if files_index is not None:
                chunksize = self._imap_chunksize(len(latest_packages))

                # Write file lists as results arrive instead of holding
                # every path for every package in memory at once.
                self.packages = []
                for package, files in pool.imap(
                    add_package, latest_packages, chunksize=chunksize
                ):
                    self.packages.append(package)
                    if files is not None:
                        files_index.add_package(package, files)
            else:
                self.packages = [
                    package
                    for package, _ in pool.map(add_package, latest_packages)
                ]
        except:
            pool.terminate()
            pool.join()
            ctx.ui.info("")
            raise

        ctx.ui.info("")
        pool.close()
        pool.join()


def add_package(params):
    try:
        path, deltas, repo_uri, with_files = params

        if ctx.ui.show_verbose:
            ctx.ui.info(f"  {os.path.basename(path)}")
        else:
            ctx.ui.info(
                "%-80.80s\r"
                % (_("Adding package to index: %s") % os.path.basename(path)),
                noln=True,
            )

        package = pisi.package.Package(path, "r")
        md = package.get_metadata()
        md.package.packageSize = int(os.path.getsize(path))
        md.package.packageHash = util.sha1_file(path)
        if ctx.config.options and ctx.config.options.absolute_urls:
            md.package.packageURI = os.path.realpath(path)
        else:
            md.package.packageURI = util.removepathprefix(repo_uri, path)

        # check package semantics
        errs = md.errors()
        if md.errors():
            ctx.ui.info("")
            ctx.ui.error(
                _("Package %s: metadata corrupt, skipping...") % md.package.name
            )
            ctx.ui.error(str(Error(*errs)))
        else:
            # No need to carry these with index (#3965)
            md.package.files = None
            md.package.additionalFiles = None

            if md.package.name in deltas:
                _name, _version, _release, distro_id, arch = util.split_package_filename(
                    path
                )

                for delta_path in deltas[md.package.name]:
                    (
                        src_release,
                        dst_release,
                        delta_distro_id,
                        delta_arch,
                    ) = util.split_delta_package_filename(delta_path)[1:]

                    # Add only delta to latest build of the package
                    if dst_release != md.package.release or (
                        delta_distro_id,
                        delta_arch,
                    ) != (distro_id, arch):
                        continue

                    delta = metadata.Delta()
                    delta.packageURI = util.removepathprefix(repo_uri, delta_path)
                    delta.packageSize = int(os.path.getsize(delta_path))
                    delta.packageHash = util.sha1_file(delta_path)
                    delta.releaseFrom = src_release

                    md.package.deltaPackages.append(delta)

        files = None
        if with_files:
            try:
                files = [f.path for f in package.get_files().list]
            except (KeyError, pisi.Error) as e:
                ctx.ui.warning(
                    _(
                        "Package %s: unable to read files.xml, skipping files index entry (%s)"
                    )
                    % (os.path.basename(path), e)
                )

        return md.package, files

    except KeyboardInterrupt:
        # Handle KeyboardInterrupt exception to prevent ugly backtrace of all
        # worker processes and propagate the exception to main process.
        #
        # Probably it's better to use just 'raise' here, but multiprocessing
        # module has some bugs about that: (python#8296, python#9205 and
        # python#9207 )
        #
        # For now, worker processes do not propagate exceptions other than
        # Exception (like KeyboardInterrupt), so we have to manually propagate
        # KeyboardInterrupt exception as an Exception.

        raise Exception


def add_groups(path):
    ctx.ui.info(_("Adding groups.xml to index"))
    groups_xml = group.Groups()
    groups_xml.read(path)
    return groups_xml.groups


def add_components(path):
    ctx.ui.info(_("Adding components.xml to index"))
    components_xml = component.Components()
    components_xml.read(path)
    # try:
    return components_xml.components
    # except:
    #    raise Error(_('Component in %s is corrupt') % path)
    # ctx.ui.error(str(Error(*errs)))


def add_distro(path):
    ctx.ui.info("Adding distribution.xml to index")
    distro = component.Distribution()
    # try:
    distro.read(path)
    return distro
    # except:
    #    raise Error(_('Distribution in %s is corrupt') % path)
    # ctx.ui.error(str(Error(*errs)))
