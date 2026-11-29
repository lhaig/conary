#!/bin/sh
# Regenerates ssl-cert-authority.pem, ssl-cert.crt, ssl-cert.key and
# ssl-self-signed.pem (RSA 2048, sha256, valid to 2049).  Run from this
# directory with openssl 1.1.1 or later.
set -e
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
END=$(( ( $(date -d 2049-12-31 +%s 2>/dev/null || date -j -f %Y-%m-%d 2049-12-31 +%s) - $(date +%s) ) / 86400 ))

# CA: CA:TRUE, with SKI/AKI
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days $END \
    -keyout "$T/ca.key" -out "$T/ca.crt" -subj "/O=Test Certificate Authority" \
    -addext "basicConstraints=critical,CA:TRUE" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -addext "subjectKeyIdentifier=hash" -addext "authorityKeyIdentifier=keyid:always"
{ echo "This is a cert authority that signed ssl-cert.crt"; echo
  cat "$T/ca.crt" "$T/ca.key"; } > ssl-cert-authority.pem

# Server certificate for localhost signed by the CA
SAN="subjectAltName=DNS:localhost,IP:127.0.0.1,IP:::1"
openssl req -newkey rsa:2048 -nodes -keyout "$T/srv.key" -out "$T/srv.csr" \
    -subj "/O=Test Certificate/CN=localhost"
printf "basicConstraints=CA:FALSE\n%s\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n" "$SAN" > "$T/ext"
openssl x509 -req -in "$T/srv.csr" -CA "$T/ca.crt" -CAkey "$T/ca.key" \
    -CAcreateserial -sha256 -days $END -extfile "$T/ext" -out "$T/srv.crt"
{ echo "This cert is signed by ssl-cert-authority.pem"; echo; cat "$T/srv.crt"; } > ssl-cert.crt
{ echo "Private key for ssl-cert.crt"; echo; cat "$T/srv.key"; } > ssl-cert.key

# Self-signed certificate and key, not signed by any CA
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days $END \
    -keyout "$T/ss.key" -out "$T/ss.crt" \
    -subj "/O=Test Self-Signed Certificate/CN=localhost" -addext "$SAN"
{ echo "This cert/key pair is not signed by any CA."; echo
  cat "$T/ss.crt" "$T/ss.key"; } > ssl-self-signed.pem
