"""Made-up programs that open each kind of file and link, with the shape of pcscopio.defaults.look()."""
from pcscopio.defaults import kind

FIREFOX = "C:\\Program Files\\Mozilla Firefox\\firefox.exe"
LIBRE = "C:\\Program Files\\LibreOffice\\program\\"


def look():
    kinds = [kind("web", "https", "user", "Firefox", FIREFOX, browser=True),
             kind("web", "http", "user", "Firefox", FIREFOX, browser=True),
             kind("email", "mailto", "gone"),
             kind("pdf", ".pdf", "system", "Microsoft Edge",
                  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe", browser=True)]
    kinds += [kind("photos", ext, "system", "Photos", store=True) for ext in (".jpg", ".png", ".heic", ".webp")]
    kinds += [kind("music", ext, "user", "VLC media player", "C:\\Program Files\\VideoLAN\\VLC\\vlc.exe")
              for ext in (".mp3", ".flac", ".m4a")]
    kinds += [kind("video", ext, "user", "VLC media player", "C:\\Program Files\\VideoLAN\\VLC\\vlc.exe")
              for ext in (".mp4", ".mkv", ".mov")]
    kinds += [kind("documents", ".docx", "user", "LibreOffice Writer", LIBRE + "swriter.exe"),
              kind("documents", ".odt", "user", "LibreOffice Writer", LIBRE + "swriter.exe"),
              kind("documents", ".txt", "system", "Notepad", store=True),
              kind("sheets", ".xlsx", "user", "LibreOffice Calc", LIBRE + "scalc.exe"),
              kind("sheets", ".ods", "user", "LibreOffice Calc", LIBRE + "scalc.exe"),
              kind("sheets", ".csv", "user", "LibreOffice Calc", LIBRE + "scalc.exe"),
              kind("compressed", ".zip", "system", "Windows Explorer", "C:\\Windows\\explorer.exe"),
              kind("compressed", ".7z", "user", "7-Zip File Manager", "C:\\Program Files\\7-Zip\\7zFM.exe"),
              kind("compressed", ".rar", "user", "7-Zip File Manager", "C:\\Program Files\\7-Zip\\7zFM.exe"),
              kind("calls", "tel", "ask")]
    return {"system": "windows", "kinds": kinds}
