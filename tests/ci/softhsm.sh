#!/bin/bash
# Create a SoftHSM2 token (a software USB token) holding a self-signed certificate "Viindoo Test Signer".
# Usage: source tests/ci/softhsm.sh <work dir>   (exports SOFTHSM2_CONF and PKCS11_MODULE)
set -euo pipefail

WORK="$(mkdir -p "${1:?work dir}" && cd "$1" && pwd)"
export SOFTHSM2_CONF="$WORK/softhsm2.conf"
export PKCS11_MODULE="$(find /usr/lib /usr/local/lib -name libsofthsm2.so 2>/dev/null | head -n 1)"
mkdir -p "$WORK/tokens"
echo "directories.tokendir = $WORK/tokens" > "$SOFTHSM2_CONF"

softhsm2-util --init-token --free --label viindoo-test --so-pin 123456 --pin 1234
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=Viindoo Test Signer" \
    -addext "keyUsage=critical,digitalSignature,nonRepudiation" \
    -keyout "$WORK/key.pem" -out "$WORK/cert.pem"
openssl pkcs8 -topk8 -nocrypt -in "$WORK/key.pem" -out "$WORK/key8.pem"
openssl x509 -in "$WORK/cert.pem" -outform DER -out "$WORK/cert.der"
softhsm2-util --import "$WORK/key8.pem" --token viindoo-test --label key --id 01 --pin 1234
pkcs11-tool --module "$PKCS11_MODULE" --login --pin 1234 --token-label viindoo-test \
    --write-object "$WORK/cert.der" --type cert --id 01 --label cert
pkcs11-tool --module "$PKCS11_MODULE" --token-label viindoo-test --list-objects
