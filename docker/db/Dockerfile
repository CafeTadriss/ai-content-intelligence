# PostgreSQL 16 with the pgvector extension baked in.
#
# The official pgvector image is not reachable from restricted networks, so the
# extension is taken from Alpine's v3.20 package (the last release built against
# PostgreSQL 16) and copied into the prefix used by the official postgres image
# (/usr/local). The package's own PostgreSQL build is removed afterwards so the
# image stays close to postgres:16-alpine.
FROM postgres:16-alpine

RUN set -eux; \
    apk add --no-cache --repository=https://dl-cdn.alpinelinux.org/alpine/v3.20/community \
        'postgresql-pgvector=0.6.2-r0'; \
    cp /usr/lib/postgresql16/vector.so /usr/local/lib/postgresql/vector.so; \
    cp /usr/share/postgresql16/extension/vector* /usr/local/share/postgresql/extension/; \
    apk del --no-network postgresql-pgvector postgresql16 postgresql16-client; \
    rm -rf /usr/lib/postgresql16 /usr/share/postgresql16
