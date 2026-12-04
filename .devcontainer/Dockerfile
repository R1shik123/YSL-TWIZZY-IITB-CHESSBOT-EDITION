FROM mcr.microsoft.com/devcontainers/python:1-3.11-bookworm
# The image's Yarn apt source has an expired signing key, which breaks `apt-get update` and with it the
# sshd feature (Codespaces then falls back to a bare recovery container). We don't use Yarn.
RUN rm -f /etc/apt/sources.list.d/yarn.list
