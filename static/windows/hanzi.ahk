#Requires AutoHotkey v2.0
#SingleInstance Force
; Hanzi-Popup fuer Windows 11 (wird von install.ps1 eingerichtet)
;   Win+M        zufaellige Vokabel      (ersetzt "alle minimieren" -> dafuer Win+D)
;   Win+Shift+M  Schreib-Quiz
;   Win+Ctrl+M   Zeichen-Modus
;   stuendlich 9-22 Uhr automatisch, ohne Fokus zu klauen, nicht bei Vollbild (Spiele)

URL := "__URL__"
PROFIL := EnvGet("LOCALAPPDATA") "\Hanzi\edge"
SetTitleMatchMode 2
FENSTER := "Hanzi-Popup ahk_exe msedge.exe"

EdgePfad() {
    for p in [EnvGet("ProgramFiles(x86)") "\Microsoft\Edge\Application\msedge.exe"
            , EnvGet("ProgramFiles") "\Microsoft\Edge\Application\msedge.exe"]
        if FileExist(p)
            return p
    return "msedge.exe"
}
EDGE := EdgePfad()

OeffnePopup(modus := "", fokus := true) {
    vorher := WinExist("A")
    if WinExist(FENSTER)
        WinClose(FENSTER)
    Run('"' EDGE '" --app="' URL '?popup=1&modus=' modus '" --user-data-dir="' PROFIL '"'
        . ' --window-size=400,330 --no-first-run --no-default-browser-check --autoplay-policy=no-user-gesture-required')
    if !WinWait(FENSTER, , 10)
        return
    MonitorGetWorkArea(MonitorGetPrimary(), &l, &t, &r, &b)
    WinGetPos(, , &w, &h, FENSTER)
    WinMove(l + (r - l - w) // 2, t + (b - t - h) // 2, , , FENSTER)   ; Bildschirmmitte
    WinSetAlwaysOnTop(1, FENSTER)
    if fokus
        WinActivate(FENSTER)
    else if vorher
        try WinActivate(vorher)
}

#m:: OeffnePopup()
#+m:: OeffnePopup("quiz")
#^m:: OeffnePopup("zeichen")

Vollbild() {
    try {
        hwnd := WinExist("A")
        if !hwnd
            return false
        cls := WinGetClass(hwnd)
        if (cls = "Progman" || cls = "WorkerW" || cls = "Shell_TrayWnd")
            return false
        WinGetPos(&x, &y, &w, &h, hwnd)
        MonitorGet(MonitorGetPrimary(), &l, &t, &r, &b)
        return (x <= l && y <= t && w >= r - l && h >= b - t)
    }
    return false
}

global letzteStunde := ""
Stuendlich() {
    global letzteStunde
    std := Integer(A_Hour)
    if (A_Min = "00" && std >= 9 && std <= 22 && letzteStunde != A_Hour) {
        letzteStunde := A_Hour
        if !Vollbild()
            OeffnePopup("", false)
    }
}
SetTimer(Stuendlich, 20000)
