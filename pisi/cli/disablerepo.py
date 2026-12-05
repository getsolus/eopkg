# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

import pisi.api
import pisi.context as ctx
import pisi.db
from pisi import translate as _
from pisi.cli import command


class DisableRepo(command.Command, metaclass=command.autocommand):
    __doc__ = _(
        """Disable repository

Usage: disable-repo [<repo1> <repo2> ... <repon>]

<repoi>: repository name

Disabled repositories are not taken into account in operations
"""
    )

    def __init__(self, args):
        super().__init__(args)
        self.repodb = pisi.db.repodb.RepoDB()

    name = ("disable-repo", "dr")

    def run(self):
        self.init(database=True)

        if not self.args:
            self.help()
            return

        for repo in self.args:
            if not self.repodb.has_repo(repo):
                ctx.ui.warning(
                    _("Repository '%s' does not exist. Cannot disable.") % repo
                )
                return

            pisi.api.set_repo_activity(repo, False)
