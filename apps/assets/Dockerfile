# Multi-Arch-Basisimage (ADR-0005), nur Standardbibliothek.
FROM python:3.13-slim

# Debians Sicherheitskorrekturen beim Bau einspielen (RFC-0071 §16); tzdata für die Ortszeit.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y upgrade \
    && DEBIAN_FRONTEND=noninteractive apt-get -y install --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# Fester numerischer Benutzer: die Plattform macht /data für diese UID beschreibbar.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin assets

WORKDIR /srv
# ACHTUNG: Jedes neue Modul muss hier stehen.
COPY app.py etikett.py qr.py store.py svgcheck.py views.py /srv/
COPY static/ /srv/static/
COPY appframe/ /srv/appframe/
COPY httpbody/ /srv/httpbody/
COPY sameorigin/ /srv/sameorigin/

USER 10001
EXPOSE 8000
ENV PYTHONUNBUFFERED=1
CMD ["python3", "/srv/app.py"]
