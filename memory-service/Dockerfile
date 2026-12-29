# Hello60 memory service (Omega Memory). Build from this folder: docker build -t hello60-memory .
# Node 22.18 or later runs the TypeScript directly; no build step.
# On Railway, set RAILWAY_RUN_UID=0 on this service: Railway mounts volumes as root, and as user "node" every save
# would fail. /health makes a real write, so that case shows as down. Railway refuses a VOLUME line in a Dockerfile;
# attach a Railway volume at /data instead (docker run -v works the same).
FROM node:22-slim
ENV NODE_ENV=production PORT=8787 MEMORY_DIR=/data HOST=::
WORKDIR /srv
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY src ./src
RUN mkdir -p /data && chown node:node /data
USER node
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||8787)+'/health').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"
CMD ["node", "src/main.ts"]
