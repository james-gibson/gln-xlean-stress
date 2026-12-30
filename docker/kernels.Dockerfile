# Prebuilt Lean kernel checkers for gln export verification.
# con-leche and con-ron ship inside the elan toolchain (confirmed from
# MIT's record/scripts/check-vm.sh): v4.36.0 for baseline kernels and
# v4.37.0-rc2 for con-leche/con-ron --compare.

FROM ubuntu:24.04

ARG ELAN_VERSION=v4.5.0
ARG ELAN_SHA256=797beeb1244d07a6887942f85b32b5c03339c5a69adbb24ffa6ca747eb6bd5e4
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git python3 python3-pip xz-utils zstd \
      bubblewrap time \
    && rm -rf /var/lib/apt/lists/*

RUN curl -sSfL -o /tmp/elan.tar.gz \
      "https://github.com/leanprover/elan/releases/download/${ELAN_VERSION}/elan-x86_64-unknown-linux-gnu.tar.gz" \
    && echo "${ELAN_SHA256}  /tmp/elan.tar.gz" | sha256sum -c --quiet \
    && tar -xzf /tmp/elan.tar.gz -C /tmp \
    && /tmp/elan-init -y --default-toolchain none \
    && rm -f /tmp/elan.tar.gz /tmp/elan-init

ENV HOME=/root
ENV ELAN_HOME=/root/.elan
ENV PATH=/root/.elan/bin:/root/.elan/toolchains/leanprover--lean4---v4.36.0/bin:/root/.elan/toolchains/leanprover--lean4---v4.37.0-rc2/bin:$PATH
ENV XLEAN_CHECKER_JOBS=32

RUN /root/.elan/bin/elan toolchain install leanprover/lean4:v4.36.0 \
    && /root/.elan/bin/elan toolchain install leanprover/lean4:v4.37.0-rc2 \
    && for tc in v4.36.0 v4.37.0-rc2; do \
         bin="/root/.elan/toolchains/leanprover--lean4---${tc}/bin"; \
         test -x "$bin/con-leche" || exit 1; \
         test -x "$bin/con-ron" || exit 1; \
       done \
    && python3 -m pip install --no-cache-dir "psycopg[binary]"

# Host prerequisites for big exports: vm.max_map_count=16777216,
# ulimit -n 65536, ulimit -s unlimited, and >=128 GB RAM.
CMD ["bash"]
