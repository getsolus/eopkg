# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

# autoxml generates __init__ and assigns these attributes at runtime.
# pyright: reportUninitializedInstanceVariable=false

import pisi
import pisi.pxml.xmlfile as xmlfile
import pisi.pxml.autoxml as autoxml


class Error(pisi.Error):
    pass


class Group(xmlfile.XmlFile, metaclass=autoxml.autoxml):
    "representation for group declarations"

    t_Name = [autoxml.String, autoxml.MANDATORY]
    name: "str"
    t_LocalName = [autoxml.LocalText, autoxml.MANDATORY]
    localName: "autoxml.LocalText"
    t_Icon = [autoxml.String, autoxml.OPTIONAL]
    icon: "str | None"


class Groups(xmlfile.XmlFile, metaclass=autoxml.autoxml):
    "representation for component declarations"

    tag = "PISI"

    t_Groups = [[Group], autoxml.OPTIONAL, "Groups/Group"]
    groups: "list[Group]"
