# Runtime needs only the Python standard library, so `make run` installs nothing.
FROM python:3.13.7-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY src/ src/
COPY data/ data/

# docker build --target test .
FROM base AS test
COPY requirements-dev.lock pyproject.toml ./
RUN pip install --no-cache-dir --require-hashes -r requirements-dev.lock
COPY tests/ tests/
COPY benchmarks/ benchmarks/
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]

# Last stage = default image
FROM base AS runtime
RUN useradd --uid 10001 --no-create-home app
USER app
CMD ["sh", "-c", "python -m bond_engine price --input data/sample_bonds.json && echo && python -m bond_engine elasticity --input data/sample_demand.csv"]
