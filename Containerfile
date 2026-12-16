# Non-root image. The pipeline passes VERSION (the release tag); /healthz returns it.
FROM docker.io/library/node:26-alpine@sha256:df75aada7d777a1df91caffb68473c444bd6c9704280d878e6d66b4f638a58d3
WORKDIR /app
COPY package.json server.js ./
# The app runs with plain node; npm and its bundled packages only add CVEs to scan.
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx
ARG VERSION=dev
ENV VERSION=$VERSION NODE_ENV=production
# A numeric UID above 0: a name can map to root. The app only reads its files.
USER 10001:10001
EXPOSE 3000
CMD ["node", "server.js"]
