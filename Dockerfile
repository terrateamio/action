ARG BASE_IMAGE=ghcr.io/terrateamio/action-base:1798657247@sha256:d203ec1192397f1dbbde1526742178af2bd55ca4dae8e4eefd49188270aeb2a1
FROM ${BASE_IMAGE}

COPY entrypoint.sh /entrypoint.sh
COPY entrypoint_gitlab.sh /entrypoint_gitlab.sh
COPY entrypoint_github.sh /entrypoint_github.sh
COPY post_entrypoint_github.sh /post_entrypoint_github.sh
COPY terrat_runner /terrat_runner

COPY proxy /usr/local/proxy
COPY cdktf-setup.sh /cdktf-setup.sh

COPY bin/ /usr/local/bin

ENTRYPOINT ["/entrypoint.sh"]
