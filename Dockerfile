ARG BASE_IMAGE=ghcr.io/terrateamio/action-base:1797853589@sha256:9490a5292d42588e8bbf12019fa53bacb0afb459e55eacff82530fd21f0fdaff
FROM ${BASE_IMAGE}

COPY entrypoint.sh /entrypoint.sh
COPY entrypoint_gitlab.sh /entrypoint_gitlab.sh
COPY entrypoint_github.sh /entrypoint_github.sh
COPY post_entrypoint_github.sh /post_entrypoint_github.sh
COPY terrat_runner /terrat_runner

COPY proxy/bin /usr/local/proxy/bin

COPY bin/ /usr/local/bin

ENTRYPOINT ["/entrypoint.sh"]
