# Multi-Arch-Basisimage (ADR-0005), nur Standardbibliothek.
FROM python:3.13-slim

# Debians Sicherheitskorrekturen beim Bau einspielen (RFC-0071 §16); tzdata für die Ortszeit.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y upgrade \
    && DEBIAN_FRONTEND=noninteractive apt-get -y install --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# Fester numerischer Benutzer: die Plattform macht /data für diese UID beschreibbar.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin personas

WORKDIR /srv
# ACHTUNG: Jedes neue Modul muss hier stehen.
COPY answer.py app.py export.py knowledge.py listen.py qr.py room.py store.py svgcheck.py sync.py views.py views_room.py views_wiki.py wiki.py wikitext.py /srv/
COPY api/ /srv/api/
COPY appframe/ /srv/appframe/
COPY httpbody/ /srv/httpbody/

USER 10001
EXPOSE 8000
ENV PYTHONUNBUFFERED=1
CMD ["python3", "/srv/app.py"]
