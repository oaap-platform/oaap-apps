# Multi-Arch-Basisimage (ADR-0005): faster-whisper gibt es für amd64 und arm64 fertig gebaut.
FROM python:3.13-slim

# Debians Sicherheitskorrekturen beim Bau einspielen (RFC-0071 §16).
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y upgrade \
    && rm -rf /var/lib/apt/lists/*

# av 17 und neuer passt nicht zu faster-whisper 1.2.1 (gemessen: metadata_errors).
RUN pip install --no-cache-dir faster-whisper==1.2.1 ctranslate2==4.9.5 av==16.1.0 onnxruntime==1.32.0 tokenizers==0.23.3

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin sprache

WORKDIR /srv
# Rund 490 MB. Eigene Schicht: Eine neue App-Version holt das Modell nicht noch einmal.
COPY model.py /srv/
RUN python3 model.py /srv/model

# ACHTUNG: Jedes neue Modul muss hier stehen.
COPY app.py engine.py /srv/
COPY appframe/ /srv/appframe/
COPY httpbody/ /srv/httpbody/

USER 10001
EXPOSE 8000
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1
CMD ["python3", "/srv/app.py"]
