# -*- coding: utf-8 -*-
def classFactory(iface):
    from .beepic_plugin import BeePicPlugin
    return BeePicPlugin(iface)
