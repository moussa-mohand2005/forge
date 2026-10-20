FROM node:22-bookworm-slim

ENV npm_config_update_notifier=false \
    npm_config_fund=false \
    npm_config_cache=/tmp/npm-cache \
    PATH=/opt/forge/node_modules/.bin:$PATH

RUN mkdir -p /opt/forge && cd /opt/forge && npm install --ignore-scripts --save-exact vitest@3.2.4 @vitest/coverage-v8@3.2.4 typescript@5.9.3 @types/node@22.10.2 \
    && ln -s /opt/forge/node_modules /node_modules \
    && mkdir -p /opt/forge/node_modules/.vite-temp

WORKDIR /workspace
USER 65534:65534

