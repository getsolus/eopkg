# SPDX-FileCopyrightText: 2005-2011 TUBITAK/UEKAE, 2013-2017 Ikey Doherty, Solus Project
# SPDX-License-Identifier: GPL-2.0-or-later

"""Files module provides access to files.xml. files.xml is generated
during the build process of a package and used in installation."""


# autoxml generates __init__ and assigns these attributes at runtime.
# pyright: reportUninitializedInstanceVariable=false

import pisi.pxml.autoxml as autoxml

class ExtendedAttribute(metaclass=autoxml.autoxml):
    """XAttr holds a key/value mapping of extended attributes """

    a_label = [autoxml.String, autoxml.MANDATORY]
    label: "str"
    s_value = [autoxml.String, autoxml.MANDATORY]
    value: "str"

class FileInfo(metaclass=autoxml.autoxml):
    """File holds the information for a File node/tag in files.xml"""

    t_Path = [autoxml.String, autoxml.MANDATORY]
    path: "str"
    t_Type = [autoxml.String, autoxml.MANDATORY]
    type: "str"
    t_Size = [autoxml.Long, autoxml.OPTIONAL]
    size: "int | None"
    t_Uid = [autoxml.String, autoxml.OPTIONAL]
    uid: "str | None"
    t_Gid = [autoxml.String, autoxml.OPTIONAL]
    gid: "str | None"
    t_Mode = [autoxml.String, autoxml.OPTIONAL]
    mode: "str | None"
    t_Hash = [autoxml.String, autoxml.OPTIONAL, "SHA1Sum"]
    hash: "str | None"
    t_Permanent = [autoxml.String, autoxml.OPTIONAL]
    permanent: "str | None"
    t_ExtendedAttributes = [[ExtendedAttribute], autoxml.OPTIONAL]
    extendedAttributes: "list[ExtendedAttribute]"

    def __str__(self):
        s = "/%s, type: %s, size: %s, sha1sum: %s" % (
            self.path,
            self.type,
            self.size,
            self.hash,
        )
        return s

class Files(autoxml.xmlfile.XmlFile, metaclass=autoxml.autoxml):
    tag = "Files"

    t_List = [[FileInfo], autoxml.OPTIONAL, "File"]
    list: "list[FileInfo]"

    def append(self, fileinfo):
        self.list.append(fileinfo)
