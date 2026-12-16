# Chrome on a virtual display, started on demand. A small controller (app/ctl.py) and Caddy stay up;
# Xvfb, x11vnc, websockify and Chrome run only between /ctl/start and /ctl/stop.
# The pipeline passes VERSION (the release tag); /healthz returns it.
FROM docker.io/library/debian:trixie-slim@sha256:ab3b3c8c5159eebfca4376430132d53c4d425f869c765ecbe47177a030da575d
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
      caddy python3 tini xvfb x11vnc novnc python3-websockify fonts-dejavu-core fonts-noto-color-emoji \
 && curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
      | gpg --dearmor -o /usr/share/keyrings/google-chrome.gpg \
 && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
      > /etc/apt/sources.list.d/google-chrome.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends google-chrome-stable \
 && apt-get purge -y gnupg && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -o 10001 -g 10001 /profile
COPY app/ /app/
ARG VERSION=dev
# The root is read-only: everything that writes goes to /tmp (tmpfs) or /profile (the volume).
ENV VERSION=$VERSION PORT=3000 HOME=/tmp/home XDG_CONFIG_HOME=/tmp/home/.config XDG_DATA_HOME=/tmp/home/.local/share
USER 10001:10001
EXPOSE 3000
# tini reaps the orphans Chrome leaves behind; ctl.py is not an init.
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python3", "/app/ctl.py"]
