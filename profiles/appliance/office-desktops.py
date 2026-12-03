#!/usr/bin/python3
"""Use the installed office desktop metadata, preserving its MIME types, actions and icons."""
from pathlib import Path
import re

OFFICE = {
    'libreoffice-writer': ('文字处理', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'libreoffice-calc': ('电子表格', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'libreoffice-impress': ('演示文稿', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'libreoffice-draw': ('绘图', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'wps-office-wps': ('WPS 文字', 'QT_IM_MODULE=fcitx XMODIFIERS=@im=fcitx'),
    'wps-office-et': ('WPS 表格', 'QT_IM_MODULE=fcitx XMODIFIERS=@im=fcitx'),
    'wps-office-wpp': ('WPS 演示', 'QT_IM_MODULE=fcitx XMODIFIERS=@im=fcitx'),
}
def configure(source, target):
    target.mkdir(parents=True, exist_ok=True)
    for app, (name, environment) in OFFICE.items():
        entry = source / (app + '.desktop')
        dest = target / entry.name
        if not entry.is_file():
            dest.unlink(missing_ok=True)
            continue
        lines = []
        for line in entry.read_text().splitlines():
            if line.startswith('Exec='):
                line = 'Exec=env ' + environment + ' ' + line[5:]
            if line.startswith('Name[zh_CN]=') and '[Desktop Entry]' in lines and not any(
                    s.startswith('[Desktop Action ') for s in lines):
                continue
            lines.append(line)
            if line == '[Desktop Entry]':
                lines.append('Name[zh_CN]=' + name)
        tmp = dest.with_suffix('.new')
        tmp.write_text('\n'.join(lines) + '\n')
        tmp.replace(dest)

if __name__ == '__main__':
    configure(Path('/usr/share/applications'), Path('/run/xr-office/applications'))
