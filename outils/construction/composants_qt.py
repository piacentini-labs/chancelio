"""Seuls modules Qt nécessaires à Chancelio ; l'autocontrôle d'une version compilée vérifie qu'il n'en manque pas."""
import re

MODULES = {"Core", "Gui", "Widgets", "Network", "Svg", "OpenGL", "OpenGLWidgets", "PrintSupport", "Positioning", "WebChannel", "WebEngineCore",
           "WebEngineWidgets", "Qml", "QmlModels", "QmlMeta", "QmlWorkerScript", "Quick", "QuickWidgets",
           "DBus", "XcbQpa", "WaylandClient", "WaylandEglClientHwIntegration", "WlShellIntegration", "EglFSDeviceIntegration", "EglFsKmsSupport",
           "EglFsKmsGbmSupport"}  # deux dernières lignes : Linux
GREFFONS_INUTILES = {"qmltooling", "position", "generic", "egldeviceintegrations", "platforminputcontexts/qtvirtualkeyboardplugin", "sqldrivers",
                     "multimedia", "designer", "assetimporters", "scxmldatamodel", "webview", "texttospeech", "sensors", "canbus", "geometryloaders",
                     "geoservices", "renderers", "renderplugins", "sceneparsers", "qmllint", "qmlls", "help", "vectorimageformats"}
LANGUES = ("/fr.pak", "/nl.pak", "/en-US.pak", "/de.pak")


def utile(nom: str) -> bool:
    """nom : chemin d'un fichier, commençant par « PySide6/ » pour ceux de Qt."""
    n = nom.replace("\\", "/")
    if not n.startswith("PySide6/"):
        return True
    if ".debug." in n or re.search(r"(^|/)qml/", n):
        return False
    if "qtwebengine_locales/" in n:
        return n.endswith(LANGUES)
    if "/translations/" in n:
        return n.endswith(("_fr.qm", "_en.qm"))
    if "/plugins/" in n:
        reste = n.split("/plugins/", 1)[1]
        return not any(reste.startswith((g + "/", g + ".")) for g in GREFFONS_INUTILES) and "virtualkeyboard" not in reste and "qpdf" not in reste
    m = re.search(r"/(?:lib)?Qt6?([A-Za-z0-9]+?)(?:\.abi3)?\.(?:dll|pyd|so)(?:\.\d+)*$", n)
    return m is None or m.group(1) in MODULES
