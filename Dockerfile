FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git clang-18 llvm-18 cmake ninja-build python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
WORKDIR /app
COPY . .
RUN python -m pip install --no-cache-dir '.[stats]'
CMD ["python", "benchmarks/mutate_eval.py", "--compiler", "clang++-18", "--llvm-cov", "llvm-cov-18", "--llvm-profdata", "llvm-profdata-18", "--out", "/output/results", "--site", "/output/dashboard"]
