#!/bin/sh
set -eu

python3 -m PyInstaller --noconfirm --clean --onedir \
    --name uzdeckqt \
    --add-data /src/buttons:buttons \
    --add-binary /usr/lib/x86_64-linux-gnu/libSDL2-2.0.so.0:. \
    /src/main.py

mkdir -p AppDir/usr/bin AppDir/usr/share/doc/uzdeckqt
cp -a dist/uzdeckqt/. AppDir/usr/bin/
rm AppDir/usr/bin/_internal/libstdc++.so.6
rm AppDir/usr/bin/_internal/libglib-2.0.so.0 \
    AppDir/usr/bin/_internal/libgio-2.0.so.0 \
    AppDir/usr/bin/_internal/libgobject-2.0.so.0 \
    AppDir/usr/bin/_internal/libgmodule-2.0.so.0 \
    AppDir/usr/bin/_internal/libgthread-2.0.so.0
cp /src/packaging/uzdeckqt.desktop AppDir/
cp /src/packaging/uzdeckqt.svg AppDir/
cp /src/README.md AppDir/usr/share/doc/uzdeckqt/
cp /src/packaging/THIRD-PARTY.txt AppDir/usr/share/doc/uzdeckqt/

mkdir -p AppDir/usr/bin AppDir/usr/lib AppDir/etc/ssl/certs
cp /usr/bin/curl AppDir/usr/bin/curl
ldd /usr/bin/curl | awk '/=> \// { print $3 } /^\// { print $1 }' |
    sort -u |
    while read -r library; do
        destination="AppDir${library}"
        mkdir -p "$(dirname "$destination")"
        cp -L "$library" "$destination"
    done
cp /etc/ssl/certs/ca-certificates.crt AppDir/etc/ssl/certs/ca-certificates.crt

mkdir -p AppDir/usr/share/doc/uzdeckqt/system-packages
for copyright in /usr/share/doc/*/copyright; do
    package=$(basename "$(dirname "$copyright")")
    cp "$copyright" "AppDir/usr/share/doc/uzdeckqt/system-packages/$package"
done
cp /usr/share/common-licenses/LGPL-3 /usr/share/common-licenses/LGPL-2.1 \
    /usr/share/common-licenses/GPL-3 AppDir/usr/share/doc/uzdeckqt/
cp /usr/local/lib/python3.10/dist-packages/PySide6-6.8.3.dist-info/METADATA \
    AppDir/usr/share/doc/uzdeckqt/PySide6-METADATA
cp /usr/local/lib/python3.10/dist-packages/PySide6_Essentials-6.8.3.dist-info/METADATA \
    AppDir/usr/share/doc/uzdeckqt/PySide6-Essentials-METADATA
cp /usr/local/lib/python3.10/dist-packages/shiboken6-6.8.3.dist-info/METADATA \
    AppDir/usr/share/doc/uzdeckqt/shiboken6-METADATA
cp /usr/local/lib/python3.10/dist-packages/PyYAML-6.0.2.dist-info/LICENSE \
    AppDir/usr/share/doc/uzdeckqt/PyYAML-LICENSE
cp /usr/local/lib/python3.10/dist-packages/pyinstaller-6.16.0.dist-info/licenses/COPYING.txt \
    AppDir/usr/share/doc/uzdeckqt/PyInstaller-COPYING

cat > AppDir/AppRun <<'EOF'
#!/bin/sh
set -eu
if [ "${QT_PLUGIN_PATH+x}" ]; then
    export ADL_ORIGINAL_QT_PLUGIN_PATH="$QT_PLUGIN_PATH"
else
    unset ADL_ORIGINAL_QT_PLUGIN_PATH
fi
if [ "${QML2_IMPORT_PATH+x}" ]; then
    export ADL_ORIGINAL_QML2_IMPORT_PATH="$QML2_IMPORT_PATH"
else
    unset ADL_ORIGINAL_QML2_IMPORT_PATH
fi
export LD_LIBRARY_PATH="$APPDIR/usr/lib:${LD_LIBRARY_PATH:-}"
export CURL_CA_BUNDLE="$APPDIR/etc/ssl/certs/ca-certificates.crt"
exec "$APPDIR/usr/bin/uzdeckqt" "$@"
EOF
chmod +x AppDir/AppRun

ARCH=x86_64 /opt/appimagetool/AppRun --runtime-file /opt/appimage-runtime-x86_64 \
    --mksquashfs-opt=-processors \
    --mksquashfs-opt=2 AppDir /out/UZDeckQt.AppImage
