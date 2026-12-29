FROM python:3.13-slim
# Debians Sicherheitskorrekturen beim Bau einspielen (RFC-0071 §16).
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get -y upgrade && rm -rf /var/lib/apt/lists/*
# Fester numerischer Benutzer: die Plattform macht /data für genau diese UID beschreibbar.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin halle
WORKDIR /srv
COPY requirements.txt /srv/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /srv/requirements.txt
COPY app.py bon.py chargen.py chargenpass.py ereignisse.py halle.py qr.py raeume.py rueckruf.py spielprofile.py strategie.py training.py werkzeuge.py zwilling.py karten.json /srv/
COPY appframe/ /srv/appframe/
COPY httpbody/ /srv/httpbody/
COPY sameorigin/ /srv/sameorigin/
COPY mcpdoor/ /srv/mcpdoor/
USER 10001
EXPOSE 8000
ENV PYTHONUNBUFFERED=1
CMD ["python3", "/srv/app.py"]
