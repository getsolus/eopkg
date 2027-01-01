# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

import sys
import os

import pisi.context as ctx
import pisi.constants
import pisi.signalhandler
import pisi.ui

from pisi import translate as _

# global variables here
PKEXEC = "/usr/bin/pkexec"

const = pisi.constants.Constants()
sig = pisi.signalhandler.SignalHandler()

config = None

log = None

# used for bug #10568
locked = False


def set_option(opt, val):
    config.set_option(opt, val)


def get_option(opt):
    return config and config.get_option(opt)


ui = pisi.ui.UI()

# stdout, stderr for eopkg API
stdout = None
stderr = None

# usysconf binary
usysconf_binary = "/usr/sbin/usysconf"
can_usysconf = True

# Bug #2879
# FIXME: Maybe we can create a simple rollback mechanism. There are other
# places which need this, too.
# this is needed in build process to clean after if something goes wrong.
build_leftover = None


def exec_usysconf():
    """Just stick this all in the one place"""
    global ui
    global usysconf_binary
    global can_usysconf

    if not can_usysconf:
        return

    # We must survive not having usysconf just in case of derp.
    if not os.path.exists(usysconf_binary):
        ui.error(_("usysconf not installed. Please upgrade!"))
        return

    # Tell UI tools the system configuration is running; the frontend
    # decides whether the binary's output reaches the terminal (CLI) or
    # is suppressed (PackageKit, whose stdout is parsed by packagekitd).
    try:
        ui.run_usysconf(usysconf_binary, 'run')
    except Exception as e:
        if ctx:
            ctx.ui.error(_("Failed to configure system"))
        raise e

def reexec_with_pkexec(args=None, assume_yes=False, error_message=None):
    """Replace the current process with an elevated copy of this command.

    When ``assume_yes`` is true, ``-y`` is inserted unless the parsed options
    already assume yes.

    ``error_message`` may be a ``%s`` format string used to wrap a failure to
    execute pkexec; the default reports that root privileges are required.
    """
    if args is None:
        args = sys.argv

    args = list(args)
    if assume_yes:
        yes_all = ctx.get_option("yes_all") if ctx else None
        if not yes_all:
            # Do this in case the args contain an option terminator (--)
            if len(args) > 1:
                args.insert(2, "-y")
            else:
                args.append("-y")

    # https://stackoverflow.com/a/73807992
    # --keep-cwd fixes a bug where eopkg does not preserve
    # the working directory when installing a .eopkg file
    try:
        os.execv(PKEXEC, [PKEXEC, "--keep-cwd"] + args)
    except OSError as e:
        if error_message is None:
            raise pisi.Error(_("You have to be root for this operation."))
        raise pisi.Error(error_message % e) from e
