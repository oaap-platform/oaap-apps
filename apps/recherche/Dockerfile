# Build läuft auf dem Zielknoten (ADR-0005: amd64 und arm64) -- Multi-Arch-Basisimage.
# Standardbibliothek, dazu pypdf für PDF-Text (RFC-0116 §12.3): reines Python, auf
# Version und Prüfsumme festgenagelt.
FROM python:3.13-slim

# Debians Sicherheitskorrekturen beim Bau einspielen (RFC-0071 §16).
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y upgrade \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin recherche

WORKDIR /srv
COPY requirements.txt /srv/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /srv/requirements.txt

# ACHTUNG: Jedes neue Modul muss hier stehen (einzeln, nicht COPY .).
COPY app.py fetch.py search.py mcp_door.py pdf_text.py /srv/
COPY sameorigin/ /srv/sameorigin/
COPY appframe/ /srv/appframe/

USER 10001
EXPOSE 8000
ENV PYTHONUNBUFFERED=1
CMD ["python3", "/srv/app.py"]
