"""Was der VPN-Client aus seiner Konfiguration macht (RFC-0060 §2.2).

Reine Funktionen ohne Netz und ohne Prozesse, damit sie ohne Container
getestet werden koennen:

  * `parse_targets`   -- VPN_TARGETS, eine Zeile `name = http://adresse`
  * `decode_config`   -- VPN_CONFIG, die .ovpn-Datei als base64 (eine Zeile:
                         die Plattform traegt Konfigwerte einzeilig, und eine
                         .ovpn-Datei hat Zeilen, `;`-Kommentare und Zertifikate)
  * `sanitize_config` -- die fremde Datei, aus der alles entfernt ist, womit
                         die Gegenseite in unseren Container hineinregieren
                         koennte, plus unsere eigenen Regeln

Eine fremde VPN-Gegenstelle ist eine fremde Autoritaet: was sie schiebt
(Routen, DNS, Standard-Gateway) und was in ihrer Datei an Skripten steht,
ist Datenmaterial, kein Befehl.
"""
import base64
import binascii
import ipaddress
import re
import urllib.parse

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,38}[a-z0-9]")

# Direktiven einer fremden .ovpn-Datei, die wir uebernehmen. Eine Liste des
# ERLAUBTEN, keine des Verbotenen (0.4.0): OpenVPN kennt hunderte Direktiven
# und versteht dieselbe in mehreren Schreibweisen (`"route"` ist `route`);
# was hier nicht steht, faellt weg und wird benannt. Nicht erlaubt sind damit
#   - alles, was Routen, Gateway oder DNS setzt (die Gegenseite bestimmt
#     nicht, wohin unser Container sonst noch spricht);
#   - alles, was Programme startet oder Bibliotheken laedt;
#   - alles, was Verwaltung, Protokoll oder Dienstbetrieb umlenkt;
#   - der Name des Tunnelgeraets: der Paketfilter haengt an ihm.
ALLOWED = set("""
    client tls-client pull proto remote remote-random remote-random-hostname
    port rport lport nobind float resolv-retry connect-retry connect-retry-max
    connect-timeout server-poll-timeout persist-key persist-tun
    ca cert key pkcs12 extra-certs crl-verify tls-auth tls-crypt tls-crypt-v2
    secret key-direction cipher ncp-ciphers ncp-disable data-ciphers
    data-ciphers-fallback auth tls-cipher tls-ciphersuites tls-groups ecdh-curve
    tls-version-min tls-version-max tls-cert-profile remote-cert-tls
    remote-cert-eku remote-cert-ku ns-cert-type verify-x509-name
    x509-username-field verify-hash peer-fingerprint
    reneg-sec reneg-bytes reneg-pkts hand-window tran-window tls-timeout tls-exit
    comp-lzo comp-noadapt compress allow-compression
    tun-mtu tun-mtu-extra link-mtu mssfix fragment mtu-disc mtu-test
    sndbuf rcvbuf txqueuelen fast-io verb mute mute-replay-warnings replay-window
    explicit-exit-notify auth-nocache auth-retry inactive
    topology ifconfig ifconfig-nowarn push-peer-info disable-dco
""".split())

# Inline-Bloecke (<ca> ... </ca>): Schluessel und Zertifikate, wortgleich.
# <connection> enthaelt Direktiven und geht deshalb durch dieselbe Liste.
BLOCKS = {"ca", "cert", "key", "pkcs12", "extra-certs", "crl-verify", "tls-auth",
          "tls-crypt", "tls-crypt-v2", "secret", "peer-fingerprint", "verify-hash",
          "auth-user-pass"}

# Der Name unseres Tunnelgeraets. Nur wir bestimmen ihn; app.py filtert `tun+`.
DEVICE = "tun0"

_BLOCK_OPEN = re.compile(r"^<([a-z0-9-]+)>$")
_WORD = re.compile(r"(?:--)?([a-z0-9][a-z0-9-]*)")
LINE_MAX = 240          # OpenVPN liest hoechstens 255 Zeichen je Zeile


class ConfigError(ValueError):
    """Ein Satz, der sagt, was an der Konfiguration nicht stimmt."""


def parse_targets(text):
    """{name: {url, scheme, host, port, base, ip}} aus VPN_TARGETS.

    Eine Zeile je Ziel: `gaming = http://10.8.0.5:11434[/basis]`. Getrennt
    wird an Zeilenumbruechen UND an `;` -- die Plattform liefert eine
    mehrzeilige Liste als `;`-getrennte Zeile (oaap.apps.runtime 2.8).
    Ein Fehler wirft ConfigError mit der Zeile, nie ein stilles Weglassen.
    """
    out = {}
    for raw in (text or "").replace(";", "\n").split("\n"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"Ziel ohne '=': {line!r} (erwartet: name = http://adresse)")
        name, url = (x.strip() for x in line.split("=", 1))
        if not NAME_RE.fullmatch(name):
            raise ConfigError(f"Zielname {name!r}: [a-z0-9-], 2-40 Zeichen")
        if name in out:
            raise ConfigError(f"Ziel {name!r} steht zweimal da")
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ConfigError(f"Ziel {name!r}: eine http- oder https-Adresse mit Host")
        if u.username or u.password or u.query or u.fragment:
            raise ConfigError(f"Ziel {name!r}: keine Anmeldedaten, keine Abfrage, "
                              "kein Fragment in der Adresse -- den Schluessel traegt "
                              "die Destination, nicht die App (RFC-0060 D5)")
        try:
            ip = ipaddress.ip_address(u.hostname)
        except ValueError:
            ip = None
        out[name] = {"url": url, "scheme": u.scheme, "host": u.hostname,
                     "port": u.port or (443 if u.scheme == "https" else 80),
                     "base": u.path.rstrip("/"), "ip": ip}
    return out


