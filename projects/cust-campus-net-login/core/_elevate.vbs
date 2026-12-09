' ============================================================
'  _elevate.vbs —— bat 自提权用的小工具
'
'  用法:  wscript "_elevate.vbs" "C:\path\to\xxx.bat"
'
'  作用:  以管理员身份重新运行传入的那个脚本。
'         放在这里而不是写在 bat 里，是为了避开 bat 内嵌 VBS
'         那一长串引号转义 —— 那种写法很容易因为路径带空格而失效。
' ============================================================
Option Explicit

Dim sh
If WScript.Arguments.Count = 0 Then
    WScript.Quit 1
End If

Set sh = CreateObject("Shell.Application")
' ShellExecute(文件, 参数, 工作目录, 动作, 窗口方式)
sh.ShellExecute WScript.Arguments(0), "", "", "runas", 1
