#!/usr/bin/env bash
# Create a throwaway CA and a server certificate for local/CI testing only.
# SANs: 127.0.0.1, localhost, primary, replica. Output: ./certs/
set -euo pipefail
dir=${1:-certs}
mkdir -p "$dir"
cd "$dir"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=vdb-snippets-test-ca" \
  -keyout ca-key.pem -out ca.pem 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj "/CN=127.0.0.1" \
  -keyout server-key.pem -out server.csr 2>/dev/null
printf 'subjectAltName=IP:127.0.0.1,DNS:localhost,DNS:primary,DNS:replica\nextendedKeyUsage=serverAuth\n' > san.ext
openssl x509 -req -in server.csr -CA ca.pem -CAkey ca-key.pem -CAcreateserial -days 2 \
  -extfile san.ext -out server-cert.pem 2>/dev/null
rm -f server.csr san.ext ca.srl
# The server runs as a non-root user inside the container; these keys are disposable.
chmod 644 ./*.pem
echo "certificates in $(pwd)"
