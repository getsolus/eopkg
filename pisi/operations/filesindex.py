# SPDX-FileCopyrightText: 2026 Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

"""Download and update repository files indexes."""

from __future__ import annotations

import os

from requests import RequestException

import pisi
import pisi.context as ctx
import pisi.db.filesindexdb
import pisi.file
from pisi import translate as _
from pisi import util


class NeedElevation(pisi.Error):
    """Raised when the files index must be written to a root-owned path."""

    def __init__(self, repo: str, path: str):
        super().__init__(
            _(
                "Root privileges are required to store the files index for "
                "repository %s in %s."
            )
            % (repo, path)
        )
        self.repo = repo
        self.path = path


class IndexNotProvided(Exception):
    """Raised when a repository does not publish a files index."""

    def __init__(self, uri):
        self.uri = uri
        super().__init__(str(uri))


def _writable_directory(path: str) -> bool:
    """Check whether a directory can be created/written by the current user."""
    probe = path
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent

    return bool(probe) and os.access(probe, os.W_OK)


def _local_path(uri) -> str:
    path = uri.path()
    rooted = util.join_path(ctx.config.dest_dir(), path)
    if os.path.exists(rooted):
        return rooted
    return path


def _remote_sha1(uri) -> str | None:
    """Fetch the remote files index checksum.

    Raises IndexNotProvided when the repository does not publish a files
    index, and returns None when the checksum could not be checked for another
    reason (for example, a network failure).
    """
    if uri.is_local_file():
        try:
            with open(_local_path(uri) + ".sha1sum") as f:
                return f.read().splitlines()[0].strip()
        except (OSError, IndexError) as e:
            ctx.ui.debug(
                # . Files index is not a proper noun.
                _("Unable to retrieve files index checksum for %s: %s")
                % (uri, e)
            )
            raise IndexNotProvided(uri)

    try:
        from pisi.fetcher import Fetcher

        response = Fetcher().session.get(str(uri) + ".sha1sum", timeout=15)
        try:
            if response.status_code == 404:
                raise IndexNotProvided(uri)
            response.raise_for_status()
            lines = response.text.splitlines()
            return lines[0].strip() if lines else None
        finally:
            response.close()
    except IndexNotProvided:
        raise
    except (RequestException, TypeError, ValueError) as e:
        ctx.ui.debug(
            # . Files index is not a proper noun.
            _("Unable to retrieve files index checksum for %s: %s") % (uri, e)
        )
        return None


def _index_size(uri) -> int:
    """Try to obtain the files index size for the download prompt."""
    if uri.is_local_file():
        try:
            return os.path.getsize(_local_path(uri))
        except OSError:
            return 0

    try:
        from pisi.fetcher import Fetcher

        response = Fetcher().session.head(
            uri.get_uri(), allow_redirects=True, timeout=15
        )
        try:
            if response.ok:
                return int(response.headers.get("Content-Length") or 0)
        finally:
            response.close()
    except (RequestException, TypeError, ValueError) as e:
        ctx.ui.debug(
            _("Unable to determine files index size for %s: %s") % (uri, e)
        )

    return 0


def _size_text(size: int) -> str:
    if not size:
        return ""
    value, unit = util.human_readable_size(size)
    return f"{value:.1f} {unit.strip()}"


def ensure_index(
    repo: str,
    force: bool = False,
    allow_download: bool = True,
    warn_unavailable: bool = True,
) -> bool:
    """Ensure the files index for *repo* is present and current.

    Returns True when a usable files index is available. Prompts before
    downloading a remote index, and raises NeedElevation when the index
    directory is not writable.

    When allow_download is False, a missing index is not downloaded. A cached
    index is still used, and an out-of-date cached index still prompts for
    update. warn_unavailable controls warnings for repositories without a
    files index.
    """
    filesdb = pisi.db.filesindexdb.FilesIndexDB()
    uri = filesdb.get_files_uri(repo)

    # Local repositories are read in place; there is nothing to download or
    # cache. This also makes their files index usable when every requested
    # path already belongs to an installed package.
    if uri.is_local_file():
        source_path = filesdb.get_local_source_path(uri)
        if os.path.exists(source_path):
            return True

    path = filesdb.get_index_path(repo)
    has_local = os.path.exists(path)

    if not has_local and not allow_download:
        return False

    local_sha1 = util.sha1_file(path) if has_local else None

    try:
        remote_sha1 = _remote_sha1(uri)
    except IndexNotProvided:
        if has_local:
            ctx.ui.debug(
                _(
                    "Repository %s does not provide a files index; using "
                    "the cached index."
                )
                % repo
            )
            return True

        if not warn_unavailable:
            return False

        ctx.ui.warning(
            _(
                "Repository %s does not provide a files index; remote file "
                "search is unavailable for it."
            )
            % repo
        )
        return False

    if remote_sha1 is None:
        if has_local:
            ctx.ui.debug(
                _(
                    "Unable to check the files index for repository %s; "
                    "using the cached index."
                )
                % repo
            )
            return True

        if not warn_unavailable:
            return False

        ctx.ui.warning(
            _(
                "Unable to check the files index for repository %s; remote "
                "file search is unavailable."
            )
            % repo
        )
        return False

    if has_local and local_sha1 == remote_sha1 and not force:
        return True

    if uri.is_local_file():
        should_download = True
    else:
        if has_local:
            message = _(
                "The files index for repository %s has been updated. "
                "Download it now?"
            ) % repo
        else:
            size = _size_text(_index_size(uri))
            if size:
                message = _(
                    "Download the files index for repository %s (%s)?"
                ) % (repo, size)
            else:
                message = _(
                    "Download the files index for repository %s? "
                    "This may be several megabytes."
                ) % repo

        should_download = ctx.ui.confirm(message)
        if not should_download:
            if has_local:
                ctx.ui.warning(
                    _("Using cached files index for repository %s.") % repo
                )
                return True
            return False

    index_dir = os.path.dirname(path)
    if not _writable_directory(index_dir):
        raise NeedElevation(repo, index_dir)

    try:
        util.ensure_dirs(index_dir)
        pisi.file.File.download(
            uri,
            index_dir,
            sha1sum=True,
            compress=None,
            copylocal=True,
        )
    except pisi.file.AlreadyHaveException:
        pass
    except (pisi.Exception, OSError) as e:
        if has_local:
            ctx.ui.warning(
                _("Unable to update files index for repository %s: %s")
                % (repo, e)
            )
            return True

        ctx.ui.warning(
            _("Unable to download files index for repository %s: %s")
            % (repo, e)
        )
        return False

    if not os.path.exists(path):
        ctx.ui.warning(
            _("Files index for repository %s was not downloaded.") % repo
        )
        return has_local

    try:
        filesdb.store_uri(repo, uri)
    except OSError as e:
        ctx.ui.warning(
            _("Unable to store files index location for repository %s: %s")
            % (repo, e)
        )
        return False

    return True


def search_files(
    terms,
    repo: str | None = None,
    allow_download: bool = True,
    warn_unavailable: bool = True,
):
    """Search remote files indexes for the given terms.

    Returns a mapping of term -> list of FileMatch entries and the list of
    repositories whose files indexes were actually searched.
    """
    filesdb = pisi.db.filesindexdb.FilesIndexDB()
    if repo:
        repos = [repo]
    else:
        repos = filesdb.repodb.list_repos()

    available = []
    for candidate in repos:
        if ensure_index(
            candidate,
            allow_download=allow_download,
            warn_unavailable=warn_unavailable,
        ):
            available.append(candidate)

    if not available:
        return {term: [] for term in terms}, []

    return filesdb.search(terms, repos=available), available
