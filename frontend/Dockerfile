FROM node:24-alpine AS builder
WORKDIR /app
COPY . .
ARG BACKEND_URL
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_DEMO_MODE
ENV DOCKER_BUILD=1 NEXT_TELEMETRY_DISABLED=1
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi && \
    npm ci --no-audit --no-fund && npm run build && \
    cp -r public .next/standalone/ && cp -r .next/static .next/standalone/.next/ && \
    mv .next/standalone /runtime && rm -rf node_modules .next /root/.npm

FROM node:24-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0
COPY --from=builder --chown=node:node /runtime ./
USER node
EXPOSE 3000
CMD ["node", "server.js"]
