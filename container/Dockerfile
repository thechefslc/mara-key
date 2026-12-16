# Mara Key marquee player as a container: one image per arch (linux/arm64 for Pi-class boxes, linux/amd64
# for x86 mini PCs), built by scripts/build-image.sh. Debian trixie pins ffmpeg 7.1, the build the player's timings
# were measured on (Mara, Orange Pi Zero 3). How to run it: docs/CONTAINER.md, container/compose.yaml.
FROM debian:trixie-slim

# Debian's ffmpeg drags in Mesa's GPU drivers + LLVM (~250 MB, via SDL/libgbm) that a framebuffer player never loads
# (they are dlopen'ed backends, nothing links them): removed, then every library ffmpeg/ffprobe need must still resolve.
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 ffmpeg fonts-dejavu-core tzdata tini openssh-client ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && dpkg --remove --force-depends mesa-libgallium libllvm19 libz3-4 libgl1-mesa-dri libglx-mesa0 2>&1 | grep -v "^dpkg: warning\|depends on\|^ " || true \
 && ! ldd /usr/bin/ffmpeg /usr/bin/ffprobe | grep -q "not found" \
 && ffmpeg -hide_banner -version >/dev/null \
 && groupadd --system --gid 8090 mara-key \
 && useradd --system --uid 8090 --gid 8090 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin \
      --groups video mara-key   # fixed 8090 (like the port): host folders show who owns them

# the same layout as a bare-metal install (scripts/install.sh), so the player needs no container mode
COPY marakey /opt/mara-key/marakey
COPY integrations /opt/mara-key/integrations
COPY feeders/hiscore/hiscore.py /opt/mara-key/feeders/hiscore/hiscore.py
COPY config/config.example.toml /opt/mara-key/config/config.example.toml
# Mara Key's own default art (island scenes + holiday versions, system marquees, alert cards, widget backgrounds):
# in the image, nothing downloaded at start. Staged by scripts/build-image.sh from the release art.
COPY container/default-art /var/lib/mara-key/default-art
COPY container/entrypoint.sh /usr/local/bin/mara-key-entrypoint

RUN find /opt/mara-key -name __pycache__ -prune -exec rm -rf {} + \
 && python3 -m compileall -q /opt/mara-key/marakey \
 && chmod 755 /usr/local/bin/mara-key-entrypoint \
 && install -d -m 755 /etc/mara-key /var/lib/mara-key/art /var/lib/mara-key/art/scenes /var/lib/mara-key/art/alerts /var/lib/mara-key/pack \
 && install -d -o mara-key -g mara-key -m 750 /var/lib/mara-key/state

WORKDIR /opt/mara-key
ENV RUNTIME_DIRECTORY=/run/mara-key PYTHONDONTWRITEBYTECODE=1
EXPOSE 8090
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/v1/status', timeout=4)"]
# tini first: SIGTERM reaches the player (it draws the shutdown screen, then stops its ffmpegs), children are reaped
ENTRYPOINT ["tini", "--", "mara-key-entrypoint"]
