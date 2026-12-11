FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    binutils ca-certificates curl file python3 python3-pip libpython3.10 squashfs-tools \
    libsdl2-2.0-0 libatomic1 libegl1 libfontconfig1 libgl1 libglib2.0-0 libgtk-3-0 \
    libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
    libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0

RUN python3 -m pip install --no-cache-dir \
    PyInstaller==6.16.0 PySide6==6.8.3 PyYAML==6.0.2

RUN curl -fsSL -o /tmp/appimagetool.AppImage \
    https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage \
    && echo "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0  /tmp/appimagetool.AppImage" | sha256sum -c - \
    && chmod +x /tmp/appimagetool.AppImage \
    && cd /opt && /tmp/appimagetool.AppImage --appimage-extract \
    && mv /opt/squashfs-root /opt/appimagetool \
    && rm /tmp/appimagetool.AppImage

RUN curl -fsSL -o /opt/appimage-runtime-x86_64 \
    https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64 \
    && echo "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d  /opt/appimage-runtime-x86_64" | sha256sum -c -

RUN mkdir -p /tmp/build && chmod 1777 /tmp/build
WORKDIR /tmp/build
ENTRYPOINT ["/src/packaging/build-in-container.sh"]
