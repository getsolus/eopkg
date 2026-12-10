# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

import os
import pickle
import time

import pisi
from pisi import context as ctx
from pisi import util
from pisi import translate as _

# lower borks for international locales. What we want is ascii lower.
ascii_lowercase = "abcdefghijklmnopqrstuvwxyz"
ascii_uppercase = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
lower_map = str.maketrans(ascii_uppercase, ascii_lowercase)


class Singleton(object):
    _the_instances = {}

    def __new__(type):
        if not type.__name__ in Singleton._the_instances:
            Singleton._the_instances[type.__name__] = object.__new__(type)
        return Singleton._the_instances[type.__name__]

    @property
    def _instance(self):
        return self._the_instances[type(self).__name__]

    @_instance.setter
    def _instance(self, value):
        self._the_instances[type(self).__name__] = value

    def _delete(self):
        # FIXME: After invalidate, previously initialized db object becomes stale
        del self._the_instances[type(self).__name__]


class LazyDB(Singleton):
    # Make sure that caches get invalidated when switching between pisi/eopkg versions
    cache_version = pisi.__version__

    def __init__(self, cacheable=False, cachedir=None):
        if "initialized" not in self.__dict__:
            self.initialized = False
        self.cacheable = cacheable
        self.cachedir = cachedir

    def is_initialized(self):
        return self.initialized

    def __cache_file(self):
        return util.join_path(
            ctx.config.cache_root_dir(),
            "%s.cache" % self.__class__.__name__.translate(lower_map),
        )

    def __cache_version_file(self):
        return "%s.version" % self.__cache_file()

    def cache_save(self):
        if not (os.access(ctx.config.cache_root_dir(), os.W_OK) and self.cacheable):
            return

        cache_file = self.__cache_file()
        version_file = self.__cache_version_file()
        tmp_cache = cache_file + ctx.const.temporary_suffix
        tmp_version = version_file + ctx.const.temporary_suffix

        # Write both files through a sibling temp file, fsync it, then rename
        # over the destination. A crash can then never leave a half-written
        # pickle that a later run mistakes for a valid cache.
        #
        # The cache is committed before the version marker: if the save is
        # interrupted, the worst case is a stale/absent marker (which forces
        # a rebuild), never a fresh marker pointing at a stale pickle.
        try:
            with open(tmp_cache, "wb") as f:
                pickle.dump(self._instance, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_cache, cache_file)
            util.fsync_dir(os.path.dirname(cache_file))

            with open(tmp_version, "w") as f:
                f.write(LazyDB.cache_version)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_version, version_file)
            util.fsync_dir(os.path.dirname(version_file))
        finally:
            for tmp in (tmp_cache, tmp_version):
                try:
                    os.remove(tmp)
                except FileNotFoundError:
                    pass

    def cache_valid(self):
        try:
            with open(self.__cache_version_file()) as f:
                ver = f.read().strip()
        except OSError:
            return False
        return ver == LazyDB.cache_version

    def cache_load(self):
        cache_file = self.__cache_file()
        if os.path.exists(cache_file) and self.cache_valid():
            try:
                # Note that cache_version is checked prior to load,
                # which means that using utf-8 encoding here is not an issue
                # as we will only attempt to load a pickle cache which has
                # been written with the current version of the codebase;
                # this is particularly relevant if the pickle cache was
                # written in py2 w/latin1 encoding.
                with open(cache_file, "rb") as f:
                    self._instance = pickle.load(f, encoding="utf-8")
                return True
            except Exception as e:  # noqa: BLE001
                # If loading the pickle cache fails in any way it's safer to discard it
                # and trivially rebuild it.
                ctx.ui.debug(_("Discarding unreadable cache %s: %s") % (cache_file, e))
                if os.access(ctx.config.cache_root_dir(), os.W_OK):
                    try:
                        os.unlink(cache_file)
                    except OSError:
                        pass
                return False
        return False

    def cache_flush(self):
        for path in [self.__cache_file(), self.__cache_version_file()]:
            for candidate in (path, path + ctx.const.temporary_suffix):
                try:
                    os.remove(candidate)
                except FileNotFoundError:
                    pass

    def invalidate(self):
        self._delete()

    def cache_regenerate(self):
        try:
            self.this_attr_does_not_exist()
        except AttributeError:
            pass

    def __init(self):
        if not self.cache_load():
            self.init()

    def __getattr__(self, attr):
        if not attr == "__setstate__" and not self.initialized:
            start = time.time()
            self.__init()
            end = time.time()
            ctx.ui.debug(
                "%s initialized in %s." % (self.__class__.__name__, end - start)
            )
            self.initialized = True

        if attr not in self.__dict__:
            raise AttributeError(attr)

        return self.__dict__[attr]
