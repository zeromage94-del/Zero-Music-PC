"""Qt Quick (QML) front-end for Zero Music.

The QML screens are a new *view* over the existing app: they read state from the running
``MainWindow`` and call the same methods the classic widgets call. Download engines, queue,
player, logins and settings are untouched. Everything in here can be turned off in Settings
(or with ``ZM_CLASSIC_UI=1``) to get the classic Qt Widgets screens back.
"""