def decode_config(value):
    """Der Text der .ovpn-Datei aus VPN_CONFIG (base64, eine Zeile)."""
    v = (value or "").strip()
    if not v:
        return ""
    try:
        raw = base64.b64decode(v, validate=True)
    except (binascii.Error, ValueError):
        raise ConfigError("VPN_CONFIG ist kein base64 -- erwartet wird die "
                          ".ovpn-Datei als eine Zeile: base64 -w0 client.ovpn") from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigError("VPN_CONFIG ist base64, aber kein Text") from None
    if not re.search(r"^\s*(remote|client|dev)\b", text, re.M):
        raise ConfigError("VPN_CONFIG sieht nicht wie eine OpenVPN-Datei aus "
                          "(keine Zeile remote/client/dev)")
    return text


def _shown(word):
    """Der Name einer verworfenen Direktive fuer die Seite: kurz und druckbar."""
    word = re.sub(r"[^a-z0-9-]", "", word.lower()).lstrip("-")
    return word[:40] or "?"


def sanitize_config(text, targets, auth_file=""):
    """(neue Datei, [verworfene Direktiven]).

    Kommentare und Leerzeilen fallen weg, Schluessel-Bloecke bleiben wortgleich,
    jede Direktive ausserhalb von ALLOWED wird verworfen und benannt. Angehaengt
    werden unsere Regeln: unser Geraetename, keine geschobenen Routen und kein
    DNS, keine Skripte, und genau eine Route je Ziel-Adresse in den Tunnel.
    """
    keep, dropped = [], []
    block, copy, layer = None, True, "tun"
    for raw in (text or "").splitlines():
        line = raw.strip()
        if block:
            # OpenVPN beendet einen Block schon am ANFANG der Zeile </ca>, auch
            # wenn etwas folgt -- wir muessen dasselbe Ende sehen wie OpenVPN.
            if line.startswith(f"</{block}>"):
                if copy:
                    keep.append(f"</{block}>")
                block = None
            elif "</" in line:
                raise ConfigError(f"Block <{block}>: unerwartetes Ende-Zeichen in einer Zeile")
            elif copy:
                keep.append(raw.rstrip())
            continue
        if not line or line[0] in "#;":
            continue
        if line in ("<connection>", "</connection>"):
            keep.append(line)
            continue
        m = _BLOCK_OPEN.match(line)
        if m:
            block = m.group(1)
            copy = block in BLOCKS and not (block == "auth-user-pass" and auth_file)
            if copy:
                keep.append(line)
            else:
                dropped.append(block)
            continue
        words = line.split()
        m = _WORD.fullmatch(words[0].lower())
        word = m.group(1) if m else ""
        if word in ("dev", "dev-type"):
            # Den Namen vergeben wir; uebernommen wird nur, ob es tun oder tap ist.
            if len(words) > 1 and words[1].strip("\"'").lower().startswith("tap"):
                layer = "tap"
            continue
        if word not in ALLOWED or len(line.encode("utf-8")) > LINE_MAX:
            dropped.append(_shown(words[0]))
            continue
        keep.append(line)
    if block:
        raise ConfigError(f"Block <{block}> wird nicht geschlossen")
    if keep.count("<connection>") != keep.count("</connection>"):
        raise ConfigError("Block <connection> wird nicht geschlossen")
    keep += [
        "# --- vpn-client (RFC-0060): die Gegenseite regiert hier nicht",
        f"dev {DEVICE}",
        f"dev-type {layer}",
        "route-nopull",
        'pull-filter ignore "redirect-gateway"',
        'pull-filter ignore "dhcp-option"',
        'pull-filter ignore "block-outside-dns"',
        "script-security 1",
        # einen toten Tunnel selbst erkennen, nicht auf ein geschobenes
        # ping-restart der Gegenseite warten (das kann fehlen)
        "keepalive 10 60",
    ]
    if auth_file:
        keep.append(f"auth-user-pass {auth_file}")
    for t in targets.values():
        ip = t.get("ip")
        if ip is not None and ip.version == 4:
            keep.append(f"route {ip} 255.255.255.255")
        elif ip is not None:
            keep.append(f"route-ipv6 {ip}/128")
    return "\n".join(keep) + "\n", sorted(set(dropped))
