# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

"""Access to locally cached repository files indexes."""

from __future__ import annotations

import bz2
import contextlib
import os
import urllib.parse
import xml.etree.ElementTree as ET
from typing import NamedTuple

import lzma_mt

import pisi
import pisi.context as ctx
import pisi.db.repodb
import pisi.uri
from pisi import translate as _
from pisi import util


class FileMatch(NamedTuple):
    """A file found in a repository files index."""

    repo: str
    package: str
    version: str | None
    release: str | None
    path: str


class FilesIndexDB:
    """Read and locate the files index of a repository."""

    def __init__(self):
        self.repodb = pisi.db.repodb.RepoDB()

    def get_index_dir(self, repo: str) -> str:
        return os.path.join(ctx.config.index_dir(), repo)

    def get_uri_marker_path(self, repo: str) -> str:
        return os.path.join(self.get_index_dir(repo), ctx.const.files_index_uri)

    def get_files_uri(self, repo: str):
        """Return the files index URI, preferring the stored marker."""
        try:
            with open(self.get_uri_marker_path(repo)) as f:
                uri = f.read().strip()
            if uri:
                return pisi.uri.URI(uri)
        except OSError:
            pass

        return pisi.uri.URI(self.derive_files_uri(self.repodb.get_repo(repo).indexuri))

    @staticmethod
    def get_local_source_path(uri) -> str:
        """Return a local files index path, respecting a destdir if needed."""
        path = uri.path()
        rooted = util.join_path(ctx.config.dest_dir(), path)
        if os.path.exists(rooted):
            return rooted
        return path

    def get_index_path(self, repo: str) -> str:
        uri = self.get_files_uri(repo)

        # Local repositories can be read directly. This avoids copying the
        # index into the system index directory and keeps local builds fresh.
        if uri.is_local_file():
            source_path = self.get_local_source_path(uri)
            if os.path.exists(source_path):
                return source_path

        filename = uri.filename() or ctx.const.files_index
        return os.path.join(self.get_index_dir(repo), filename)

    def has_index(self, repo: str) -> bool:
        return os.path.exists(self.get_index_path(repo))

    def store_uri(self, repo: str, uri):
        util.ensure_dirs(self.get_index_dir(repo))
        with open(self.get_uri_marker_path(repo), "w") as f:
            f.write(str(uri))

    @staticmethod
    def derive_files_uri(index_uri) -> str:
        """Derive the files index URI from a repository index URI.

        The files index is published beside the repository index under the
        standard name, using the same supported compression suffix.
        """
        parts = urllib.parse.urlsplit(str(index_uri))
        compression = next(
            (
                suffix
                for suffix in (ctx.const.xz_suffix, ctx.const.bz2_suffix)
                if parts.path.endswith(suffix)
            ),
            "",
        )

        path = os.path.join(
            os.path.dirname(parts.path), ctx.const.files_index + compression
        )
        return urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, path, parts.query, parts.fragment)
        )

    def search(self, terms, repos=None) -> dict[str, list[FileMatch]]:
        """Search the given terms in cached repository files indexes.

        ``terms`` is a list of original search strings. The result maps each
        original term to a list of ``FileMatch`` entries. Matching is a
        case-insensitive substring search, mirroring the slow path used for
        installed package files.
        """
        results: dict[str, list[FileMatch]] = {term: [] for term in terms}
        needles = [
            (term, (term[1:] if term.startswith("/") else term).casefold())
            for term in terms
        ]

        if repos is None:
            repos = self.repodb.list_repos()

        for repo in repos:
            index_path = self.get_index_path(repo)
            if not os.path.exists(index_path):
                continue

            with contextlib.ExitStack() as stack:
                if index_path.endswith(ctx.const.xz_suffix):
                    stream = stack.enter_context(
                        lzma_mt.open(index_path, "rb", threads=0)
                    )
                elif index_path.endswith(ctx.const.bz2_suffix):
                    stream = stack.enter_context(bz2.open(index_path, "rb"))
                else:
                    stream = stack.enter_context(open(index_path, "rb"))

                try:
                    self._search_stream(stream, repo, needles, results)
                except (ET.ParseError, lzma_mt.LZMAError, OSError) as e:
                    ctx.ui.warning(
                        _("Unable to read files index for repository %s: %s")
                        % (repo, e)
                    )

        return results

    @staticmethod
    def _search_stream(stream, repo, needles, results):
        name = version = release = None

        for _event, elem in ET.iterparse(stream, events=("end",)):
            tag = elem.tag

            if tag == "File":
                path = elem.text or ""
                if name and path:
                    folded = path.casefold()
                    for term, needle in needles:
                        if needle in folded:
                            results[term].append(
                                FileMatch(
                                    repo=repo,
                                    package=name,
                                    version=version or None,
                                    release=release or None,
                                    path=path,
                                )
                            )
                elem.clear()
            elif tag == "Name":
                name = elem.text or ""
            elif tag == "Version":
                version = elem.text or ""
            elif tag == "Release":
                release = elem.text or ""
            elif tag == "Package":
                elem.clear()
                name = version = release = None
