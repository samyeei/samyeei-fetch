FROM node:24-bookworm-slim AS parser
WORKDIR /jav
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && curl -fsSL --retry 3 https://codeload.github.com/ovnrain/javbus-api/tar.gz/99a622abd6ebeba305080f8d33381b49557431ba -o /tmp/jav.tar.gz \
    && echo '321110c504af4dd0618acd97a40713b227a7d08f42687818bfa1804269f299b2  /tmp/jav.tar.gz' | sha256sum -c - \
    && tar xzf /tmp/jav.tar.gz --strip-components=1 \
    && sed -i 's/if (img) {/if (img \&\& !process.env.JAVBUS_SKIP_PROBE) {/' api/javbus-parser.ts \
    && npm install -g pnpm@12.30.1 \
    && pnpm install --ignore-scripts --frozen-lockfile \
    && pnpm run build
RUN curl -fsSL --retry 3 https://raw.githubusercontent.com/net900/missav-batch-downloader/a53ed83a11ff18f655ba570c5df51a3d7a91ffe4/batch_m3u8.py -o /tmp/batch_m3u8.py \
    && echo '9b1d14fcf5c96ebc985fe7df42327dfc13f631353a8c359f4b2e0f163f485578  /tmp/batch_m3u8.py' | sha256sum -c -
RUN case "$(dpkg --print-architecture)" in \
    amd64) arch=x86_64; hash=3c1c4ad542fa09bc920b556da97df2326d568b4533082e0fc32592a0347f49ca ;; \
    arm64) arch=arm64; hash=3716df7a56975423e835e36242c7f7a2e5def7939422d6c97e929130d8948a96 ;; \
    *) exit 1 ;; esac \
    && curl -fsSL --retry 3 "https://github.com/heartleo/zlib/releases/download/v0.0.19/zlib_0.0.19_linux_${arch}.tar.gz" -o /tmp/z.tar.gz \
    && echo "$hash  /tmp/z.tar.gz" | sha256sum -c - \
    && tar xzf /tmp/z.tar.gz -C /tmp zlib && chmod 755 /tmp/zlib

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates libstdc++6 \
    && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir httpx==0.28.1 \
    && mkdir /data /books /library && chown 1000:1000 /data /books /library
COPY --from=parser /usr/local/bin/node /usr/local/bin/node
COPY --from=parser /tmp/zlib /usr/local/bin/zlib
COPY --from=parser /jav/dist /jav/dist
COPY --from=parser /jav/node_modules /jav/node_modules
COPY --from=parser /jav/package.json /jav/
COPY app/lookup.mjs /jav/
WORKDIR /app
COPY LICENSE NOTICE /app/
COPY --from=parser /tmp/batch_m3u8.py ./
COPY app/*.py ./
ENV HOME=/data PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NODE_ENV=production JAVBUS_SKIP_PROBE=1
USER 1000:1000
RUN python -c 'import bot, worker' && zlib --help >/dev/null && cd /jav && node -e "import('./dist/javbus-parser.js')"
CMD ["python", "start.py"]
