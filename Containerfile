# Non-root image. The pipeline passes VERSION (the release tag); /healthz returns it.
FROM docker.io/library/node:25-alpine@sha256:bdf2cca6fe3dabd014ea60163eca3f0f7015fbd5c7ee1b0e9ccb4ced6eb02ef4
WORKDIR /app
COPY package.json server.js ./
ARG VERSION=dev
ENV VERSION=$VERSION NODE_ENV=production
# A numeric UID above 0: a name can map to root. The app only reads its files.
USER 10001:10001
EXPOSE 3000
CMD ["node", "server.js"]
